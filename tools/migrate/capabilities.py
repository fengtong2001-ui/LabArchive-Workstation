"""Capability declarations and external-unverified report for MIG-01."""
from __future__ import annotations

import copy

PROFILE_ID = "legacy-migration-v1"
LEGACY_SCHEMA = "labarchive.legacy.workspace.v1"

CAPABILITIES = [
    {
        "id": "readonly_inventory_and_source_hashes",
        "title": "只读副本清点：根目录登记、room.json、记录本 JSON、照片附件、原始文档、草稿与逐文件 SHA-256",
        "status": "supported",
        "publicApi": "tools.migrate.inspector.inspect_source",
        "note": "Only explicit caller-supplied source copy root with marker schema labarchive.legacy.workspace.v1 is inspected; all files/sizes/SHA-256/sourceVersion recorded; source directory is never written; no user legacy library discovered.",
    },
    {
        "id": "preview_diff_categories_layout_additions",
        "title": "只读预演/差异清单：可迁移、需确认、离线、不支持项、原目录结构、同名独立身份与旧布局附加信息",
        "status": "supported",
        "publicApi": "tools.migrate.inspector.preview_migration",
        "note": "Read-only preview emits explicit category lists/reasons/counts, deterministic asset keys per relative path, same-name groups kept distinct, offline root/missing photo references recorded, and unmappable legacy room positions stored in layoutInfoAdditions; no target directory created.",
    },
    {
        "id": "five_step_migration_reference_default_idempotent_retry",
        "title": "五步迁移执行：新项目/ID 映射、默认引用、显式打包复制、校验、重复导入幂等与失败重试",
        "status": "supported",
        "publicApi": "tools.migrate.engine.MigrationEngine.execute/verify_target/package_copy/export_snapshot/restore_from_export/rollback_drill",
        "note": "Uses existing core.project.ProjectStore sandbox for migrated asset references (no new storage layer); deterministic asset IDs from relative paths preserve same-name files; no payload bytes copied unless package_copy/export explicitly selects paths; repeat import registers 0 new assets; injected asset/report/package failures are retry-safe; restart/export/restore/rollback drills verify source bytes/hashes remain unchanged.",
    },
    {
        "id": "internal_legacy_schema_subset",
        "title": "有限降级：内部合成 legacy 格式子集（受 mac/DeskPrototype 旧结构启发）",
        "status": "limited_degradation",
        "publicApi": "tools.migrate.legacy_fixture.write_legacy_fixture",
        "note": "Synthetic marker labarchive.legacy.workspace.v1 models folders.json/room.json/记录本.json/照片/drafts with a documented subset of old room/notebook structures; binary payloads are synthetic bytes with extension hints; not a full legacy database parser and never points at real user libraries.",
    },
    {
        "id": "real_legacy_app_database_and_all_formats",
        "title": "未实现：真实旧版应用数据库/全部旧格式/资源分支/扩展属性等",
        "status": "unsupported",
        "publicApi": None,
        "note": "No real old macOS/Windows application store, bookmark resolution, resource forks, xattrs, symlinks, iCloud coordination, proprietary notebook/Prism/Office binaries, or complete legacy data migration is parsed or written.",
    },
    {
        "id": "native_app_entry_switch_and_windows_gui",
        "title": "未实现：旧版应用入口切换实机、Windows/旧宿主 GUI 操作",
        "status": "unsupported",
        "publicApi": None,
        "note": "No legacy app entry switch, GUI window, menu, drag/drop, Finder integration or Windows host operation is implemented; rollback is verified as a headless re-selection of the preserved source workspace.",
    },
    {
        "id": "external_legacy_desktop_and_real_user_data_unverified",
        "title": "真实旧版桌面应用、真实用户旧库与 Windows/macOS 实机迁移未验",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No legacy desktop app, real user library, original documents or external software was downloaded, installed, launched or read; all evidence uses synthetic copies in test workdirs; external acceptance requires owner-approved isolated machine and separate evidence.",
    },
]


def profile_info(profile_id=PROFILE_ID):
    if profile_id != PROFILE_ID:
        return None
    return {
        "profileId": PROFILE_ID,
        "label": "旧库导入与回退迁移工具（内部参考配置）",
        "referenceKind": "internal-migration-profile",
        "legacySchema": LEGACY_SCHEMA,
        "desktopSoftware": "Legacy LabArchive mac/Windows apps not installed/downloaded/launched; not a real legacy app acceptance",
        "schemaNote": "Synthetic legacy schema subset inspired by mac/DeskPrototype/Room room.json and NotebookDocument 记录本.json; no real user library read",
    }


def capability_diff():
    counts = {"supported": 0, "limited_degradation": 0, "unsupported": 0,
              "unverified_external": 0}
    for item in CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": profile_info(),
        "capabilities": copy.deepcopy(CAPABILITIES),
        "summary": counts,
        "total": len(CAPABILITIES),
        "unsupportedCodes": {
            "real_legacy_app_database_and_all_formats": "unsupported_capability",
            "native_app_entry_switch_and_windows_gui": "unsupported_capability",
            "external_legacy_desktop_and_real_user_data_unverified": "unverified_external",
        },
    }


def unverified_external_report():
    return {
        "verified": False,
        "profileId": PROFILE_ID,
        "legacySchema": LEGACY_SCHEMA,
        "policy": "headless boundary: no legacy LabArchive macOS/Windows app or GUI launch; no download/install; no real user legacy library, personal directory, original documents or config read or write; only explicit synthetic source copies in test workdir",
        "softwareStatement": "Legacy LabArchive mac/Windows applications not installed/downloaded/launched by this card; only existing source code was read statically and synthetic fixtures were created; no real user data accessed",
        "nativeFormats": [".room.json", "folders.json", "记录本.json", "照片/*.jpg", ".labarchive legacy database"],
        "features": {
            "realLegacyLibraryMigration": False,
            "nativeAppEntrySwitch": False,
            "windowsHostMigration": False,
            "bookmarkAndSecurityScopedAccess": False,
            "resourceForkAndXattrPreservation": False,
            "nativeOfficeBinaryMigration": False,
        },
        "requiredForVerification": "Owner-approved isolated machine with genuine legacy app copy and a synthetic/isolated library copy; never download/install/launch from this card or read user workspaces.",
        "noLaunchStatement": "MIG-01 did not launch, install, download or connect to any legacy desktop application, Office/ImageJ/FlowJo/SPSS/Illustrator app or user library.",
    }
