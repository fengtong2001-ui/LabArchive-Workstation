"""EXT-F05 headless review model: range comments, reply threads and tracked revisions.

Pure standard-library + sibling envelope model; no filesystem, GUI, network, Word/WPS or
external adapter/process access.  Review state is JSON-serializable and kept in an optional
session.review dict so legacy comment-only documents keep their old snapshot shape.
"""
from __future__ import annotations

import copy
import re

REVIEW_SCHEMA = "doc.review.v1"
DEFAULT_REVIEW_AUTHOR = "审阅者"
DEFAULT_REVIEW_INITIALS = "R"
MAX_AUTHOR_LENGTH = 80
MAX_INITIALS_LENGTH = 16
MAX_COMMENT_TEXT_LENGTH = 2000
MAX_REPLY_TEXT_LENGTH = 2000
MAX_REVISION_TEXT_LENGTH = 4000
REVISION_TYPES = ("insert", "delete")
REVISION_STATUSES = ("pending", "accepted", "rejected")
COMMENT_STATUSES = ("open",)
RANGE_COMMENT_KEYS = ("commentId", "blockId", "start", "end", "text", "author",
                      "initials", "selectedText", "status")
REPLY_KEYS = ("replyId", "rootCommentId", "parentCommentId", "author",
              "initials", "text")
REVISION_KEYS = ("revisionId", "author", "type", "blockId", "start", "end",
                 "text", "status")
REVIEW_KEYS = ("schema", "trackChanges", "reviewAuthor", "comments", "replies",
               "revisions", "commentOrder")


class ReviewError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code


def _error(reason, message, details=None, code="validation_failed"):
    raise ReviewError(reason, message, details, code)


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


def normalize_author(raw, field="author"):
    if not isinstance(raw, str):
        _error("invalid_author", f"{field} must be a non-empty string",
               {"field": field, "value": _safe_detail(raw)})
    value = raw.strip()
    if not value:
        _error("empty_author", f"{field} must not be empty",
               {"field": field})
    if len(value) > MAX_AUTHOR_LENGTH:
        _error("author_too_long", f"{field} is too long",
               {"field": field, "length": len(value), "maxLength": MAX_AUTHOR_LENGTH})
    return value


def normalize_initials(raw):
    if not isinstance(raw, str):
        _error("invalid_initials", "initials must be a non-empty string",
               {"initials": _safe_detail(raw)})
    value = raw.strip()
    if not value:
        _error("empty_initials", "initials must not be empty", {})
    if len(value) > MAX_INITIALS_LENGTH:
        _error("initials_too_long", "initials is too long",
               {"length": len(value), "maxLength": MAX_INITIALS_LENGTH})
    return value


def normalize_comment_text(raw):
    if not isinstance(raw, str):
        _error("invalid_comment_text", "comment text must be a string",
               {"value": _safe_detail(raw)})
    value = raw.strip()
    if not value:
        _error("empty_comment_text", "comment text must not be empty", {})
    if len(value) > MAX_COMMENT_TEXT_LENGTH:
        _error("comment_text_too_long", "comment text is too long",
               {"length": len(value), "maxLength": MAX_COMMENT_TEXT_LENGTH})
    return value


def normalize_reply_text(raw):
    if not isinstance(raw, str):
        _error("invalid_reply_text", "reply text must be a string",
               {"value": _safe_detail(raw)})
    value = raw.strip()
    if not value:
        _error("empty_reply_text", "reply text must not be empty", {})
    if len(value) > MAX_REPLY_TEXT_LENGTH:
        _error("reply_text_too_long", "reply text is too long",
               {"length": len(value), "maxLength": MAX_REPLY_TEXT_LENGTH})
    return value


def normalize_revision_text(raw):
    if not isinstance(raw, str):
        _error("invalid_revision_text", "revision text must be a string",
               {"value": _safe_detail(raw)})
    if not raw:
        _error("empty_revision_text", "revision text must not be empty", {})
    if len(raw) > MAX_REVISION_TEXT_LENGTH:
        _error("revision_text_too_long", "revision text is too long",
               {"length": len(raw), "maxLength": MAX_REVISION_TEXT_LENGTH})
    return raw


def normalize_offsets(start, end, text_length, reason="invalid_comment_range"):
    for value, name in ((start, "start"), (end, "end")):
        if isinstance(value, bool) or not isinstance(value, int):
            _error(reason, f"{name} must be an integer offset",
                   {"field": name, "value": _safe_detail(value)})
    if start < 0 or end <= start or end > int(text_length):
        _error(reason, "range must satisfy 0 <= start < end <= paragraph length",
               {"start": start, "end": end, "textLength": int(text_length)})
    return start, end


def normalize_comment_id(raw):
    if not isinstance(raw, str) or not raw.strip():
        _error("invalid_comment_id", "commentId must be a non-empty string",
               {"commentId": _safe_detail(raw)})
    return raw


def normalize_revision_id(raw):
    if not isinstance(raw, str) or not raw.strip():
        _error("invalid_revision_id", "revisionId must be a non-empty string",
               {"revisionId": _safe_detail(raw)})
    return raw


def make_range_comment(comment_id, block_id, start, end, block_text, text,
                       author, initials):
    comment_id = normalize_comment_id(comment_id)
    if not isinstance(block_id, str) or not block_id:
        _error("invalid_comment_anchor", "comment requires a paragraph blockId",
               {"blockId": _safe_detail(block_id)})
    text = normalize_comment_text(text)
    author = normalize_author(author)
    initials = normalize_initials(initials)
    start, end = normalize_offsets(start, end, len(block_text))
    selected = block_text[start:end]
    return {"commentId": comment_id, "blockId": block_id, "start": start,
            "end": end, "text": text, "author": author, "initials": initials,
            "selectedText": selected, "status": "open"}


def make_reply(reply_id, root_id, parent_id, text, author, initials):
    if not isinstance(reply_id, str) or not reply_id:
        _error("invalid_reply_id", "replyId must be a non-empty string",
               {"replyId": _safe_detail(reply_id)})
    return {"replyId": reply_id, "rootCommentId": root_id,
            "parentCommentId": parent_id, "author": normalize_author(author),
            "initials": normalize_initials(initials),
            "text": normalize_reply_text(text)}


def make_revision(revision_id, author, revision_type, block_id, start, end,
                  text):
    revision_id = normalize_revision_id(revision_id)
    if revision_type not in REVISION_TYPES:
        _error("invalid_revision_type", "revision type must be insert or delete",
               {"type": _safe_detail(revision_type)})
    if not isinstance(block_id, str) or not block_id:
        _error("invalid_revision_target", "revision requires a paragraph blockId",
               {"blockId": _safe_detail(block_id)})
    text = normalize_revision_text(text)
    for value, name in ((start, "start"), (end, "end")):
        if isinstance(value, bool) or not isinstance(value, int):
            _error("invalid_revision_range", f"{name} must be an integer offset",
                   {"field": name, "value": _safe_detail(value)})
    if start < 0 or end <= start or end - start != len(text):
        _error("invalid_revision_range",
               "revision range must match non-empty text length",
               {"start": start, "end": end, "textLength": len(text)})
    return {"revisionId": revision_id, "author": normalize_author(author),
            "type": revision_type, "blockId": block_id, "start": start,
            "end": end, "text": text, "status": "pending"}


def ensure_review_state(review, legacy_comments):
    if review is not None:
        return review
    return {"schema": REVIEW_SCHEMA, "trackChanges": False,
            "reviewAuthor": DEFAULT_REVIEW_AUTHOR, "comments": [], "replies": [],
            "revisions": [],
            "commentOrder": [c.get("commentId") for c in (legacy_comments or [])
                             if isinstance(c, dict)]}


def _pending_revisions(review, block_id=None):
    if not review:
        return []
    return [r for r in review.get("revisions") or []
            if r.get("status") == "pending"
            and (block_id is None or r.get("blockId") == block_id)]


def check_pending_overlap(review, block_id, start, end, exclude_ids=()):
    for rev in _pending_revisions(review, block_id):
        if rev.get("revisionId") in exclude_ids:
            continue
        rs, re_ = rev.get("start", 0), rev.get("end", 0)
        if start == end:
            overlap = rs < start < re_
        else:
            overlap = rs < end and re_ > start
        if overlap:
            _error("revision_overlap",
                   "edit range overlaps a pending revision in this paragraph",
                   {"blockId": block_id, "edit": [start, end],
                    "revisionId": rev.get("revisionId"),
                    "revisionRange": [rs, re_]})


def adjust_pending_revisions(review, block_id, start, end, new_len,
                             exclude_ids=()):
    if review is None:
        return
    delta = int(new_len) - (int(end) - int(start))
    if delta == 0:
        return
    for rev in review.get("revisions") or []:
        if rev.get("status") != "pending" or rev.get("blockId") != block_id:
            continue
        if rev.get("revisionId") in exclude_ids:
            continue
        rs, re_ = rev.get("start", 0), rev.get("end", 0)
        if re_ <= start:
            continue
        if rs >= end:
            rev["start"] = rs + delta
            rev["end"] = re_ + delta
            continue
        _error("revision_overlap",
               "edit range overlaps a pending revision in this paragraph",
               {"blockId": block_id, "edit": [start, end],
                "revisionId": rev.get("revisionId"),
                "revisionRange": [rs, re_]})


def find_root_comment(legacy_comments, review, comment_or_reply_id):
    comment_id = comment_or_reply_id
    if not isinstance(comment_id, str) or not comment_id:
        return None
    for c in legacy_comments or []:
        if isinstance(c, dict) and c.get("commentId") == comment_id:
            return {"kind": "legacy", "rootCommentId": comment_id, "record": c,
                    "parentCommentId": comment_id}
    if review:
        for c in review.get("comments") or []:
            if c.get("commentId") == comment_id:
                return {"kind": "range", "rootCommentId": comment_id,
                        "record": c, "parentCommentId": comment_id}
        for rep in review.get("replies") or []:
            if rep.get("replyId") == comment_id:
                root = rep.get("rootCommentId")
                for c in (legacy_comments or []):
                    if isinstance(c, dict) and c.get("commentId") == root:
                        return {"kind": "legacy", "rootCommentId": root,
                                "record": c, "parentCommentId": comment_id}
                for c in review.get("comments") or []:
                    if c.get("commentId") == root:
                        return {"kind": "range", "rootCommentId": root,
                                "record": c, "parentCommentId": comment_id}
    return None


def replies_for_root(review, root_id):
    out = []
    if not review:
        return out
    seq = 0
    for rep in review.get("replies") or []:
        if rep.get("rootCommentId") != root_id:
            continue
        seq += 1
        item = copy.deepcopy(rep)
        item["sequence"] = seq
        out.append(item)
    return out


def comment_view(kind, record, review, block_texts):
    replies = replies_for_root(review, record.get("commentId"))
    if kind == "legacy":
        target = record.get("targetBlockId")
        if block_texts is not None:
            orphaned = target not in block_texts
        else:
            orphaned = True
        view = {
            "commentId": record.get("commentId"),
            "author": record.get("author"),
            "initials": record.get("initials"),
            "text": record.get("text"),
            "status": "open",
            "anchor": {"type": "block", "blockId": target},
            "targetBlockId": target,
            "range": None,
            "blockId": target,
            "orphaned": orphaned,
            "stale": orphaned,
            "replies": replies,
            "replyCount": len(replies),
        }
        return view
    block_id = record.get("blockId")
    start, end = record.get("start"), record.get("end")
    block_text = block_texts.get(block_id) if block_texts is not None else None
    orphaned = block_text is None
    current = ""
    if not orphaned and isinstance(start, int) and isinstance(end, int) \
            and 0 <= start <= end <= len(block_text):
        current = block_text[start:end]
    selected = record.get("selectedText", "")
    stale = orphaned or current != selected
    view = {
        "commentId": record.get("commentId"),
        "author": record.get("author"),
        "initials": record.get("initials"),
        "text": record.get("text"),
        "status": record.get("status", "open"),
        "anchor": {"type": "range", "blockId": block_id, "start": start,
                   "end": end, "selectedText": selected},
        "targetBlockId": block_id,
        "range": {"blockId": block_id, "start": start, "end": end,
                  "selectedText": selected, "currentText": current},
        "blockId": block_id,
        "start": start,
        "end": end,
        "selectedText": selected,
        "currentText": current,
        "orphaned": orphaned,
        "stale": stale,
        "replies": replies,
        "replyCount": len(replies),
    }
    return view


def find_comment_record(legacy_comments, review, comment_id):
    for c in legacy_comments or []:
        if isinstance(c, dict) and c.get("commentId") == comment_id:
            return "legacy", c
    if review:
        for c in review.get("comments") or []:
            if c.get("commentId") == comment_id:
                return "range", c
    return None, None


def ordered_comment_ids(legacy_comments, review):
    ids = []
    seen = set()
    if review is not None:
        for cid in review.get("commentOrder") or []:
            if isinstance(cid, str) and cid not in seen:
                ids.append(cid)
                seen.add(cid)
    for c in legacy_comments or []:
        if isinstance(c, dict) and c.get("commentId") not in seen:
            ids.append(c.get("commentId"))
            seen.add(c.get("commentId"))
    if review:
        for c in review.get("comments") or []:
            if isinstance(c, dict) and c.get("commentId") not in seen:
                ids.append(c.get("commentId"))
                seen.add(c.get("commentId"))
    return ids


def list_comment_views(legacy_comments, review, block_texts, block_id=None):
    legacy_map = {c.get("commentId"): c for c in (legacy_comments or [])
                  if isinstance(c, dict)}
    range_map = {c.get("commentId"): c for c in ((review or {}).get("comments") or [])
                 if isinstance(c, dict)}
    views = []
    for cid in ordered_comment_ids(legacy_comments, review):
        if cid in legacy_map:
            rec = legacy_map[cid]
            if block_id is not None and rec.get("targetBlockId") != block_id:
                continue
            views.append(comment_view("legacy", rec, review, block_texts))
        elif cid in range_map:
            rec = range_map[cid]
            if block_id is not None and rec.get("blockId") != block_id:
                continue
            views.append(comment_view("range", rec, review, block_texts))
    return views


def validate_review_snapshot(review, blocks, legacy_comments):
    if not isinstance(review, dict) or review.get("schema") != REVIEW_SCHEMA:
        raise ValueError("invalid review snapshot schema")
    if set(review) != set(REVIEW_KEYS):
        raise ValueError("review snapshot has unexpected fields")
    if not isinstance(review.get("trackChanges"), bool):
        raise ValueError("review trackChanges must be boolean")
    if not isinstance(blocks, list):
        raise ValueError("review snapshot requires blocks list")
    if not isinstance(legacy_comments, list):
        raise ValueError("review snapshot requires legacy comments list")
    try:
        author = normalize_author(review.get("reviewAuthor"), "reviewAuthor")
    except ReviewError as exc:
        raise ValueError("invalid review snapshot: " + exc.message)
    legacy_ids = set()
    for c in legacy_comments:
        if not isinstance(c, dict) or not isinstance(c.get("commentId"), str):
            raise ValueError("invalid legacy comment in review snapshot")
        if c.get("commentId") in legacy_ids:
            raise ValueError("duplicate legacy commentId in review snapshot")
        legacy_ids.add(c.get("commentId"))
    block_texts = {}
    for b in blocks:
        if not isinstance(b, dict) or not isinstance(b.get("id"), str):
            raise ValueError("invalid block in review snapshot")
        if b.get("type") == "paragraph":
            text_parts = []
            for run in b.get("runs") or []:
                if isinstance(run, dict) and run.get("type") == "text":
                    text_parts.append(str(run.get("text", "")))
            block_texts[b["id"]] = "".join(text_parts)
    raw_comments = review.get("comments")
    if not isinstance(raw_comments, list):
        raise ValueError("review comments must be a list")
    comments = []
    comment_ids = set(legacy_ids)
    for raw in raw_comments:
        if not isinstance(raw, dict) or set(raw) != set(RANGE_COMMENT_KEYS):
            raise ValueError("invalid review range comment structure")
        try:
            cid = normalize_comment_id(raw.get("commentId"))
            if cid in comment_ids:
                raise ReviewError("duplicate_comment_id", "duplicate commentId",
                                  {"commentId": cid})
            bid = raw.get("blockId")
            if not isinstance(bid, str) or not bid:
                raise ReviewError("invalid_comment_anchor", "comment blockId invalid", {})
            start, end = raw.get("start"), raw.get("end")
            for value in (start, end):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ReviewError("invalid_comment_range", "comment offsets invalid", {})
            if start < 0 or end <= start:
                raise ReviewError("invalid_comment_range", "comment offsets invalid", {})
            text = normalize_comment_text(raw.get("text"))
            auth = normalize_author(raw.get("author"))
            init = normalize_initials(raw.get("initials"))
            selected = raw.get("selectedText")
            if not isinstance(selected, str) or not selected:
                raise ReviewError("invalid_comment_anchor", "selectedText must be non-empty", {})
            if raw.get("status") not in COMMENT_STATUSES:
                raise ReviewError("invalid_comment_status", "invalid comment status", {})
        except ReviewError as exc:
            raise ValueError("invalid review range comment: " + exc.message)
        comment_ids.add(cid)
        comments.append(copy.deepcopy(raw))
    raw_replies = review.get("replies")
    if not isinstance(raw_replies, list):
        raise ValueError("review replies must be a list")
    replies = []
    seen_reply_ids = set()
    reply_roots = {}
    for raw in raw_replies:
        if not isinstance(raw, dict) or set(raw) != set(REPLY_KEYS):
            raise ValueError("invalid review reply structure")
        try:
            rid = raw.get("replyId")
            if not isinstance(rid, str) or not rid:
                raise ReviewError("invalid_reply_id", "replyId must be non-empty", {})
            if rid in seen_reply_ids or rid in comment_ids:
                raise ReviewError("duplicate_reply_id", "duplicate replyId", {"replyId": rid})
            root = raw.get("rootCommentId")
            parent = raw.get("parentCommentId")
            if root not in comment_ids:
                raise ReviewError("comment_not_found", "reply root missing", {"commentId": root})
            if parent != root:
                if parent not in seen_reply_ids and parent not in comment_ids:
                    raise ReviewError("reply_parent_not_found", "reply parent missing",
                                      {"replyId": rid, "parentCommentId": parent})
                if parent in reply_roots and reply_roots[parent] != root:
                    raise ReviewError("reply_thread_mismatch", "reply parent root mismatch", {})
            norm_author = normalize_author(raw.get("author"))
            norm_initials = normalize_initials(raw.get("initials"))
            norm_text = normalize_reply_text(raw.get("text"))
        except ReviewError as exc:
            raise ValueError("invalid review reply: " + exc.message)
        seen_reply_ids.add(rid)
        reply_roots[rid] = root
        replies.append(copy.deepcopy(raw))
    raw_revisions = review.get("revisions")
    if not isinstance(raw_revisions, list):
        raise ValueError("review revisions must be a list")
    revisions = []
    seen_rev_ids = set()
    pending_by_block = {}
    for raw in raw_revisions:
        if not isinstance(raw, dict) or set(raw) != set(REVISION_KEYS):
            raise ValueError("invalid review revision structure")
        try:
            rid = normalize_revision_id(raw.get("revisionId"))
            if rid in seen_rev_ids:
                raise ReviewError("duplicate_revision_id", "duplicate revisionId", {"revisionId": rid})
            rtype = raw.get("type")
            if rtype not in REVISION_TYPES:
                raise ReviewError("invalid_revision_type", "invalid revision type", {})
            status = raw.get("status")
            if status not in REVISION_STATUSES:
                raise ReviewError("invalid_revision_status", "invalid revision status", {})
            bid = raw.get("blockId")
            if not isinstance(bid, str) or not bid:
                raise ReviewError("invalid_revision_target", "invalid revision blockId", {})
            start, end = raw.get("start"), raw.get("end")
            for value in (start, end):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ReviewError("invalid_revision_range", "invalid revision offsets", {})
            text = normalize_revision_text(raw.get("text"))
            if start < 0 or end <= start or end - start != len(text):
                raise ReviewError("invalid_revision_range", "revision range/text mismatch", {})
            norm_author = normalize_author(raw.get("author"))
        except ReviewError as exc:
            raise ValueError("invalid review revision: " + exc.message)
        if status == "pending":
            if bid not in block_texts:
                raise ValueError("pending revision references missing paragraph block")
            if end > len(block_texts[bid]) or block_texts[bid][start:end] != text:
                raise ValueError("pending revision range does not match visible block text")
            for other in pending_by_block.get(bid, []):
                if start < other[1] and end > other[0]:
                    raise ValueError("pending revisions overlap in same block")
            pending_by_block.setdefault(bid, []).append((start, end))
        seen_rev_ids.add(rid)
        revisions.append(copy.deepcopy(raw))
    order = review.get("commentOrder")
    if not isinstance(order, list) or any(not isinstance(x, str) for x in order):
        raise ValueError("review commentOrder must be a string list")
    if len(set(order)) != len(order) or set(order) != comment_ids:
        raise ValueError("review commentOrder must list each commentId once")
    return {"schema": REVIEW_SCHEMA, "trackChanges": review["trackChanges"],
            "reviewAuthor": author, "comments": comments, "replies": replies,
            "revisions": revisions, "commentOrder": list(order)}


F05_PROFILE = {
    "profileId": "word-review-comments-track-changes-f05-headless",
    "label": "F05 Word 批注回复、作者范围与修订接受拒绝（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-F05",
    "catalogId": "F05",
    "gapCardId": "GAP-EXT-word-F05-macos-arm64",
    "notRealDesktopAcceptance": True,
}

F05_CAPABILITIES = [
    {
        "id": "f05_range_comments_authors_unicode",
        "title": "精确单段批注范围、作者/缩写与 Unicode",
        "status": "supported",
        "publicApi": ["DocumentSession.add_comment_range",
                      "DocumentSession.add_comment", "DocumentSession.get_comment",
                      "DocumentSession.list_comments"],
        "note": "Exact character offsets within one paragraph block (Python Unicode code points), selectedText/currentText/stale/orphaned, non-empty author/initials with length caps and Unicode/Chinese, stable commentId, query views; legacy add_comment shape/doc.comments preserved.",
    },
    {
        "id": "f05_reply_threads",
        "title": "批注回复线程与多线程隔离",
        "status": "supported",
        "publicApi": ["DocumentSession.reply_to_comment",
                      "DocumentSession.comment_thread",
                      "DocumentSession.list_comments"],
        "note": "Replies attach to a root comment or reply (flattened into the root thread with parentCommentId/rootCommentId), deterministic order, stable replyId, cross-comment isolation, reply-to-reply validation, Unicode author/text and length/type errors.",
    },
    {
        "id": "f05_tracked_revisions_insert_delete_replace",
        "title": "修订追踪（插入/删除/替换）与多作者/多段隔离",
        "status": "supported",
        "publicApi": ["DocumentSession.enable_track_changes",
                      "DocumentSession.set_review_author",
                      "DocumentSession.get_track_changes",
                      "DocumentSession.insert_text_at",
                      "DocumentSession.insert_text",
                      "DocumentSession.delete_text",
                      "DocumentSession.replace_text",
                      "DocumentSession.list_revisions"],
        "note": "When tracking is on, text insertions/deletions/replacements create pending insert/delete revisions with author, blockId, offsets and text; pending deletions remain visible until acceptance; multi-author and multi-paragraph revisions stay independent; overlaps with pending revisions are rejected atomically.",
    },
    {
        "id": "f05_accept_reject_undo_redo",
        "title": "修订接受/拒绝/全部与撤销重做",
        "status": "supported",
        "publicApi": ["DocumentSession.accept_revision",
                      "DocumentSession.reject_revision",
                      "DocumentSession.accept_all_revisions",
                      "DocumentSession.reject_all_revisions",
                      "DocumentSession.undo", "DocumentSession.redo"],
        "note": "Accept insert keeps text, reject insert removes it; accept delete removes pending-delete text, reject delete keeps/restores original text; single/all operations in deterministic descending-offset order, resolved statuses retained, repeated/unknown/corrupt operations rejected atomically, und/redo restores exact prior state.",
    },
    {
        "id": "f05_review_snapshot_reopen_legacy_shape",
        "title": "审阅状态可选快照、严格校验与旧形状兼容",
        "status": "supported",
        "publicApi": ["DocumentSession.to_snapshot", "DocumentSession.from_snapshot"],
        "note": "Optional top-level review key only when F05 state exists; legacy section/comment snapshots keep exact old keys and add_comment/doc.comments/export shape unchanged; range comments, replies, tracking flag/author and revisions restore with strict validation, deterministic ordering and continued editing/undo.",
    },
    {
        "id": "f05_layout_and_structural_scope_limits",
        "title": "单段纯文本范围与结构级操作限制",
        "status": "limited_degradation",
        "publicApi": None,
        "note": "Character ranges only within one paragraph plain-text block (no cross-block/table/rich-format ranges, no resolved/delete-comment/lifecycle UI); tracked deletions remain visible in paragraph text until accepted (no strikethrough visual markup); paragraph insert/split/whole-block delete are not tracked as revisions (delete_block rejects pending revisions); comment anchors are immutable offsets and may become stale/orphaned after edits/deletion; legacy DOCX export still writes only legacy flat comments.xml and ignores range comments/replies/revisions/tracking.",
    },
    {
        "id": "f05_native_word_wps_review_parts_gui",
        "title": "原生 Word/WPS 批注线程/修订部件与审阅窗格 GUI",
        "status": "unsupported",
        "publicApi": None,
        "note": "No native DOCX comments replies/tracked-change w:ins/w:del/revision-accept-reject parts write-back, no Word/WPS review pane, author metadata UI, comment resolution UI or GUI editing; adapters/doc_formats remains unchanged and rejects tracked changes on import.",
    },
    {
        "id": "f05_real_word_wps_reopen_parity",
        "title": "真实 Word/WPS 重开批注/回复/修订与接受拒绝对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Not compared against genuine Word/WPS reopen of comments, replies, author metadata, tracked insert/delete/replace revisions, accept/reject/undo or review pane layout; no external desktop software installed, launched or used on real documents.",
    },
    {
        "id": "f05_real_gui_review_pane_visual_parity",
        "title": "真实审阅窗格/GUI/作者元数据/目视验收对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No GUI review pane, comment balloons, track-changes display, IME/author UI, print preview or visual acceptance was verified; no real user documents/config touched.",
    },
]

F05_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "word-review-comments-track-changes-f05-headless",
    "policy": "headless boundary: no Microsoft Word/WPS/LibreOffice/GUI launch; no download/install; no real user document/config read or write",
    "softwareStatement": "Microsoft Word, WPS Writer and LibreOffice Writer desktop software were not downloaded, installed or launched by this card; real Word/WPS comment/reply/tracked-revision reopen parity, review pane layout, author metadata, accept/reject behavior and DOCX revision parts were not compared",
    "nativeFormats": [".docx", ".doc", ".rtf", ".odt"],
    "features": {
        "wordWpsCommentRangeAuthorParity": False,
        "wordWpsReplyThreadReopenParity": False,
        "wordWpsTrackedInsertDeleteReplaceParity": False,
        "wordWpsAcceptRejectUndoRedoParity": False,
        "nativeDocxCommentsRepliesRevisionsWriteBack": False,
        "reviewPaneBalloonsLayoutParity": False,
        "guiAuthorMetadataInteraction": False,
        "visualAcceptance": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Word/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Word, WPS, LibreOffice, any GUI toolkit, printer driver or any real user document/data/config.",
}


def f05_profile_info():
    return copy.deepcopy(F05_PROFILE)


def f05_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in F05_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": f05_profile_info(),
        "capabilities": copy.deepcopy(F05_CAPABILITIES),
        "summary": counts,
        "total": len(F05_CAPABILITIES),
        "unsupportedCodes": {
            "f05_native_word_wps_review_parts_gui": "unsupported",
            "f05_real_word_wps_reopen_parity": "unverified_external",
            "f05_real_gui_review_pane_visual_parity": "unverified_external",
        },
        "disclaimer": "F05 supports only internal headless single-paragraph range comments, author/Unicode validation, reply threads, text-level tracked insert/delete/replace revisions, single/all accept/reject with undo/redo, optional review snapshot persistence and legacy comment/DOCX compatibility; real Word/WPS review pane/reopen parity, native DOCX comment replies/revision parts, GUI/balloons/visual acceptance remain unverified or unsupported.",
    }


def f05_unverified_external_report():
    return copy.deepcopy(F05_UNVERIFIED_EXTERNAL)
