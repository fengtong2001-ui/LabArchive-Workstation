"""Deterministic paragraph/table/image pagination for the document editor (MOD-F).

Rules:
- explicit page_break blocks or paragraph pageBreakBefore start a new page unless the
  current page is already empty (no blank pages);
- headings with effective keepWithNext stay with the next block's first line;
- tables split across pages by rows and repeat the header row when configured.
"""
from __future__ import annotations

import math


def display_width(text):
    units = 0
    for ch in str(text or ""):
        code = ord(ch)
        if code >= 0x2E80:
            units += 2
        else:
            units += 1
    return units


def paragraph_lines(text, units_per_line=48):
    width = display_width(text)
    return max(1, int(math.ceil(width / float(units_per_line))))


def compute_layout(blocks, resolve_style, units_per_line=48, capacity=18):
    pages = [[]]
    page_used = [0]
    block_spans = {}
    table_splits = []

    def new_page():
        pages.append([])
        page_used.append(0)

    def current_page_no():
        return len(pages)

    def ensure_space(lines):
        if page_used[-1] + lines > capacity and page_used[-1] > 0:
            new_page()
            return True
        return False

    for idx, block in enumerate(blocks):
        btype = block.get("type")
        bid = block.get("id")
        if btype == "page_break":
            if page_used[-1] > 0:
                new_page()
            block_spans[bid] = {"startPage": current_page_no(), "endPage": current_page_no(),
                                "lines": 0, "kind": "page_break"}
            continue
        if btype == "paragraph":
            style = resolve_style(block.get("style") or "Normal")
            lines = paragraph_lines(block.get("text", ""), units_per_line)
            if block.get("pageBreakBefore") and page_used[-1] > 0:
                new_page()
            if style.get("keepWithNext"):
                nxt = blocks[idx + 1] if idx + 1 < len(blocks) else None
                need_next = 1
                if nxt is not None and nxt.get("type") == "paragraph":
                    need_next = min(1, paragraph_lines(nxt.get("text", ""), units_per_line))
                if page_used[-1] > 0 and capacity - page_used[-1] < lines + need_next:
                    new_page()
            while lines > capacity:
                remaining = capacity - page_used[-1]
                if remaining <= 0:
                    new_page()
                    continue
                take = min(remaining, lines)
                pages[-1].append({"blockId": bid, "kind": "paragraph", "lines": take})
                page_used[-1] += take
                lines -= take
                if lines > 0:
                    new_page()
            ensure_space(lines)
            start_page = current_page_no()
            pages[-1].append({"blockId": bid, "kind": "paragraph", "lines": lines})
            page_used[-1] += lines
            block_spans[bid] = {"startPage": start_page, "endPage": current_page_no(),
                                "lines": lines, "kind": "paragraph"}
        elif btype == "image":
            lines = 7  # image + caption
            if block.get("pageBreakBefore") and page_used[-1] > 0:
                new_page()
            style = resolve_style(block.get("captionStyle") or "Caption")
            if style.get("keepWithNext"):
                lines = min(capacity, lines)
            ensure_space(lines)
            start_page = current_page_no()
            pages[-1].append({"blockId": bid, "kind": "image", "lines": lines})
            page_used[-1] += lines
            block_spans[bid] = {"startPage": start_page, "endPage": current_page_no(),
                                "lines": lines, "kind": "image"}
        elif btype == "table":
            caption = block.get("caption") or ""
            cap_lines = paragraph_lines(caption, units_per_line) if caption else 0
            rows = block.get("rows") or []
            header = 1 if block.get("headerRow") and rows else 0
            if block.get("pageBreakBefore") and page_used[-1] > 0:
                new_page()
            if cap_lines:
                ensure_space(min(cap_lines, capacity))
                pages[-1].append({"blockId": bid, "kind": "table_caption", "lines": cap_lines})
                page_used[-1] += cap_lines
            start_page = current_page_no()
            page_rows = [{"page": current_page_no(), "rows": []}]
            for ri, row in enumerate(rows):
                is_header = header and ri == 0
                if page_used[-1] + 1 > capacity:
                    new_page()
                    page_rows.append({"page": current_page_no(), "rows": []})
                    if header and not is_header and page_used[-1] + 1 <= capacity:
                        pages[-1].append({"blockId": bid, "kind": "table_header_repeat",
                                          "lines": 1})
                        page_used[-1] += 1
                pages[-1].append({"blockId": bid, "kind": "table_row", "lines": 1,
                                  "rowIndex": ri})
                page_used[-1] += 1
                page_rows[-1]["rows"].append(ri)
            if rows and len(page_rows) > 1:
                table_splits.append({"tableId": bid, "startPage": start_page,
                                     "endPage": current_page_no(), "pageRows": page_rows})
            block_spans[bid] = {"startPage": start_page, "endPage": current_page_no(),
                                "lines": len(rows) + cap_lines + (len(page_rows) - 1) * header,
                                "kind": "table"}
        else:
            # unknown block type should not silently vanish from layout
            lines = 1
            ensure_space(lines)
            start_page = current_page_no()
            pages[-1].append({"blockId": bid, "kind": btype, "lines": lines})
            page_used[-1] += lines
            block_spans[bid] = {"startPage": start_page, "endPage": current_page_no(),
                                "lines": lines, "kind": btype}
    return {
        "pageCount": len(pages),
        "unitsPerLine": units_per_line,
        "lineCapacity": capacity,
        "pages": [{"page": i + 1, "items": pages[i]} for i in range(len(pages))],
        "blockSpans": block_spans,
        "tableSplits": table_splits,
    }
