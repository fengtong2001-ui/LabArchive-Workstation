"""Read-only legacy source inventory and migration preview/diff (MIG-01).

Only an explicit caller-supplied source copy root carrying the synthetic marker
schema labarchive.legacy.workspace.v1 is inspected.  No file under the source
root is ever created, modified or deleted; no real user library is discovered.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path

from .capabilities import LEGACY_SCHEMA, PROFILE_ID
from .envelope import canonical_json, error_response, ok

METADATA_FILES = {"legacy-version.json", "folders.json", "room.json"}
KNOWN_LOCATIONS = {"home", "desk", "shelf", "rack", "left", "right", "pocket"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".log"}
DOC_EXTS = {".docx", ".ppt", ".pptx", ".xlsx", ".pdf", ".odt", ".rtf"}


def _err(code, message, reason, details=None):
    return error_response(code, message, reason=reason, details=details,
                          trace_id="migration-inspect")


def _sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _infer_kind(rel):
    ext = Path(rel).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in TEXT_EXTS:
        return "text"
    if ext == ".docx":
        return "word"
    if ext == ".pptx":
        return "slides"
    if ext in (".xlsx", ".csv"):
        return "sheet" if ext == ".xlsx" else "text"
    if ext == ".pdf":
        return "pdf"
    if ext == ".dat":
        return "other"
    return "other"


def _classify_file(rel, object_kind=None):
    ext = Path(rel).suffix.lower()
    if ext in IMAGE_EXTS:
        return "migratable", "image", None
    if ext in TEXT_EXTS:
        return "migratable", "text", None
    if ext in DOC_EXTS:
        return "migratable", _infer_kind(rel), None
    if ext == ".dat":
        return "needs_confirmation", "other", "unclassified_legacy_kind"
    return "unsupported", "other", "unsupported_legacy_format"


def _validate_notebook(doc, relative_path):
    if not isinstance(doc, dict):
        raise ValueError("notebook must be object")
    pages = doc.get("pages")
    if (doc.get("version") != 1 or not isinstance(doc.get("id"), str)
            or not doc.get("id") or not isinstance(doc.get("name"), str)
            or doc.get("paper") not in ("lined", "grid")
            or not isinstance(pages, list) or len(pages) < 2 or len(pages) % 2 != 0):
        raise ValueError("invalid notebook metadata")
    for page_index, page in enumerate(pages):
        if not isinstance(page, list):
            raise ValueError("notebook page must be list")
        for entry in page:
            if not isinstance(entry, dict):
                raise ValueError("notebook entry must be object")
            x, y, w = entry.get("x"), entry.get("y"), entry.get("w")
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                       for v in (x, y, w)):
                raise ValueError("notebook entry coordinates invalid")
            if not (0 <= float(x) <= 432 and 0 <= float(y) <= 576
                    and 0.1 <= float(w) <= 432):
                raise ValueError("notebook entry outside paper")
            if entry.get("asset") is not None:
                if (not isinstance(entry.get("asset"), str)
                        or not entry.get("asset")
                        or not isinstance(entry.get("ratio"), (int, float))
                        or float(entry.get("ratio", 0)) <= 0
                        or entry.get("angle") is None):
                    raise ValueError("notebook photo entry invalid")
            elif not isinstance(entry.get("text"), str):
                raise ValueError("notebook text entry invalid")
    return True


def _manifest_entries(files):
    entries = []
    for rel, raw in sorted(files.items()):
        entries.append({"relativePath": rel, "size": len(raw),
                        "sha256": _sha_bytes(raw)})
    digest = "sha256:" + _sha_text(canonical_json(entries))
    return entries, digest


def _read_source_tree(root):
    files = {}
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs.sort()
        names.sort()
        cur = Path(current)
        for d in dirs:
            p = cur / d
            if p.is_symlink():
                raise ValueError("symlink_not_allowed:" + p.relative_to(root).as_posix())
        for name in names:
            p = cur / name
            if p.is_symlink():
                raise ValueError("symlink_not_allowed:" + p.relative_to(root).as_posix())
            if not p.is_file():
                raise ValueError("non_regular_file:" + p.relative_to(root).as_posix())
            rel = p.relative_to(root).as_posix()
            files[rel] = p.read_bytes()
    return files


def inspect_source(source_root):
    try:
        root = Path(source_root).resolve()
    except Exception as exc:
        return _err("invalid_request", "invalid source root: %s" % exc,
                    "invalid_source_root")
    if (not root.exists() or not root.is_dir()
            or root == Path("/") or root == Path.home()):
        return _err("invalid_request",
                    "source root must be an explicit existing non-home directory",
                    "invalid_source_root")
    try:
        files = _read_source_tree(root)
    except ValueError as exc:
        return _err("validation_failed", str(exc), "unsafe_source_entry")
    marker_rel = "legacy-version.json"
    if marker_rel not in files:
        return _err("unsupported_format",
                    "missing legacy-version.json marker; refusing to inspect arbitrary directory",
                    "unsupported_legacy_schema")
    try:
        marker = json.loads(files[marker_rel].decode("utf-8"))
    except Exception as exc:
        return _err("unsupported_format", "legacy marker is not JSON: %s" % exc,
                    "invalid_legacy_marker")
    if not isinstance(marker, dict) or marker.get("schema") != LEGACY_SCHEMA:
        return _err("unsupported_format",
                    "unsupported legacy marker schema (expected %s)" % LEGACY_SCHEMA,
                    "unsupported_legacy_schema",
                    {"schema": marker.get("schema") if isinstance(marker, dict) else None})
    source_version = marker.get("sourceVersion")
    if not isinstance(source_version, str) or not source_version:
        return _err("validation_failed", "legacy marker needs sourceVersion",
                    "invalid_legacy_marker")
    for required in ("folders.json", "room.json"):
        if required not in files:
            return _err("not_found", "legacy source missing %s" % required,
                        "legacy_source_incomplete", {"file": required})
    try:
        folders = json.loads(files["folders.json"].decode("utf-8"))
        room = json.loads(files["room.json"].decode("utf-8"))
    except Exception as exc:
        return _err("validation_failed", "legacy JSON parse failed: %s" % exc,
                    "invalid_legacy_json")
    if not isinstance(folders, list) or not all(isinstance(r, dict) for r in folders):
        return _err("validation_failed", "folders.json must be a list of root objects",
                    "invalid_legacy_folders")
    roots_by_id = {}
    for item in folders:
        rid = item.get("id")
        if not isinstance(rid, str) or not rid or rid in roots_by_id:
            return _err("validation_failed", "folder root id invalid or duplicated",
                        "invalid_legacy_folders")
        roots_by_id[rid] = item
    if not isinstance(room, dict) or not isinstance(room.get("objects"), list):
        return _err("validation_failed", "room.json must contain objects list",
                    "invalid_legacy_room")
    objects_raw = room.get("objects")
    for obj in objects_raw:
        if not isinstance(obj, dict) or not isinstance(obj.get("objectId"), str):
            return _err("validation_failed", "room object malformed",
                        "invalid_legacy_room")
    drafts_raw = room.get("drafts") if isinstance(room.get("drafts"), dict) else {}
    manifest_entries, source_digest = _manifest_entries(files)

    # Notebook discovery and validation
    notebooks = []
    notebook_by_json_rel = {}
    notebook_dir_by_name = {}
    for rel in sorted(files):
        if not rel.endswith("/记录本.json") and rel != "记录本.json":
            continue
        nb_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
        try:
            doc = json.loads(files[rel].decode("utf-8"))
            _validate_notebook(doc, rel)
        except Exception as exc:
            return _err("validation_failed", "invalid legacy notebook %s: %s" % (rel, exc),
                        "invalid_legacy_notebook", {"relativePath": rel})
        photo_refs = []
        pages_detail = []
        for page_idx, page in enumerate(doc["pages"]):
            entries = []
            for entry in page:
                if entry.get("asset") is not None:
                    asset_key = entry["asset"]
                    photo_rel = ((nb_dir + "/照片/" if nb_dir else "照片/")
                                 + asset_key + ".jpg")
                    present = photo_rel in files
                    photo_ref = {
                        "assetKey": asset_key,
                        "page": page_idx + 1,
                        "caption": entry.get("caption"),
                        "relativePath": photo_rel,
                        "present": present,
                        "status": "present" if present else "offline",
                        "reason": None if present else "missing_legacy_photo",
                    }
                    photo_refs.append(photo_ref)
                    entries.append({"type": "photo", "asset": asset_key,
                                    "caption": entry.get("caption"),
                                    "x": entry["x"], "y": entry["y"], "w": entry["w"],
                                    "ratio": entry["ratio"], "angle": entry["angle"]})
                else:
                    entries.append({"type": "text", "text": entry.get("text"),
                                    "x": entry["x"], "y": entry["y"], "w": entry["w"]})
            pages_detail.append({"page": page_idx + 1, "entries": entries})
        nb = {
            "notebookId": doc["id"], "name": doc["name"], "paper": doc["paper"],
            "version": doc["version"], "relativePath": rel,
            "directory": nb_dir,
            "contentSha256": _sha_bytes(files[rel]),
            "size": len(files[rel]),
            "pages": len(doc["pages"]),
            "pageNumbers": list(range(1, len(doc["pages"]) + 1)),
            "pageEntryCounts": [len(p) for p in doc["pages"]],
            "pagesDetail": pages_detail,
            "photoRefs": photo_refs,
            "objectId": None,
            "assetKey": None,
        }
        notebooks.append(nb)
        notebook_by_json_rel[rel] = nb
        if nb_dir:
            notebook_dir_by_name[doc["name"]] = nb

    # Objects normalized and linked by relative path/notebook name
    objects_sorted = sorted(objects_raw, key=lambda o: o["objectId"])
    object_by_relative_path = {}
    for obj in objects_sorted:
        md = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        rel = md.get("relativePath")
        if isinstance(rel, str) and rel:
            object_by_relative_path.setdefault(rel, []).append(obj)
        if md.get("notebook"):
            for nb in notebooks:
                if nb["name"] == md.get("notebook"):
                    nb["objectId"] = obj["objectId"]

    # Actual payload files
    file_items = []
    for rel in sorted(k for k in files if k not in METADATA_FILES):
        raw = files[rel]
        if rel in notebook_by_json_rel:
            nb = notebook_by_json_rel[rel]
            category, kind, reason = "migratable", "notebook", None
        elif any(rel.startswith(nb["directory"] + "/照片/")
                 and Path(rel).stem == ref["assetKey"]
                 for nb in notebooks for ref in nb["photoRefs"]):
            category, kind, reason = "migratable", "photo", None
        else:
            obj_kind = None
            refs = object_by_relative_path.get(rel)
            if refs:
                obj_kind = refs[0].get("kind")
            category, kind, reason = _classify_file(rel, obj_kind)
        asset_key = None
        if category == "migratable":
            asset_key = "mig-asset-" + _sha_text("legacy-asset:" + rel)[:16]
        item = {
            "legacyItemId": None,
            "relativePath": rel,
            "name": Path(rel).name,
            "directory": str(Path(rel).parent.as_posix()) if "/" in rel else "",
            "size": len(raw),
            "sha256": _sha_bytes(raw),
            "kind": kind,
            "category": category,
            "reason": reason,
            "migrated": category == "migratable",
            "assetKey": asset_key,
            "targetLocator": ("legacy/" + rel) if category == "migratable" else None,
            "workspaceCopyPath": ("workspace/" + rel) if category == "migratable" else None,
            "preserveRelativePath": True,
            "objectIds": [o["objectId"] for o in object_by_relative_path.get(rel, [])],
        }
        if rel in notebook_by_json_rel:
            nb = notebook_by_json_rel[rel]
            nb["assetKey"] = asset_key
            item["notebook"] = {
                "notebookId": nb["notebookId"], "name": nb["name"],
                "paper": nb["paper"], "pages": nb["pages"],
                "pageEntryCounts": nb["pageEntryCounts"],
                "photoMissing": sum(1 for r in nb["photoRefs"] if not r["present"]),
            }
        for nb in notebooks:
            for ref in nb["photoRefs"]:
                if (ref["relativePath"] == rel and ref["present"]
                        and rel.startswith(nb["directory"] + "/照片/")):
                    item["notebookPhotoFor"] = {"notebookId": nb["notebookId"],
                                               "assetKey": ref["assetKey"]}
        file_items.append(item)
    for idx, item in enumerate(file_items, 1):
        item["legacyItemId"] = "legacy-file-%04d" % idx

    # Offline references: missing object files and missing notebook photos
    offline_items = []
    for obj in objects_sorted:
        md = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        rel = md.get("relativePath")
        if not isinstance(rel, str) or not rel:
            continue
        if rel in files or rel in notebook_by_json_rel:
            continue
        root_info = roots_by_id.get(obj.get("rootId"), {})
        reason = ("offline_root_unavailable"
                  if bool(root_info.get("offline")) else "missing_legacy_file")
        offline_items.append({
            "legacyItemId": None, "relativePath": rel,
            "name": Path(rel).name, "kind": obj.get("kind", "other"),
            "category": "offline", "reason": reason, "migrated": False,
            "assetKey": None, "targetLocator": None,
            "workspaceCopyPath": None, "size": None, "sha256": None,
            "objectIds": [obj["objectId"]], "rootId": obj.get("rootId"),
            "rootOffline": bool(root_info.get("offline")),
            "sourceAvailable": False,
        })
    for nb in notebooks:
        for ref in nb["photoRefs"]:
            if ref["present"]:
                continue
            offline_items.append({
                "legacyItemId": None, "relativePath": ref["relativePath"],
                "name": Path(ref["relativePath"]).name, "kind": "photo",
                "category": "offline", "reason": "missing_legacy_photo",
                "migrated": False, "assetKey": None, "targetLocator": None,
                "workspaceCopyPath": None, "size": None, "sha256": None,
                "objectIds": [],
                "notebookId": nb["notebookId"], "photoAssetKey": ref["assetKey"],
                "page": ref["page"], "sourceAvailable": False,
            })
    offline_items.sort(key=lambda x: x["relativePath"])
    for idx, item in enumerate(offline_items, 1):
        item["legacyItemId"] = "legacy-offline-%04d" % idx

    # Map notebook photo refs to file items
    by_rel = {it["relativePath"]: it for it in file_items + offline_items}
    for nb in notebooks:
        for ref in nb["photoRefs"]:
            rel = ref["relativePath"]
            if ref["present"] and rel in by_rel:
                ref["legacyItemId"] = by_rel[rel]["legacyItemId"]
                ref["assetKeyTarget"] = by_rel[rel]["assetKey"]

    # Objects mapping + layout additions
    object_mappings = []
    layout_additions = []
    for obj in objects_sorted:
        md = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
        rel = md.get("relativePath")
        if not rel and md.get("notebook"):
            for nb in notebooks:
                if nb["name"] == md.get("notebook"):
                    rel = nb["relativePath"]
                    break
        item = by_rel.get(rel) if rel else None
        loc = obj.get("loc")
        position = copy.deepcopy(obj.get("position"))
        addition = None
        if loc not in KNOWN_LOCATIONS:
            addition = {
                "legacyLayoutAdditionId": "layout-add-%04d" % (len(layout_additions) + 1),
                "objectId": obj["objectId"], "name": obj.get("name"),
                "originalLoc": loc, "position": position,
                "note": "legacy layout location cannot be mapped; preserved in layoutInfoAdditions",
            }
            layout_additions.append(addition)
            location = {"kind": "legacy_layout_addition",
                        "legacyLayoutAdditionId": addition["legacyLayoutAdditionId"],
                        "position": position, "preserved": True}
        else:
            location = {"kind": loc, "position": position, "preserved": True}
        object_mappings.append({
            "objectId": obj["objectId"], "name": obj.get("name"),
            "legacyKind": obj.get("kind"), "rootId": obj.get("rootId"),
            "relativePath": rel, "legacyItemId": item["legacyItemId"] if item else None,
            "assetKey": item["assetKey"] if item else None,
            "category": item["category"] if item else "unmapped",
            "reason": item["reason"] if item else "object_target_not_found",
            "targetLocation": location,
            "layoutAdditionId": addition["legacyLayoutAdditionId"] if addition else None,
        })

    # Drafts mapping
    drafts = []
    for key in sorted(drafts_raw):
        draft = drafts_raw[key]
        if isinstance(key, str) and "|" in key:
            rel, page_text = key.rsplit("|", 1)
            try:
                page = int(page_text)
            except ValueError:
                page = 0
        else:
            rel, page = str(key), 0
        item = by_rel.get(rel)
        changes = copy.deepcopy(draft.get("changes")) if isinstance(draft, dict) else {}
        drafts.append({
            "legacyDraftId": "legacy-draft-%04d" % (len(drafts) + 1),
            "legacyKey": key, "relativePath": rel, "page": page,
            "revision": draft.get("revision") if isinstance(draft, dict) else None,
            "changes": changes,
            "legacyItemId": item["legacyItemId"] if item else None,
            "assetKey": item["assetKey"] if item else None,
            "mapped": item is not None,
            "status": "mapped_requires_review" if item is not None else "offline_draft",
            "requiresReview": True,
        })

    # Same-name groups (distinct identity by full relative path / deterministic asset key)
    groups = {}
    for item in file_items:
        groups.setdefault(item["name"], []).append(item)
    same_name_groups = []
    for name in sorted(groups):
        if len(groups[name]) > 1:
            same_name_groups.append({
                "name": name, "count": len(groups[name]),
                "distinctIdentities": len({i["relativePath"] for i in groups[name]}),
                "relativePaths": [i["relativePath"] for i in groups[name]],
                "legacyItemIds": [i["legacyItemId"] for i in groups[name]],
                "assetKeys": [i["assetKey"] for i in groups[name]],
                "categories": [i["category"] for i in groups[name]],
            })

    migratable = [i for i in file_items if i["category"] == "migratable"]
    needs_confirmation = [i for i in file_items if i["category"] == "needs_confirmation"]
    unsupported = [i for i in file_items if i["category"] == "unsupported"]
    payload_file_counts = {
        "migratable": len(migratable),
        "needs_confirmation": len(needs_confirmation),
        "unsupported": len(unsupported),
        "offline": sum(1 for i in file_items if i["category"] == "offline"),
    }
    classification = {
        "migratable": len(migratable),
        "needs_confirmation": len(needs_confirmation),
        "offline": len(offline_items),
        "unsupported": len(unsupported),
    }
    diff = []
    action_for = {"migratable": "register-reference",
                  "needs_confirmation": "hold-for-confirmation",
                  "unsupported": "record-unsupported",
                  "offline": "record-offline"}
    for item in file_items + offline_items:
        diff.append({
            "legacyItemId": item["legacyItemId"],
            "legacyRelativePath": item["relativePath"],
            "category": item["category"],
            "reason": item["reason"],
            "action": action_for[item["category"]],
            "assetKey": item["assetKey"],
            "targetLocator": item["targetLocator"],
            "preserveRelativePath": item["relativePath"],
            "workspaceCopyPath": item["workspaceCopyPath"],
            "sha256": item["sha256"], "size": item["size"],
        })
    for addition in layout_additions:
        diff.append({
            "legacyItemId": addition["legacyLayoutAdditionId"],
            "legacyRelativePath": None,
            "category": "layout_addition",
            "reason": "unmapped_legacy_location",
            "action": "append-legacy-layout-addition",
            "legacyObjectId": addition["objectId"],
            "originalLoc": addition["originalLoc"],
            "position": addition["position"],
        })
    root_structure = sorted({item["relativePath"].split("/", 1)[0]
                             for item in file_items + offline_items
                             if "/" in item["relativePath"]})
    return ok(
        profileId=PROFILE_ID, legacySchema=LEGACY_SCHEMA,
        sourceVersion=source_version,
        sourceDigest=source_digest,
        sourceFileCount=len(manifest_entries),
        payloadFileCount=len(file_items),
        itemCount=len(file_items) + len(offline_items),
        classification=classification,
        payloadFileCategoryCounts=payload_file_counts,
        migratable=migratable,
        needsConfirmation=needs_confirmation,
        offline=offline_items,
        unsupported=unsupported,
        files=file_items,
        notebooks=notebooks,
        drafts=drafts,
        objects=object_mappings,
        layoutInfoAdditions=layout_additions,
        sameNameGroups=same_name_groups,
        sourceFiles=manifest_entries,
        sourceRootStructure=root_structure,
        folders=copy.deepcopy(folders),
        diff=diff,
        readOnly=True,
        notes=("Internal synthetic legacy schema subset inspired by mac/DeskPrototype "
               "room.json and 记录本.json; not a real legacy app database."),
    )


def preview_migration(source_root):
    return inspect_source(source_root)
