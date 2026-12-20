"""MIG-01 five-step legacy migration engine (stdlib + existing STORE sandbox).

Uses core.project.ProjectStore for the new project's migrated asset references,
never modifies the caller's legacy source copy, and copies payload bytes only
when an explicit package/export selection requests them.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from core.project import ProjectStore
from hosts.fileio import GLOBAL_ORIGINAL_WRITE_ENABLED

from .capabilities import LEGACY_SCHEMA, PROFILE_ID
from .envelope import canonical_json, error_response, ok, sha256_hex
from .inspector import inspect_source, preview_migration

MIGRATION_PROFILE = PROFILE_ID
REPORT_SCHEMA = "migration.report.v1"
EXPORT_SCHEMA = "migration.export.v1"
RESTORE_SCHEMA = "migration.restore.v1"
PACKAGE_SCHEMA = "migration.package.v1"
REFERENCE_SCHEMA = "migration.reference.v1"
PROJECT_ID = "proj:mig:001"
FIXED_CLOCK = lambda: "2026-12-17T00:00:00Z"  # noqa: E731


def _sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def _err(code, message, reason, details=None, recoverable=False,
         actions=("none",)):
    return error_response(code, message, reason=reason, details=details,
                          recoverable=recoverable, actions=actions,
                          trace_id="migration")


def _write_bytes_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-mig-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _write_json_atomic(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    data = raw.encode("utf-8")
    _write_bytes_atomic(path, data)
    return data


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _path_inside(child, parent):
    child = Path(child).resolve()
    parent = Path(parent).resolve()
    return child == parent or parent in child.parents


def preview_digest(preview):
    keys = ("sourceVersion", "sourceDigest", "classification",
            "payloadFileCategoryCounts", "sourceFileCount", "payloadFileCount",
            "files", "offline", "unsupported", "needsConfirmation",
            "notebooks", "drafts", "objects", "layoutInfoAdditions",
            "sameNameGroups", "diff", "sourceFiles")
    core = {k: preview.get(k) for k in keys}
    return "sha256:" + sha256_hex(canonical_json(core))


def _asset_metadata(item, preview):
    meta = {
        "schema": REFERENCE_SCHEMA,
        "legacyItemId": item["legacyItemId"],
        "relativePath": item["relativePath"],
        "name": item["name"],
        "kind": item["kind"],
        "size": item["size"],
        "sha256": item["sha256"],
        "sourceVersion": preview["sourceVersion"],
        "sourceDigest": preview["sourceDigest"],
        "storageMode": "reference",
        "legacyLocator": "legacy/" + item["relativePath"],
        "preserveRelativePath": True,
    }
    if item.get("notebook") is not None:
        meta["notebook"] = copy.deepcopy(item["notebook"])
    if item.get("notebookPhotoFor") is not None:
        meta["notebookPhotoFor"] = copy.deepcopy(item["notebookPhotoFor"])
    return canonical_json(meta)


def _target_check(source_root, target_root, allow_existing=False):
    src = Path(source_root).resolve()
    tgt = Path(target_root).resolve()
    if tgt == src or _path_inside(tgt, src) or _path_inside(src, tgt):
        return _err("invalid_request", "target root must not overlap source root",
                    "overlapping_roots", {"sourceRoot": str(src), "targetRoot": str(tgt)})
    if tgt.exists() and not tgt.is_dir():
        return _err("invalid_request", "target root exists and is not a directory",
                    "invalid_target_root")
    if tgt.exists() and any(tgt.iterdir()):
        has_project = (tgt / "project").is_dir()
        has_report = (tgt / "migration-report.json").is_file()
        if not (allow_existing and (has_project or has_report)):
            return _err("version_conflict", "target directory is not empty",
                        "target_not_empty",
                        {"targetContains": sorted(p.name for p in tgt.iterdir())[:10]},
                        recoverable=True, actions=("compare", "reload", "saveAs"))
    return None


def _open_store(target_root, clock=None, project_id=PROJECT_ID):
    return ProjectStore(Path(target_root) / "project", project_id=project_id,
                        clock=clock or FIXED_CLOCK)


def _planned_assets(preview):
    planned = []
    for item in sorted(preview["migratable"], key=lambda x: x["relativePath"]):
        meta = _asset_metadata(item, preview)
        planned.append({
            "item": item,
            "assetId": item["assetKey"],
            "locator": item["targetLocator"],
            "format": REFERENCE_SCHEMA,
            "title": item["name"],
            "fingerprint": item["sha256"],
            "content": meta,
            "contentHash": _sha_bytes(meta.encode("utf-8")),
        })
    return planned


class MigrationEngine:
    def __init__(self, source_root, target_root, clock=None):
        self.source_root = Path(source_root)
        self.target_root = Path(target_root)
        self.clock = clock or FIXED_CLOCK

    def preview(self):
        return preview_migration(self.source_root)

    def inspect(self):
        return inspect_source(self.source_root)

    def execute(self, fail_at=None):
        preview = preview_migration(self.source_root)
        if not preview.get("ok"):
            return preview
        check = _target_check(self.source_root, self.target_root, allow_existing=True)
        if check is not None:
            return check
        try:
            self.target_root.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            return _err("invalid_request", "cannot create target root: %s" % exc,
                        "invalid_target_root")
        try:
            store = _open_store(self.target_root, self.clock)
        except Exception as exc:
            return _err("internal_error", "cannot open project store: %s" % exc,
                        "store_open_failed", recoverable=True, actions=("retry",))
        planned = _planned_assets(preview)
        assets_report = []
        newly_registered = 0
        skipped_existing = 0
        for entry in planned:
            aid = entry["assetId"]
            got = store.get_asset(aid)
            if got.get("ok"):
                asset = got["asset"]
                rev = store.get_revision(aid)
                if (not rev.get("ok")
                        or asset.get("locator") != entry["locator"]
                        or asset.get("fingerprint") != entry["fingerprint"]
                        or asset.get("format") != entry["format"]
                        or rev.get("content") != entry["content"]):
                    return _err("validation_failed",
                                "existing target asset conflicts with migration mapping",
                                "migration_asset_conflict",
                                {"assetId": aid, "locator": entry["locator"]})
                skipped_existing += 1
                assets_report.append({
                    "assetId": aid, "locator": asset["locator"],
                    "title": asset.get("title"), "format": asset.get("format"),
                    "fingerprint": asset.get("fingerprint"),
                    "currentRevision": got.get("currentRevision"),
                    "contentHash": rev["contentHash"],
                    "revisionId": rev["revisionId"],
                    "relativePath": entry["item"]["relativePath"],
                })
                continue
            if got.get("error", {}).get("code") != "not_found":
                return got
            res = store.register_asset(
                entry["locator"], entry["content"], format=entry["format"],
                title=entry["title"], fingerprint=entry["fingerprint"],
                asset_id=aid)
            if not res.get("ok"):
                return res
            newly_registered += 1
            assets_report.append({
                "assetId": aid, "locator": entry["locator"],
                "title": entry["title"], "format": entry["format"],
                "fingerprint": entry["fingerprint"],
                "currentRevision": res.get("revisionId"),
                "contentHash": res.get("contentHash"),
                "revisionId": res.get("revisionId"),
                "relativePath": entry["item"]["relativePath"],
            })
            if fail_at == "after_asset_partial" and newly_registered >= 3:
                return _err(
                    "internal_error",
                    "injected failure after partial asset registration",
                    "injected_failure",
                    {"stage": "asset_registration",
                     "newlyRegistered": newly_registered,
                     "skippedExisting": skipped_existing,
                     "totalExpected": len(planned),
                     "reportWritten": False, "workspaceCreated": False},
                    recoverable=True, actions=("retry",))
        if fail_at == "before_report":
            return _err("internal_error", "injected failure before report finalize",
                        "injected_failure",
                        {"stage": "before_report",
                         "newlyRegistered": newly_registered,
                         "skippedExisting": skipped_existing,
                         "totalExpected": len(planned),
                         "reportWritten": False, "workspaceCreated": False},
                        recoverable=True, actions=("retry",))

        assets_report.sort(key=lambda x: x["assetId"])
        preview_after = preview_migration(self.source_root)
        source_unchanged = (preview_after.get("ok") is True
                            and preview_after.get("sourceDigest") == preview["sourceDigest"])
        if not source_unchanged:
            return _err("fingerprint_mismatch", "source copy changed during migration",
                        "source_changed", {"expectedSourceDigest": preview["sourceDigest"]},
                        recoverable=True, actions=("compare", "reload"))
        notebooks = preview["notebooks"]
        photos_ref = sum(len(nb["photoRefs"]) for nb in notebooks)
        photos_present = sum(1 for nb in notebooks for ref in nb["photoRefs"]
                             if ref["present"])
        photos_missing = photos_ref - photos_present
        drafts_mapped = sum(1 for d in preview["drafts"] if d["mapped"])
        mapping = {
            "migratable": [
                dict(item, assetId=item["assetKey"], storageMode="reference",
                     revisionId="r1")
                for item in preview["migratable"]
            ],
            "needsConfirmation": copy.deepcopy(preview["needsConfirmation"]),
            "offline": copy.deepcopy(preview["offline"]),
            "unsupported": copy.deepcopy(preview["unsupported"]),
            "files": copy.deepcopy(preview["files"]),
            "objects": copy.deepcopy(preview["objects"]),
            "notebooks": copy.deepcopy(notebooks),
            "drafts": copy.deepcopy(preview["drafts"]),
            "layoutInfoAdditions": copy.deepcopy(preview["layoutInfoAdditions"]),
            "sameNameGroups": copy.deepcopy(preview["sameNameGroups"]),
            "sourceFiles": copy.deepcopy(preview["sourceFiles"]),
            "sourceRootStructure": list(preview["sourceRootStructure"]),
            "diff": copy.deepcopy(preview["diff"]),
        }
        report = {
            "schema": REPORT_SCHEMA,
            "contractVersion": "1.0.0",
            "profileId": MIGRATION_PROFILE,
            "legacySchema": LEGACY_SCHEMA,
            "sourceVersion": preview["sourceVersion"],
            "sourceDigest": preview["sourceDigest"],
            "defaultCopyMode": "reference",
            "originalWriteEnabled": bool(GLOBAL_ORIGINAL_WRITE_ENABLED),
            "project": {
                "projectId": PROJECT_ID,
                "sandboxRelPath": "project",
                "assetCount": len(assets_report),
                "expectedAssetCount": len(planned),
                "assets": copy.deepcopy(assets_report),
                "logEntryCount": len(store.log.entries),
            },
            "mapping": mapping,
            "verification": {
                "sourceFiles": preview["sourceFileCount"],
                "payloadFiles": preview["payloadFileCount"],
                "itemCount": preview["itemCount"],
                "classification": copy.deepcopy(preview["classification"]),
                "payloadFileCategoryCounts": copy.deepcopy(preview["payloadFileCategoryCounts"]),
                "registeredAssetCount": len(assets_report),
                "expectedRegisteredAssetCount": len(planned),
                "sourceBytesTotal": sum(x["size"] for x in preview["sourceFiles"]),
                "payloadBytesTotal": sum(item["size"] for item in preview["files"]),
                "registeredPayloadBytes": sum(item["size"] for item in preview["migratable"]),
                "sourceDigestAfter": preview_after["sourceDigest"],
                "sourceHashVerified": source_unchanged,
                "notebookCount": len(notebooks),
                "notebookPages": [nb["pages"] for nb in notebooks],
                "notebookPageEntryCounts": [nb["pageEntryCounts"] for nb in notebooks],
                "photosReferenced": photos_ref,
                "photosPresent": photos_present,
                "photosMissing": photos_missing,
                "draftsTotal": len(preview["drafts"]),
                "draftsMapped": drafts_mapped,
                "layoutAdditions": len(preview["layoutInfoAdditions"]),
                "sameNameGroupCount": len(preview["sameNameGroups"]),
                "sameNameFilesDistinct": all(
                    g["distinctIdentities"] == g["count"] for g in preview["sameNameGroups"]),
                "defaultCopyMode": "reference",
                "copiedPayloadCount": 0,
            },
            "idempotency": {
                "sourceDigest": preview["sourceDigest"],
                "newlyRegistered": newly_registered,
                "skippedExisting": skipped_existing,
                "assetCount": len(assets_report),
                "repeatSafe": True,
            },
            "rollback": {
                "mode": "reselect_original_workspace",
                "sourcePreserved": True,
                "requiresNewToolState": False,
                "sourceVersion": preview["sourceVersion"],
                "sourceDigest": preview["sourceDigest"],
            },
            "workspace": {
                "created": False,
                "defaultCopyMode": "reference",
                "explicitCopyManifest": "package-manifest.json",
            },
        }
        _write_json_atomic(self.target_root / "migration-report.json", report)
        return ok(
            operation="migrate",
            report=copy.deepcopy(report), newlyRegistered=newly_registered,
            skippedExisting=skipped_existing, assetCount=len(assets_report),
            sourceVersion=preview["sourceVersion"], sourceDigest=preview["sourceDigest"],
            sourceUnchanged=source_unchanged, defaultCopyMode="reference",
            workspaceCreated=False)

    def verify(self):
        return verify_target(self.source_root, self.target_root)


def verify_target(source_root, target_root):
    target = Path(target_root)
    report_path = target / "migration-report.json"
    if not report_path.is_file():
        return _err("not_found", "migration report is missing", "migration_report_missing",
                    {"targetRoot": str(target)})
    try:
        report_bytes = report_path.read_bytes()
        report = json.loads(report_bytes.decode("utf-8"))
    except Exception as exc:
        return _err("validation_failed", "migration report unreadable: %s" % exc,
                    "invalid_migration_report")
    if report.get("schema") != REPORT_SCHEMA:
        return _err("validation_failed", "unsupported migration report schema",
                    "invalid_migration_report")
    preview = preview_migration(source_root)
    if not preview.get("ok"):
        return preview
    if preview["sourceDigest"] != report.get("sourceDigest"):
        return _err("fingerprint_mismatch", "source digest does not match migration report",
                    "source_digest_mismatch",
                    {"expected": report.get("sourceDigest"), "actual": preview["sourceDigest"]},
                    recoverable=True, actions=("compare", "reload"))
    try:
        store = _open_store(target, FIXED_CLOCK, report["project"]["projectId"])
    except Exception as exc:
        return _err("internal_error", "cannot reopen project store: %s" % exc,
                    "store_open_failed", recoverable=True, actions=("retry",))
    expected_assets = report.get("project", {}).get("assets", [])
    if len(store.assets) != len(expected_assets):
        return _err("validation_failed", "project asset count does not match report",
                    "target_verification_failed",
                    {"expected": len(expected_assets), "actual": len(store.assets)})
    asset_ids = []
    for entry in sorted(expected_assets, key=lambda x: x["assetId"]):
        aid = entry["assetId"]
        got = store.get_asset(aid)
        if not got.get("ok"):
            return _err("validation_failed", "target asset missing", "target_verification_failed",
                        {"assetId": aid})
        rev = store.get_revision(aid)
        if (not rev.get("ok")
                or rev["contentHash"] != entry["contentHash"]
                or got["asset"]["locator"] != entry["locator"]
                or got["asset"]["fingerprint"] != entry["fingerprint"]):
            return _err("validation_failed", "target asset verification failed",
                        "target_verification_failed", {"assetId": aid})
        asset_ids.append(aid)
    mapping = report.get("mapping", {})
    for key in ("migratable", "needsConfirmation", "offline", "unsupported",
                "files", "objects", "notebooks", "drafts", "layoutInfoAdditions",
                "sameNameGroups", "sourceFiles", "sourceRootStructure", "diff"):
        if mapping.get(key) != (preview[key] if key in preview else None):
            # migratable entries contain extra assetId/storageMode/revisionId fields
            if key == "migratable":
                stripped = [{k: v for k, v in item.items()
                             if k not in ("assetId", "storageMode", "revisionId")}
                            for item in mapping.get(key, [])]
                if stripped == preview["migratable"]:
                    continue
            return _err("validation_failed", "report mapping differs from fresh source preview",
                        "target_verification_failed", {"section": key})
    copied = []
    package_manifest = target / "package-manifest.json"
    workspace = target / "workspace"
    if package_manifest.is_file():
        try:
            pm = _read_json(package_manifest)
        except Exception as exc:
            return _err("validation_failed", "package manifest unreadable: %s" % exc,
                        "invalid_package_manifest")
        if pm.get("schema") != PACKAGE_SCHEMA or pm.get("sourceDigest") != report["sourceDigest"]:
            return _err("validation_failed", "package manifest schema/digest invalid",
                        "invalid_package_manifest")
        for entry in pm.get("selected", []):
            rel = entry.get("relativePath")
            path = workspace / rel
            if not path.is_file():
                return _err("not_found", "packaged payload missing",
                            "package_payload_missing", {"relativePath": rel})
            if _sha_bytes(path.read_bytes()) != entry.get("sha256"):
                return _err("fingerprint_mismatch", "packaged payload hash mismatch",
                            "package_payload_mismatch", {"relativePath": rel})
            copied.append({"relativePath": rel, "assetId": entry.get("assetId"),
                           "sha256": entry.get("sha256"), "size": entry.get("size"),
                           "workspacePath": entry.get("workspacePath")})
    elif workspace.exists():
        return _err("validation_failed", "workspace exists without package manifest",
                    "unexpected_workspace")
    try:
        recovery = store.recovery_report()
        if isinstance(recovery, dict):
            recovery = dict(recovery)
            recovery.pop("sandbox", None)
    except Exception:
        recovery = None
    return ok(
        operation="verify_target", verified=True, restartVerified=True,
        sourceVersion=preview["sourceVersion"], sourceDigest=preview["sourceDigest"],
        reportDigest="sha256:" + _sha_bytes(report_bytes),
        assetCount=len(asset_ids), assetIds=asset_ids,
        logEntryCount=len(store.log.entries),
        sourceUnchanged=True, defaultCopyMode="reference",
        copiedPayloads=copied, copiedPayloadCount=len(copied),
        notebooksPages=[nb["pages"] for nb in preview["notebooks"]],
        draftsMapped=sum(1 for d in preview["drafts"] if d["mapped"]),
        layoutAdditions=len(preview["layoutInfoAdditions"]),
        originalWriteEnabled=bool(GLOBAL_ORIGINAL_WRITE_ENABLED),
        recovery=recovery)


def package_copy(source_root, target_root, relative_paths, fail_at=None):
    target = Path(target_root)
    if not (target / "migration-report.json").is_file():
        return _err("not_found", "migration report is missing", "migration_report_missing")
    report = _read_json(target / "migration-report.json")
    preview = preview_migration(source_root)
    if not preview.get("ok"):
        return preview
    if preview["sourceDigest"] != report.get("sourceDigest"):
        return _err("fingerprint_mismatch", "source digest changed since migration",
                    "source_digest_mismatch", recoverable=True,
                    actions=("compare", "reload"))
    if not isinstance(relative_paths, list) or not relative_paths:
        return _err("invalid_request", "relative_paths must be a non-empty list",
                    "invalid_package_selection")
    if any(not isinstance(p, str) or not p for p in relative_paths):
        return _err("invalid_request", "relative_paths entries must be non-empty strings",
                    "invalid_package_selection")
    if len(set(relative_paths)) != len(relative_paths):
        return _err("invalid_request", "relative_paths must be unique",
                    "invalid_package_selection")
    migratable_by_rel = {item["relativePath"]: item
                         for item in preview["migratable"]}
    offline_by_rel = {item["relativePath"]: item for item in preview["offline"]}
    needs_by_rel = {item["relativePath"]: item for item in preview["needsConfirmation"]}
    unsupported_by_rel = {item["relativePath"]: item for item in preview["unsupported"]}
    selected = []
    for rel in sorted(relative_paths):
        if rel in migratable_by_rel:
            selected.append(migratable_by_rel[rel])
        elif rel in offline_by_rel:
            return _err("not_found", "cannot copy offline legacy reference",
                        "source_offline_unavailable", {"relativePath": rel})
        elif rel in needs_by_rel:
            return _err("validation_failed",
                        "legacy item requires explicit confirmation before copying",
                        "needs_confirmation_required", {"relativePath": rel})
        elif rel in unsupported_by_rel:
            return _err("unsupported_capability",
                        "unsupported legacy file type cannot be copied",
                        "unsupported_file_kind", {"relativePath": rel})
        else:
            return _err("not_found", "legacy path not found in preview",
                        "legacy_path_not_found", {"relativePath": rel})
    source = Path(source_root)
    workspace = target / "workspace"
    manifest_path = target / "package-manifest.json"
    if manifest_path.is_file():
        try:
            manifest = _read_json(manifest_path)
        except Exception as exc:
            return _err("validation_failed", "package manifest unreadable: %s" % exc,
                        "invalid_package_manifest")
        if manifest.get("schema") != PACKAGE_SCHEMA or manifest.get("sourceDigest") != report["sourceDigest"]:
            return _err("validation_failed", "package manifest schema/digest invalid",
                        "invalid_package_manifest")
    else:
        manifest = {"schema": PACKAGE_SCHEMA, "contractVersion": "1.0.0",
                    "profileId": MIGRATION_PROFILE,
                    "sourceVersion": preview["sourceVersion"],
                    "sourceDigest": preview["sourceDigest"],
                    "defaultCopyMode": "reference", "explicitCopy": True,
                    "selected": []}
    selected_by_rel = {e["relativePath"]: e for e in manifest.get("selected", [])}
    for entry in manifest.get("selected", []):
        rel = entry.get("relativePath")
        path = workspace / rel
        if not path.is_file() or _sha_bytes(path.read_bytes()) != entry.get("sha256"):
            return _err("fingerprint_mismatch", "existing packaged payload mismatch",
                        "package_file_conflict", {"relativePath": rel})
    needed = []
    skipped = []
    for item in selected:
        rel = item["relativePath"]
        if rel in selected_by_rel:
            skipped.append(rel)
        else:
            needed.append(item)
    if needed:
        staging_parent = target
        staging = Path(tempfile.mkdtemp(prefix=".mig-stage-", dir=str(staging_parent)))
        try:
            staged = []
            for idx, item in enumerate(needed):
                rel = item["relativePath"]
                raw = (source / rel).read_bytes()
                if _sha_bytes(raw) != item["sha256"]:
                    return _err("fingerprint_mismatch", "source payload changed during packaging",
                                "source_changed", {"relativePath": rel},
                                recoverable=True, actions=("compare", "reload"))
                dest = staging / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                staged.append((rel, dest, raw))
                if fail_at == "mid_copy" and len(staged) >= 1:
                    return _err("internal_error", "injected failure during package staging",
                                "injected_failure",
                                {"stage": "package_copy", "stagedCount": len(staged),
                                 "totalSelected": len(needed),
                                 "workspaceCreated": False},
                                recoverable=True, actions=("retry",))
            if not workspace.exists():
                os.replace(str(staging), str(workspace))
                staging = None
            else:
                for rel, dest, raw in staged:
                    final = workspace / rel
                    final.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(str(dest), str(final))
        finally:
            if staging is not None and Path(staging).exists():
                shutil.rmtree(str(staging), ignore_errors=True)
        for item in needed:
            rel = item["relativePath"]
            final = workspace / rel
            if not final.is_file() or _sha_bytes(final.read_bytes()) != item["sha256"]:
                return _err("validation_failed", "packaged payload verification failed",
                            "package_verification_failed", {"relativePath": rel})
            selected_by_rel[rel] = {
                "relativePath": rel, "assetId": item["assetKey"],
                "legacyItemId": item["legacyItemId"], "sha256": item["sha256"],
                "size": item["size"], "workspacePath": "workspace/" + rel,
                "copied": True, "storageMode": "explicit_copy",
            }
    manifest["selected"] = [selected_by_rel[k] for k in sorted(selected_by_rel)]
    manifest["counts"] = {"selected": len(manifest["selected"]),
                          "copiedThisRun": len(needed),
                          "skippedExisting": len(skipped),
                          "workspaceFiles": len(manifest["selected"])}
    manifest_bytes = _write_json_atomic(manifest_path, manifest)
    preview_after = preview_migration(source_root)
    source_ok = (preview_after.get("ok") is True
                 and preview_after.get("sourceDigest") == preview["sourceDigest"])
    return ok(
        operation="package_copy", copiedPaths=[i["relativePath"] for i in needed],
        skippedExistingPaths=skipped, copiedCount=len(needed),
        selectedCount=len(manifest["selected"]), manifest=copy.deepcopy(manifest),
        manifestDigest="sha256:" + _sha_bytes(manifest_bytes),
        workspaceDir="workspace", defaultCopyMode="reference",
        explicitCopy=True, sourceUnchanged=source_ok, sourceDigest=preview["sourceDigest"])


def export_snapshot(source_root, target_root, export_root, copy_paths=None,
                    fail_at=None):
    verify = verify_target(source_root, target_root)
    if not verify.get("ok"):
        return verify
    target = Path(target_root)
    export = Path(export_root).resolve()
    check = _target_check(source_root, export, allow_existing=False)
    if check is not None:
        return check
    report_path = target / "migration-report.json"
    report_bytes = report_path.read_bytes()
    report = json.loads(report_bytes.decode("utf-8"))
    preview = preview_migration(source_root)
    if not preview.get("ok"):
        return preview
    copied_entries = []
    selected_items = []
    if copy_paths is not None:
        if not isinstance(copy_paths, list) or not copy_paths:
            return _err("invalid_request", "copy_paths must be a non-empty list when provided",
                        "invalid_export_selection")
        by_rel = {item["relativePath"]: item for item in preview["migratable"]}
        offline_rel = {item["relativePath"] for item in preview["offline"]}
        needs_rel = {item["relativePath"] for item in preview["needsConfirmation"]}
        unsupported_rel = {item["relativePath"] for item in preview["unsupported"]}
        for rel in sorted(copy_paths):
            if rel in by_rel:
                selected_items.append(by_rel[rel])
            elif rel in offline_rel:
                return _err("not_found", "cannot export offline legacy reference",
                            "source_offline_unavailable", {"relativePath": rel})
            elif rel in needs_rel:
                return _err("validation_failed", "legacy item needs confirmation before export copy",
                            "needs_confirmation_required", {"relativePath": rel})
            elif rel in unsupported_rel:
                return _err("unsupported_capability", "unsupported legacy file type cannot be exported",
                            "unsupported_file_kind", {"relativePath": rel})
            else:
                return _err("not_found", "legacy path not found in preview",
                            "legacy_path_not_found", {"relativePath": rel})
    try:
        store = _open_store(target, FIXED_CLOCK, report["project"]["projectId"])
    except Exception as exc:
        return _err("internal_error", "cannot reopen project store: %s" % exc,
                    "store_open_failed", recoverable=True, actions=("retry",))
    export_assets = []
    for entry in sorted(report["project"]["assets"], key=lambda x: x["assetId"]):
        aid = entry["assetId"]
        rev = store.get_revision(aid)
        got = store.get_asset(aid)
        if not rev.get("ok") or not got.get("ok"):
            return _err("validation_failed", "asset missing during export",
                        "export_failed", {"assetId": aid})
        export_assets.append({
            "assetId": aid, "locator": got["asset"]["locator"],
            "title": got["asset"].get("title"), "format": got["asset"].get("format"),
            "fingerprint": got["asset"].get("fingerprint"),
            "revisionId": rev["revisionId"], "contentHash": rev["contentHash"],
            "content": rev["content"],
        })
    try:
        export.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        if export.exists() and any(export.iterdir()):
            return _err("version_conflict", "export directory is not empty",
                        "target_not_empty", recoverable=True,
                        actions=("compare", "reload", "saveAs"))
    source = Path(source_root)
    try:
        if selected_items:
            payload_dir = export / "payloads"
            copied = []
            for idx, item in enumerate(selected_items):
                rel = item["relativePath"]
                raw = (source / rel).read_bytes()
                if _sha_bytes(raw) != item["sha256"]:
                    shutil.rmtree(str(export), ignore_errors=True)
                    return _err("fingerprint_mismatch", "source changed during export",
                                "source_changed", {"relativePath": rel},
                                recoverable=True, actions=("compare", "reload"))
                dest = payload_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                copied.append(item)
                if fail_at == "mid_copy" and len(copied) >= 1:
                    shutil.rmtree(str(export), ignore_errors=True)
                    return _err("internal_error", "injected failure during export payload copy",
                                "injected_failure",
                                {"stage": "export_copy", "copiedCount": len(copied),
                                 "totalSelected": len(selected_items)},
                                recoverable=True, actions=("retry",))
            for item in copied:
                rel = item["relativePath"]
                dest = payload_dir / rel
                if _sha_bytes(dest.read_bytes()) != item["sha256"]:
                    shutil.rmtree(str(export), ignore_errors=True)
                    return _err("validation_failed", "export payload verification failed",
                                "export_verification_failed", {"relativePath": rel})
                copied_entries.append({
                    "relativePath": rel, "assetId": item["assetKey"],
                    "sha256": item["sha256"], "size": item["size"],
                    "payloadPath": "payloads/" + rel,
                })
        export_obj = {
            "schema": EXPORT_SCHEMA,
            "contractVersion": "1.0.0",
            "profileId": MIGRATION_PROFILE,
            "sourceVersion": report["sourceVersion"],
            "sourceDigest": report["sourceDigest"],
            "reportDigest": "sha256:" + _sha_bytes(report_bytes),
            "projectId": report["project"]["projectId"],
            "assets": export_assets,
            "copiedPayloads": copied_entries,
            "explicitCopySelection": bool(selected_items),
            "defaultCopyMode": "reference",
            "report": report,
        }
        export_bytes = _write_json_atomic(export / "export.json", export_obj)
        return ok(
            operation="export", exportDigest="sha256:" + _sha_bytes(export_bytes),
            exportName=export.name, sourceVersion=report["sourceVersion"],
            sourceDigest=report["sourceDigest"], assetCount=len(export_assets),
            assetIds=[a["assetId"] for a in export_assets],
            copiedPayloadCount=len(copied_entries),
            copiedPayloadPaths=[c["relativePath"] for c in copied_entries],
            explicitCopySelection=bool(selected_items),
            sourceUnchanged=True)
    except Exception as exc:
        shutil.rmtree(str(export), ignore_errors=True)
        if isinstance(exc, (RuntimeError,)):
            raise
        return _err("internal_error", "export failed: %s" % exc, "export_failed",
                    recoverable=True, actions=("retry",))


def restore_from_export(export_root, restore_root):
    export = Path(export_root)
    restore = Path(restore_root).resolve()
    export_file = export / "export.json"
    if not export_file.is_file():
        return _err("not_found", "export.json is missing", "export_missing",
                    {"exportRoot": str(export)})
    try:
        export_bytes = export_file.read_bytes()
        export_obj = json.loads(export_bytes.decode("utf-8"))
    except Exception as exc:
        return _err("validation_failed", "export.json unreadable: %s" % exc,
                    "invalid_export")
    if (export_obj.get("schema") != EXPORT_SCHEMA
            or not isinstance(export_obj.get("assets"), list)):
        return _err("validation_failed", "unsupported export schema", "invalid_export")
    check = _target_check(export, restore, allow_existing=False)
    if check is not None:
        return check
    try:
        restore.mkdir(parents=True, exist_ok=True)
        store = _open_store(restore, FIXED_CLOCK, export_obj["projectId"])
    except Exception as exc:
        return _err("internal_error", "cannot create restore project store: %s" % exc,
                    "restore_failed", recoverable=True, actions=("retry",))
    restored_assets = []
    for entry in sorted(export_obj["assets"], key=lambda x: x["assetId"]):
        aid = entry["assetId"]
        got = store.get_asset(aid)
        if got.get("ok"):
            rev = store.get_revision(aid)
            if (not rev.get("ok") or rev["contentHash"] != entry["contentHash"]
                    or rev.get("content") != entry["content"]):
                return _err("validation_failed", "restore asset conflict",
                            "restore_failed", {"assetId": aid})
        else:
            res = store.register_asset(
                entry["locator"], entry["content"], format=entry["format"],
                title=entry.get("title"), fingerprint=entry["fingerprint"],
                asset_id=aid)
            if not res.get("ok"):
                return res
            rev = store.get_revision(aid)
        restored_assets.append({
            "assetId": aid, "locator": entry["locator"],
            "contentHash": rev["contentHash"], "revisionId": rev["revisionId"],
            "fingerprint": entry.get("fingerprint"),
        })
    restored_payloads = []
    for entry in export_obj.get("copiedPayloads", []):
        rel = entry["relativePath"]
        src = export / entry["payloadPath"]
        if not src.is_file():
            return _err("not_found", "exported payload missing",
                        "export_payload_missing", {"relativePath": rel})
        raw = src.read_bytes()
        if _sha_bytes(raw) != entry["sha256"]:
            return _err("fingerprint_mismatch", "exported payload hash mismatch",
                        "export_payload_mismatch", {"relativePath": rel})
        dest = restore / "workspace" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        if _sha_bytes(dest.read_bytes()) != entry["sha256"]:
            return _err("validation_failed", "restored payload hash mismatch",
                        "restore_failed", {"relativePath": rel})
        restored_payloads.append(dict(entry, restoredPath="workspace/" + rel))
    restored_report = {
        "schema": RESTORE_SCHEMA, "contractVersion": "1.0.0",
        "profileId": MIGRATION_PROFILE,
        "sourceVersion": export_obj.get("sourceVersion"),
        "sourceDigest": export_obj.get("sourceDigest"),
        "exportDigest": "sha256:" + _sha_bytes(export_bytes),
        "projectId": export_obj.get("projectId"),
        "assetCount": len(restored_assets), "assets": restored_assets,
        "copiedPayloads": restored_payloads,
        "defaultCopyMode": "reference",
    }
    restored_bytes = _write_json_atomic(restore / "restored-report.json", restored_report)
    return ok(
        operation="restore", sourceVersion=export_obj.get("sourceVersion"),
        sourceDigest=export_obj.get("sourceDigest"),
        restoredAssetCount=len(restored_assets),
        restoredAssetIds=[a["assetId"] for a in restored_assets],
        restoredPayloadCount=len(restored_payloads),
        restoredPayloadPaths=[p["relativePath"] for p in restored_payloads],
        restoredDigest="sha256:" + _sha_bytes(restored_bytes),
        assetContentHashesEqual=(
            {a["assetId"]: a["contentHash"] for a in restored_assets}
            == {a["assetId"]: a["contentHash"] for a in export_obj["assets"]}),
        exportUnchanged=True, sourceUnchanged=True)


def rollback_drill(source_root, target_root=None):
    # Rollback deliberately re-selects only the preserved legacy source copy;
    # it never reads target_root or any new migration tool state.
    preview = preview_migration(source_root)
    if not preview.get("ok"):
        return preview
    return ok(
        operation="rollback_drill",
        mode="reselect_original_workspace",
        requiresNewToolState=False,
        sourceUnchanged=True,
        sourceVersion=preview["sourceVersion"],
        sourceDigest=preview["sourceDigest"],
        sourceFileCount=preview["sourceFileCount"],
        payloadFileCount=preview["payloadFileCount"],
        classification=copy.deepcopy(preview["classification"]),
        previewDigest=preview_digest(preview),
        selectedWorkspace="legacy-source-root",
        targetRequired=False,
        note="rollback works by re-selecting the preserved original workspace; new tool state is not consulted")
