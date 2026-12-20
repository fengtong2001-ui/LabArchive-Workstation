"""EXT-F04 deterministic document sections, headers/footers, page numbers and landscape pages.

Pure standard-library + sibling layout/envelope model; no filesystem, GUI, Word or
external adapter/process access.  All section records and page-plan output are plain
JSON; old section-free documents keep the legacy snapshot shape (no optional key).
"""
from __future__ import annotations

import copy
import re

from .envelope import canonical_json, sha256_hex
from .layout import compute_layout

SECTIONS_SCHEMA = "doc.sections.v1"
PAGE_PLAN_SCHEMA = "doc.page-plan.v1"
ORIENTATIONS = ("portrait", "landscape")
PAGE_NUMBER_FORMATS = ("decimal",)
PAGE_NUMBER_MODES = ("restart", "continue")
PLACEHOLDERS = ("page", "pages", "sectionPage", "sectionPages")
MARGIN_KEYS = ("top", "bottom", "left", "right")
DEFAULT_MARGINS = {"top": 72.0, "bottom": 72.0, "left": 72.0, "right": 72.0}
MAX_MARGIN = 1000.0
MAX_HEADER_FOOTER_LENGTH = 256
MAX_SECTION_NAME_LENGTH = 80
SECTION_ID_RE = re.compile(r"^section-[0-9]{4,}$")
SECTION_RECORD_KEYS = ("sectionId", "orientation", "margins", "headerText",
                       "footerText", "pageNumbering", "name")


def _detail_safe(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value == value and value not in (float("inf"), float("-inf")):
            return value
        return repr(value)
    if isinstance(value, dict):
        return {str(k): _detail_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_detail_safe(v) for v in value]
    return repr(value)


class SectionsError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.details = _detail_safe(copy.deepcopy(details)) if details is not None else {}
        self.code = code


def _error(reason, message, details=None, code="validation_failed"):
    raise SectionsError(reason, message, details, code)


def default_margins():
    return copy.deepcopy(DEFAULT_MARGINS)


def default_page_numbering(continue_from_previous=False):
    if continue_from_previous:
        return {"mode": "continue", "start": None, "format": "decimal"}
    return {"mode": "restart", "start": 1, "format": "decimal"}


def _canonical_page_numbering(numbering):
    return {"mode": numbering["mode"], "start": numbering["start"],
            "format": numbering["format"]}


def _canonical_margins(margins):
    return {key: float(margins[key]) for key in MARGIN_KEYS}


def canonical_section(record):
    return {
        "sectionId": record["sectionId"],
        "orientation": record["orientation"],
        "margins": _canonical_margins(record["margins"]),
        "headerText": record["headerText"],
        "footerText": record["footerText"],
        "pageNumbering": _canonical_page_numbering(record["pageNumbering"]),
        "name": record["name"],
    }


def make_default_section(section_id="section-0001", header_text="",
                         page_numbering=None):
    return canonical_section({
        "sectionId": section_id,
        "orientation": "portrait",
        "margins": default_margins(),
        "headerText": header_text if header_text is not None else "",
        "footerText": "",
        "pageNumbering": copy.deepcopy(page_numbering or default_page_numbering()),
        "name": "",
    })


def next_section_id(sections):
    max_num = 0
    for section in sections or []:
        sid = section.get("sectionId", "")
        m = re.match(r"^section-([0-9]+)$", sid)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return "section-%04d" % (max_num + 1)


def normalize_orientation(value):
    if not isinstance(value, str) or value not in ORIENTATIONS:
        _error("invalid_orientation", "orientation must be portrait or landscape",
               {"orientation": value, "supported": list(ORIENTATIONS)})
    return value


def normalize_margins(raw, base=None):
    if not isinstance(raw, dict):
        _error("invalid_margins", "margins must be an object",
               {"margins": raw})
    unknown = sorted(set(raw) - set(MARGIN_KEYS))
    if unknown:
        _error("invalid_margins", "unknown margin field(s)",
               {"unknown": unknown, "supported": list(MARGIN_KEYS)})
    merged = copy.deepcopy(base if isinstance(base, dict) else DEFAULT_MARGINS)
    for key in MARGIN_KEYS:
        if key not in merged:
            merged[key] = DEFAULT_MARGINS[key]
    for key, value in raw.items():
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not (-float("inf") < float(value) < float("inf"))):
            _error("invalid_margins", "margin must be a finite number",
                   {"field": key, "value": value})
        number = float(value)
        if number < 0.0 or number > MAX_MARGIN:
            _error("invalid_margins", "margin is out of range",
                   {"field": key, "value": value, "min": 0.0, "max": MAX_MARGIN})
        merged[key] = number
    return _canonical_margins(merged)


def validate_margins_strict(raw):
    if not isinstance(raw, dict) or set(raw) != set(MARGIN_KEYS):
        raise SectionsError("invalid_margins", "margins must contain exactly four fields",
                            {"supported": list(MARGIN_KEYS)})
    return normalize_margins(raw)


def _parse_template_tokens(text, field="headerText"):
    tokens = []
    literal = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{":
            if i + 1 < n and text[i + 1] == "{":
                literal.append("{")
                i += 2
                continue
            j = text.find("}", i + 1)
            if j < 0:
                _error("invalid_header_footer_placeholder",
                       "unterminated placeholder in header/footer",
                       {"field": field, "template": text, "position": i})
            name = text[i + 1:j]
            if name not in PLACEHOLDERS:
                _error("invalid_header_footer_placeholder",
                       "unknown or malformed placeholder {%s}" % name,
                       {"field": field, "template": text, "placeholder": name,
                        "supported": list(PLACEHOLDERS)})
            if literal:
                tokens.append(("lit", "".join(literal)))
                literal = []
            tokens.append(("ph", name))
            i = j + 1
        elif ch == "}":
            if i + 1 < n and text[i + 1] == "}":
                literal.append("}")
                i += 2
                continue
            _error("invalid_header_footer_placeholder",
                   "unmatched } in header/footer; escape literal braces as {{ or }}",
                   {"field": field, "template": text, "position": i})
        else:
            literal.append(ch)
            i += 1
    if literal:
        tokens.append(("lit", "".join(literal)))
    return tokens


def normalize_template(text, field="headerText"):
    if not isinstance(text, str):
        _error("invalid_header_footer", "header/footer text must be a string",
               {"field": field, "value": text})
    if len(text) > MAX_HEADER_FOOTER_LENGTH:
        _error("header_footer_too_long", "header/footer text is too long",
               {"field": field, "length": len(text),
                "maxLength": MAX_HEADER_FOOTER_LENGTH})
    _parse_template_tokens(text, field)
    return text


def escape_literal_template(text):
    return str(text).replace("{", "{{").replace("}", "}}")


def template_from_legacy(text):
    value = "" if text is None else str(text)
    try:
        return normalize_template(value, "headerText")
    except SectionsError as exc:
        if exc.reason == "invalid_header_footer_placeholder":
            escaped = escape_literal_template(value)
            if len(escaped) <= MAX_HEADER_FOOTER_LENGTH:
                return escaped
            return escape_literal_template(value[:MAX_HEADER_FOOTER_LENGTH])
        if exc.reason == "header_footer_too_long":
            return value[:MAX_HEADER_FOOTER_LENGTH]
        raise


def render_template(template, page, pages, section_page, section_pages):
    tokens = _parse_template_tokens(template, "headerText")
    mapping = {"page": str(page), "pages": str(pages),
               "sectionPage": str(section_page),
               "sectionPages": str(section_pages)}
    out = []
    for kind, value in tokens:
        if kind == "lit":
            out.append(value)
        else:
            out.append(mapping[value])
    return "".join(out)


def normalize_page_numbering(raw, base=None):
    if not isinstance(raw, dict):
        _error("invalid_page_numbering", "page numbering must be an object",
               {"pageNumbering": raw})
    unknown = sorted(set(raw) - {"mode", "start", "format"})
    if unknown:
        _error("invalid_page_numbering", "unknown page numbering field(s)",
               {"unknown": unknown, "supported": ["mode", "start", "format"]})
    base_value = copy.deepcopy(base) if isinstance(base, dict) else default_page_numbering()
    fmt = raw.get("format", base_value.get("format", "decimal"))
    if not isinstance(fmt, str) or fmt not in PAGE_NUMBER_FORMATS:
        _error("invalid_page_number_format", "unsupported page number format",
               {"format": fmt, "supported": list(PAGE_NUMBER_FORMATS)})
    mode_provided = "mode" in raw
    mode = raw.get("mode") if mode_provided else base_value.get("mode", "restart")
    if not mode_provided and "start" in raw:
        if raw["start"] is None:
            _error("invalid_page_numbering", "start page is required for restart numbering",
                   {"start": raw["start"]})
        mode = "restart"
    if not isinstance(mode, str) or mode not in PAGE_NUMBER_MODES:
        _error("invalid_page_numbering", "page numbering mode must be restart or continue",
               {"mode": mode, "supported": list(PAGE_NUMBER_MODES)})
    if mode == "continue":
        if "start" in raw and raw["start"] is not None:
            _error("invalid_page_numbering", "continue numbering must not specify start",
                   {"mode": mode, "start": raw["start"]})
        start = None
    else:
        if "start" in raw:
            start = raw["start"]
        elif base_value.get("mode") == "restart" and isinstance(base_value.get("start"), int):
            start = base_value.get("start")
        else:
            start = 1
        if (isinstance(start, bool) or not isinstance(start, int) or start < 1):
            _error("invalid_page_numbering", "start page must be a positive integer",
                   {"start": start})
    return {"mode": mode, "start": start, "format": fmt}


def validate_page_numbering_strict(raw):
    if not isinstance(raw, dict) or set(raw) != {"mode", "start", "format"}:
        raise SectionsError("invalid_page_numbering",
                            "pageNumbering must contain mode, start and format")
    return normalize_page_numbering(raw, base=None)


def page_numbering_from_args(restart_at=None, continue_from_previous=None, fmt=None,
                             base=None):
    raw = {}
    if restart_at is not None and continue_from_previous is not None:
        _error("invalid_page_numbering",
               "provide either restart_at or continue_from_previous, not both",
               {"restartAt": restart_at,
                "continueFromPrevious": continue_from_previous})
    if restart_at is None and continue_from_previous is None:
        _error("invalid_page_numbering",
               "page numbering requires restart_at or continue_from_previous=True",
               {})
    if continue_from_previous is not None:
        if not isinstance(continue_from_previous, bool) or not continue_from_previous:
            _error("invalid_page_numbering", "continue_from_previous must be True",
                   {"continueFromPrevious": continue_from_previous})
        raw = {"mode": "continue", "start": None}
    else:
        raw = {"mode": "restart", "start": restart_at}
    if fmt is not None:
        raw["format"] = fmt
    return normalize_page_numbering(raw, base=base)


def normalize_section_name(raw):
    if not isinstance(raw, str):
        _error("invalid_section_name", "section name must be a string",
               {"name": raw})
    value = raw.strip()
    if len(value) > MAX_SECTION_NAME_LENGTH:
        _error("section_name_too_long", "section name is too long",
               {"length": len(value), "maxLength": MAX_SECTION_NAME_LENGTH})
    return value


def validate_section_record(raw, index=1):
    if not isinstance(raw, dict):
        raise ValueError("section record must be an object")
    if set(raw) != set(SECTION_RECORD_KEYS):
        raise ValueError("section record fields invalid: expected %s" %
                         (list(SECTION_RECORD_KEYS),))
    sid = raw.get("sectionId")
    if not isinstance(sid, str) or not SECTION_ID_RE.match(sid):
        raise ValueError("invalid sectionId %r" % (sid,))
    try:
        orientation = normalize_orientation(raw.get("orientation"))
        margins = validate_margins_strict(raw.get("margins"))
        header_text = normalize_template(raw.get("headerText"), "headerText")
        footer_text = normalize_template(raw.get("footerText"), "footerText")
        page_numbering = validate_page_numbering_strict(raw.get("pageNumbering"))
        name = normalize_section_name(raw.get("name"))
    except SectionsError as exc:
        raise ValueError("invalid section record: %s" % exc.message)
    return canonical_section({
        "sectionId": sid, "orientation": orientation, "margins": margins,
        "headerText": header_text, "footerText": footer_text,
        "pageNumbering": page_numbering, "name": name,
    })


def validate_sections_snapshot(data, blocks):
    if not isinstance(data, dict) or data.get("schema") != SECTIONS_SCHEMA:
        raise ValueError("invalid sections snapshot schema")
    if set(data) != {"schema", "sections"}:
        raise ValueError("sections snapshot has unexpected fields")
    raw_sections = data.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValueError("sections snapshot requires a non-empty sections list")
    sections = []
    seen_ids = set()
    for index, raw in enumerate(raw_sections, 1):
        record = validate_section_record(raw, index)
        if record["sectionId"] in seen_ids:
            raise ValueError("duplicate sectionId %r" % record["sectionId"])
        seen_ids.add(record["sectionId"])
        sections.append(record)
    if not isinstance(blocks, list):
        raise ValueError("blocks must be a list")
    seen_block_ids = set()
    break_count = 0
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("document blocks must be objects")
        bid = block.get("id")
        btype = block.get("type")
        if not isinstance(bid, str) or not bid:
            raise ValueError("document block id must be a non-empty string")
        if not isinstance(btype, str) or not btype:
            raise ValueError("document block type must be a non-empty string")
        if bid in seen_block_ids:
            raise ValueError("duplicate block id %r" % bid)
        seen_block_ids.add(bid)
        if btype == "section_break":
            break_count += 1
    if break_count + 1 != len(sections):
        raise ValueError("sections count must equal section_break count + 1")
    if blocks and blocks[0].get("type") == "section_break":
        raise ValueError("section break at document start is invalid")
    return {"schema": SECTIONS_SCHEMA, "sections": sections}


def page_metrics(orientation, page_units, page_capacity):
    if orientation == "landscape":
        return int(page_units) * 2, max(1, int(page_capacity) // 2)
    return int(page_units), int(page_capacity)


def build_page_plan(blocks, sections, resolve_style, page_units, page_capacity):
    if not isinstance(sections, list) or not sections:
        raise SectionsError("invalid_sections", "sections must be non-empty")
    if blocks and blocks[0].get("type") == "section_break":
        raise SectionsError("section_break_at_start",
                            "section break at document start is invalid")
    section_blocks = [[] for _ in sections]
    break_ids = []
    si = 0
    for block in blocks:
        if block.get("type") == "section_break":
            break_ids.append(block.get("id"))
            si += 1
            if si >= len(sections):
                raise SectionsError("invalid_sections", "too many section breaks")
            continue
        section_blocks[si].append(block)
    if si + 1 != len(sections):
        raise SectionsError("invalid_sections",
                            "sections count must equal section_break count + 1")
    layouts = []
    section_pages = []
    metrics_list = []
    for index, section in enumerate(sections):
        upl, cap = page_metrics(section["orientation"], page_units, page_capacity)
        try:
            layout = compute_layout(section_blocks[index], resolve_style,
                                    units_per_line=upl, capacity=cap)
        except ValueError as exc:
            raise SectionsError("invalid_style", str(exc))
        layouts.append(layout)
        section_pages.append(layout["pageCount"])
        metrics_list.append((upl, cap))
    total_pages = sum(section_pages)
    numbers_by_section = []
    running_next = 1
    for index, section in enumerate(sections):
        count = section_pages[index]
        numbering = section["pageNumbering"]
        if numbering["mode"] == "continue":
            first = running_next if index > 0 else 1
        else:
            first = numbering["start"]
        numbers = [first + j for j in range(count)]
        numbers_by_section.append(numbers)
        running_next = numbers[-1] + 1 if numbers else running_next
    section_outputs = []
    pages = []
    block_spans = {}
    table_splits = []
    global_page_index = 0
    for index, section in enumerate(sections):
        sid = section["sectionId"]
        layout = layouts[index]
        local_counts = section_pages[index]
        numbers = numbers_by_section[index]
        upl, cap = metrics_list[index]
        first_global = global_page_index + 1
        last_global = global_page_index + local_counts
        section_block_ids = [b.get("id") for b in section_blocks[index]]
        section_outputs.append({
            "sectionId": sid,
            "order": index + 1,
            "name": section["name"],
            "orientation": section["orientation"],
            "margins": copy.deepcopy(section["margins"]),
            "headerText": section["headerText"],
            "footerText": section["footerText"],
            "pageNumbering": copy.deepcopy(section["pageNumbering"]),
            "unitsPerLine": upl,
            "lineCapacity": cap,
            "blockIds": section_block_ids,
            "blockCount": len(section_block_ids),
            "pageCount": local_counts,
            "firstPageIndex": first_global,
            "lastPageIndex": last_global,
            "pageNumbers": list(numbers),
            "firstPageNumber": numbers[0],
            "lastPageNumber": numbers[-1],
        })
        offset = global_page_index
        for local_index in range(1, local_counts + 1):
            global_page_index += 1
            local_page = layout["pages"][local_index - 1]
            items = copy.deepcopy(local_page.get("items") or [])
            seen_blocks = set()
            page_block_ids = []
            for item in items:
                bid = item.get("blockId")
                if bid is not None and bid not in seen_blocks:
                    seen_blocks.add(bid)
                    page_block_ids.append(bid)
            number = numbers[local_index - 1]
            render_args = {
                "page": number,
                "pages": total_pages,
                "section_page": local_index,
                "section_pages": local_counts,
            }
            page_out = {
                "pageIndex": global_page_index,
                "sectionId": sid,
                "sectionIndex": index + 1,
                "sectionPageIndex": local_index,
                "sectionPageNumber": local_index,
                "sectionPageCount": local_counts,
                "isSectionFirstPage": local_index == 1,
                "isSectionLastPage": local_index == local_counts,
                "isDocumentFirstPage": global_page_index == 1,
                "isDocumentLastPage": global_page_index == total_pages,
                "orientation": section["orientation"],
                "margins": copy.deepcopy(section["margins"]),
                "pageNumber": number,
                "displayPageNumber": str(number),
                "pageNumberFormat": section["pageNumbering"]["format"],
                "headerText": render_template(section["headerText"], **render_args),
                "footerText": render_template(section["footerText"], **render_args),
                "blockIds": page_block_ids,
                "firstBlockId": page_block_ids[0] if page_block_ids else None,
                "lastBlockId": page_block_ids[-1] if page_block_ids else None,
                "items": items,
                "layout": {"unitsPerLine": upl, "lineCapacity": cap},
            }
            page_out["pageDigest"] = "sha256:" + sha256_hex(canonical_json(page_out))
            pages.append(page_out)
        for bid, span in (layout.get("blockSpans") or {}).items():
            local_start = span.get("startPage")
            local_end = span.get("endPage")
            block_spans[bid] = {
                "sectionId": sid,
                "sectionIndex": index + 1,
                "startPage": offset + local_start,
                "endPage": offset + local_end,
                "localStartPage": local_start,
                "localEndPage": local_end,
                "lines": span.get("lines"),
                "kind": span.get("kind"),
            }
        for split in layout.get("tableSplits") or []:
            item = copy.deepcopy(split)
            item["sectionId"] = sid
            item["sectionIndex"] = index + 1
            local_rows = []
            for row_item in item.get("pageRows") or []:
                r = copy.deepcopy(row_item)
                r["localPage"] = r.get("page")
                r["page"] = offset + r.get("page")
                local_rows.append(r)
            item["pageRows"] = local_rows
            item["localStartPage"] = item.get("startPage")
            item["localEndPage"] = item.get("endPage")
            item["startPage"] = offset + item.get("startPage")
            item["endPage"] = offset + item.get("endPage")
            table_splits.append(item)
        global_page_index += 0
    plan = {
        "schema": PAGE_PLAN_SCHEMA,
        "pageCount": total_pages,
        "pages": pages,
        "sections": section_outputs,
        "bodyBlockCount": sum(len(sb) for sb in section_blocks),
        "sectionBreakCount": len(break_ids),
        "blockSpans": block_spans,
        "tableSplits": table_splits,
        "sectionBreakIds": break_ids,
        "pageMetrics": {
            "portrait": {"unitsPerLine": int(page_units),
                         "lineCapacity": int(page_capacity)},
            "landscape": {"unitsPerLine": int(page_units) * 2,
                          "lineCapacity": max(1, int(page_capacity) // 2)},
        },
    }
    plan["planDigest"] = "sha256:" + sha256_hex(canonical_json(plan))
    return plan


def f04_profile_info():
    return copy.deepcopy(F04_PROFILE)


F04_PROFILE = {
    "profileId": "word-sections-page-setup-f04-headless",
    "label": "F04 Word 分节、页眉页脚、页码与横向页面（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-F04",
    "catalogId": "F04",
    "gapCardId": "GAP-EXT-word-F04-macos-arm64",
    "notRealDesktopAcceptance": True,
}

F04_CAPABILITIES = [
    {
        "id": "f04_sections_and_section_breaks",
        "title": "有序分节与显式分节符模型",
        "status": "supported",
        "publicApi": ["DocumentSession.add_section_break", "DocumentSession.update_section",
                      "DocumentSession.list_sections", "DocumentSession.section_layout"],
        "note": "Ordered stable section-0001... records separated by next-page section_break blocks; each section owns contiguous body blocks, orientation, partial margins, header/footer templates, page numbering, optional name; invalid start/IDs/fields rejected atomically.",
    },
    {
        "id": "f04_section_headers_footers_placeholders",
        "title": "节页眉/页脚文本与页码占位符",
        "status": "supported",
        "publicApi": ["DocumentSession.set_section_header_footer",
                      "DocumentSession.update_section"],
        "note": "Per-section header/footer templates (Unicode/Chinese, empty clears, 256-char cap), placeholders {page}/{pages}/{sectionPage}/{sectionPages}, literal brace escapes {{ }}, malformed/unknown placeholders rejected; legacy set_header mirrors first section/header1.",
    },
    {
        "id": "f04_page_numbering",
        "title": "页码继续/重启与十进制显示",
        "status": "supported",
        "publicApi": ["DocumentSession.set_page_numbering",
                      "DocumentSession.update_section", "DocumentSession.page_plan"],
        "note": "Per-section restart at positive start or continue from previous section; pageNumber/displayPageNumber decimal; {pages} = whole-document pages, {sectionPages} = section pages; rendered per page in reading order.",
    },
    {
        "id": "f04_landscape_section_pagination",
        "title": "横向页面与节感知分页计划",
        "status": "supported",
        "publicApi": ["DocumentSession.update_section", "DocumentSession.page_plan"],
        "note": "Per-section portrait/landscape orientation; landscape layout rule doubles unitsPerLine and halves lineCapacity; deterministic page plan combines sections in order with global page index, section/block assignment, block spans, table splits and plan digest.",
    },
    {
        "id": "f04_snapshot_reopen_and_legacy_shape",
        "title": "快照重开与旧形状兼容",
        "status": "supported",
        "publicApi": ["DocumentSession.to_snapshot", "DocumentSession.from_snapshot"],
        "note": "Optional top-level sections key only when F04 state is used; legacy section-free snapshot keys/fields unchanged; reopen preserves sections/headers/footers/numbering/orientation and identical page plan; invalid sections structures rejected; undo/redo atomic.",
    },
    {
        "id": "f04_layout_metric_scope_limitations",
        "title": "逻辑分页/页眉页脚范围限制与 DOCX 忽略节设置",
        "status": "limited_degradation",
        "publicApi": None,
        "note": "Headless logical line-capacity layout only (no Word fonts/page geometry/real margins/reflow); page-number format limited to decimal (no Roman/letter/outline); no DOCX section/footer/page-number parts; unchanged DOCX adapter still exports single legacy header1 (placeholders not rendered) and maps section breaks to plain page breaks (sections/footers/numbering/landscape ignored); legacy layout() remains old estimate.",
    },
    {
        "id": "f04_native_word_sections_headers_footers_gui",
        "title": "原生 Word/WPS 分节部件、页眉页脚/页码域与 GUI",
        "status": "unsupported",
        "publicApi": None,
        "note": "No Word/WPS native section properties, multiple header/footer parts, page-number fields, landscape section write-back, ruler/page setup GUI, print preview or printer rendering.",
    },
    {
        "id": "f04_real_word_wps_reopen_parity",
        "title": "真实 Word/WPS 重开页序与节设置对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Not compared against genuine Word/WPS reopen of page order, section orientation, headers/footers, page numbers or DOCX section parts; no external desktop software installed, launched or used on real documents.",
    },
    {
        "id": "f04_real_gui_ruler_print_visual_parity",
        "title": "真实 GUI/标尺/打印预览/目视验收对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No GUI editing, ruler/margin drag, IME, page preview, print output or visual acceptance was verified; no real user document/config touched.",
    },
]

F04_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "word-sections-page-setup-f04-headless",
    "policy": "headless boundary: no Microsoft Word/WPS/LibreOffice/GUI/printer launch; no download/install; no real user document/config read or write",
    "softwareStatement": "Microsoft Word, WPS Writer and LibreOffice writer desktop software were not downloaded, installed or launched by this card; real Word/WPS section/page-order reopen parity, DOCX section/header/footer/page-number parts, layout metrics and printer/visual output were not compared",
    "nativeFormats": [".docx", ".doc", ".rtf", ".odt"],
    "features": {
        "wordWpsSectionPageOrderParity": False,
        "wordWpsOrientationPageSetupParity": False,
        "wordWpsHeaderFooterPlaceholderParity": False,
        "wordWpsPageNumberingRestartContinueParity": False,
        "nativeDocxSectionsHeadersFootersFootersWriteBack": False,
        "realWordLayoutAndPrinterOutputParity": False,
        "guiRulerPageSetupInteraction": False,
        "inputMethodVisualAcceptance": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Word/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Word, WPS, LibreOffice, any GUI toolkit, printer driver or any real user document/data/config.",
}


def f04_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in F04_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": f04_profile_info(),
        "capabilities": copy.deepcopy(F04_CAPABILITIES),
        "summary": counts,
        "total": len(F04_CAPABILITIES),
        "unsupportedCodes": {
            "f04_native_word_sections_headers_footers_gui": "unsupported",
            "f04_real_word_wps_reopen_parity": "unverified_external",
            "f04_real_gui_ruler_print_visual_parity": "unverified_external",
        },
        "disclaimer": "F04 supports only internal headless ordered sections, section header/footer templates and placeholders, restart/continue decimal page numbering, landscape logical pagination and optional snapshot persistence; real Word/WPS reopen/layout/DOCX section write-back, GUI/ruler/print preview and visual acceptance remain unverified or unsupported.",
    }


def f04_unverified_external_report():
    return copy.deepcopy(F04_UNVERIFIED_EXTERNAL)
