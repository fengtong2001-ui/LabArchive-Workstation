"""Synthetic internal legacy workspace fixture for MIG-01 (never real user data).

Creates an explicit caller-supplied fresh directory containing a documented
subset of legacy structures inspired by mac/DeskPrototype/Room: folders.json,
room.json, 记录本.json + 照片, drafts and payload files.  Marker schema is
labarchive.legacy.workspace.v1 and is synthetic; it is NOT a full legacy app
store.  All bytes are deterministic and synthetic (PNG/JPEG/docx bytes only
use recognizable headers plus deterministic text; no real binary parser).
"""
from __future__ import annotations

import json
from pathlib import Path

LEGACY_SCHEMA = "labarchive.legacy.workspace.v1"
SOURCE_VERSION = "legacy-2026-12-17"
NOTEBOOK_DIR = "roots/micro/实验记录本 2026-12-13"
PHOTO_PRESENT = "11111111-1111-1111-1111-111111111111"
PHOTO_MISSING = "22222222-2222-2222-2222-222222222222"


def _write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def write_legacy_fixture(root):
    base = Path(root)
    if base.exists() and any(base.iterdir()):
        raise ValueError("legacy fixture root must be fresh/empty")
    base.mkdir(parents=True, exist_ok=True)
    _write_json(base / "legacy-version.json", {
        "schema": LEGACY_SCHEMA,
        "sourceVersion": SOURCE_VERSION,
        "appFamily": "labarchive-desk-prototype-subset",
        "note": "synthetic internal legacy schema for MIG-01 evidence; not a real user library",
    })
    _write_json(base / "folders.json", [
        {"id": "root-0001", "name": "显微观察", "locator": "roots/micro", "offline": False},
        {"id": "root-0002", "name": "离线旧盘", "locator": "roots/offline-drive",
         "offline": True},
    ])
    room = {
        "version": 2, "cornerLayout": 1,
        "objects": [
            {"objectId": "obj-0001", "rootId": "root-0001", "loc": "desk",
             "position": [0.22, 0.41], "name": "组织全景.png", "kind": "image",
             "metadata": {"relativePath": "roots/micro/组织全景.png", "legacyRef": "img-0001"}},
            {"objectId": "obj-0002", "rootId": "root-0001", "loc": "desk",
             "position": [0.55, 0.43], "name": "组织全景.png", "kind": "image",
             "metadata": {"relativePath": "roots/micro/sub/组织全景.png",
                          "legacyRef": "img-0002"}},
            {"objectId": "obj-0003", "rootId": "root-0001", "loc": "desk",
             "position": [0.32, 0.55], "name": "观察记录.txt", "kind": "text",
             "metadata": {"relativePath": "roots/micro/观察记录.txt",
                          "legacyRef": "doc-0001"}},
            {"objectId": "obj-0004", "rootId": "root-0001", "loc": "shelf",
             "position": [0.33, 0.60], "name": "实验记录本 2026-12-13",
             "kind": "folder", "notebook": True,
             "metadata": {"notebook": "实验记录本 2026-12-13"}},
            {"objectId": "obj-0005", "rootId": "root-0001", "loc": "custom-corner",
             "position": [0.12, 0.18], "name": "未映射位置图.png", "kind": "image",
             "metadata": {"relativePath": "roots/micro/未映射位置图.png",
                          "legacyRef": "img-0003"}},
            {"objectId": "obj-0006", "rootId": "root-0001", "loc": "desk",
             "position": [0.60, 0.22], "name": "未分类.dat", "kind": "other",
             "metadata": {"relativePath": "roots/micro/未分类.dat"}},
            {"objectId": "obj-0007", "rootId": "root-0001", "loc": "desk",
             "position": [0.75, 0.25], "name": "旧仪器导出.xyz", "kind": "other",
             "metadata": {"relativePath": "roots/micro/旧仪器导出.xyz"}},
            {"objectId": "obj-0008", "rootId": "root-0002", "loc": "desk",
             "position": [0.50, 0.50], "name": "离线文档.txt", "kind": "text",
             "metadata": {"relativePath": "roots/offline-drive/离线文档.txt"}},
            {"objectId": "obj-0009", "rootId": "root-0001", "loc": "desk",
             "position": [0.82, 0.42], "name": "实验方案.docx", "kind": "word",
             "metadata": {"relativePath": "roots/micro/实验方案.docx",
                          "legacyRef": "doc-0002"}},
        ],
        "order": ["obj-%04d" % i for i in range(1, 10)],
        "piles": [],
        "drafts": {
            "roots/micro/观察记录.txt|0": {
                "revision": "rev-1",
                "changes": {"text": "未提交草稿：补充第 2 页观察笔记"},
            },
            "roots/micro/sub/组织全景.png|0": {
                "revision": "rev-2",
                "changes": {"caption": "待确认图注（同名图第二份）"},
            },
        },
    }
    _write_json(base / "room.json", room)
    _write_bytes(base / "roots/micro/组织全景.png",
                 b"\x89PNG\r\n\x1a\nSYNTHETIC-PNG-A-original-tissue\n")
    _write_bytes(base / "roots/micro/sub/组织全景.png",
                 b"\x89PNG\r\n\x1a\nSYNTHETIC-PNG-B-same-name-different-dir\n")
    _write_bytes(base / "roots/micro/未映射位置图.png",
                 b"\x89PNG\r\n\x1a\nSYNTHETIC-PNG-C-unmapped-layout-position\n")
    _write_bytes(base / "roots/micro/观察记录.txt",
                 "第1页：合成观察记录（只读源副本示例）。\n第2页：处理组与对照组。\n"
                 .encode("utf-8"))
    _write_bytes(base / "roots/micro/实验方案.docx",
                 b"PK\x03\x04SYNTHETIC-DOCX-original-protocol-placeholder\n")
    _write_bytes(base / "roots/micro/未分类.dat",
                 b"SYNTHETIC-UNCLASSIFIED-DAT-01\n")
    _write_bytes(base / "roots/micro/旧仪器导出.xyz",
                 b"SYNTHETIC-LEGACY-INSTRUMENT-XYZ-01\n")
    notebook = {
        "version": 1, "id": "journal-0001", "name": "实验记录本 2026-12-13",
        "paper": "lined",
        "pages": [
            [{"x": 24.0, "y": 60.0, "w": 300.0, "text": "记录页1：合成观察记录"},
             {"x": 40.0, "y": 140.0, "w": 160.0, "asset": PHOTO_PRESENT,
              "caption": "照片1（已附带）", "ratio": 1.5, "angle": 0.0}],
            [{"x": 24.0, "y": 60.0, "w": 300.0, "text": "记录页2：对照结果"},
             {"x": 40.0, "y": 140.0, "w": 160.0, "asset": PHOTO_MISSING,
              "caption": "照片2（源副本缺失）", "ratio": 1.5, "angle": 0.0}],
            [{"x": 24.0, "y": 60.0, "w": 300.0, "text": "记录页3：结论"}],
            [{"x": 24.0, "y": 60.0, "w": 300.0, "text": "记录页4：签名"}],
        ],
    }
    _write_json(base / NOTEBOOK_DIR / "记录本.json", notebook)
    _write_bytes(base / NOTEBOOK_DIR / "照片" / (PHOTO_PRESENT + ".jpg"),
                 b"\xff\xd8\xff\xe0SYNTHETIC-JPEG-photo-1\n\xff\xd9")
    return {
        "schema": LEGACY_SCHEMA,
        "sourceVersion": SOURCE_VERSION,
        "relativePaths": [
            "legacy-version.json", "folders.json", "room.json",
            "roots/micro/组织全景.png", "roots/micro/sub/组织全景.png",
            "roots/micro/未映射位置图.png", "roots/micro/观察记录.txt",
            "roots/micro/实验方案.docx", "roots/micro/未分类.dat",
            "roots/micro/旧仪器导出.xyz",
            NOTEBOOK_DIR + "/记录本.json",
            NOTEBOOK_DIR + "/照片/" + PHOTO_PRESENT + ".jpg",
        ],
        "notebookDir": NOTEBOOK_DIR,
        "notebookId": "journal-0001",
        "photoPresent": PHOTO_PRESENT,
        "photoMissing": PHOTO_MISSING,
    }
