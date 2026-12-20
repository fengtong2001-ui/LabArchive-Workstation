"""Two reference configurations (EndNote-style / Zotero-style) for MOD-J.

Both profiles use the same ReferenceSession implementation, shared entry ID scheme
(ref-0001...), shared attachment reference schema and shared citation rendering port.
They differ only in documented defaults and capability/gap declarations; each profile is
run and validated independently.
"""
from __future__ import annotations

from .styles import STYLE_IDS, STYLE_SPECS

SHARED_INTERFACES = {
    "entryIdScheme": "ref-NNNN (stable, same across both profiles; aliases redirect after merge)",
    "attachmentRefSchema": ["attachmentId", "entryId", "kind", "label", "filename",
                            "mediaType", "sizeBytes", "sha256", "sandboxRef"],
    "citationRenderInterface": ["render(citations, entries_by_id, style)",
                                "CitationPort.insert_citation", "CitationPort.set_citation_style",
                                "CitationPort.locate_entry", "CitationPort.locate_citation"],
    "styles": list(STYLE_IDS),
    "importFormats": ["ris", "bibtex"],
    "sharedSessionImplementation": "editors/references/session.py ReferenceSession",
    "sharedPortImplementation": "editors/references/citation_port.py CitationPort",
}

PROFILES = {
    "endnote": {
        "profileId": "endnote",
        "label": "EndNote 风格参考配置",
        "shortLabel": "EndNote",
        "defaultCitationStyle": "numeric",
        "supportedCitationStyles": list(STYLE_IDS),
        "importDefaults": {"formats": ["ris", "bibtex"], "preserveAuthorOrder": True,
                           "duplicatePolicy": "explicit-report-skip(default)|import(optional)",
                           "invalidPolicy": "explicit-report-skip"},
        "attachmentModes": ["metadata", "sandbox-ref"],
        "nativeLibraryFormats": [".enl", ".enlp", ".sqlite", "EndNote XML/library folder"],
        "desktopSoftware": "EndNote desktop (not installed/downloaded/launched by this card)",
        "capabilityNotes": [
            "EndNote-style default citation style is numeric; author-year also supported.",
            "Native EndNote libraries, filters/styles and Word plugin fields are not read/written; explicit unsupported_capability.",
            "Attachment references are metadata or sandbox-ref entries only; no user attachment copying.",
        ],
    },
    "zotero": {
        "profileId": "zotero",
        "label": "Zotero 风格参考配置",
        "shortLabel": "Zotero",
        "defaultCitationStyle": "author-year",
        "supportedCitationStyles": list(STYLE_IDS),
        "importDefaults": {"formats": ["ris", "bibtex"], "preserveAuthorOrder": True,
                           "duplicatePolicy": "explicit-report-skip(default)|import(optional)",
                           "invalidPolicy": "explicit-report-skip"},
        "attachmentModes": ["metadata", "sandbox-ref"],
        "nativeLibraryFormats": ["zotero.sqlite", "Zotero RDF/JSON export", "storage/ attachments"],
        "desktopSoftware": "Zotero desktop (not installed/downloaded/launched by this card)",
        "capabilityNotes": [
            "Zotero-style default citation style is author-year; numeric also supported.",
            "zotero.sqlite / storage folder / connector / sync are not read/written; explicit unsupported_capability.",
            "Attachment references are metadata or sandbox-ref entries only; no user attachment copying.",
        ],
    },
}

CAPABILITIES = [
    {"id": "references.import_ris", "component": "references", "label": "RIS 批量导入",
     "route": "editors/references", "provider": "MOD-J", "status": "supported",
     "publicApi": "ReferenceSession.import_ris", "bothProfiles": True,
     "note": "multi-record; author order/year/title/identifiers preserved; duplicates/invalid explicit report"},
    {"id": "references.import_bibtex", "component": "references", "label": "BibTeX 批量导入",
     "route": "editors/references", "provider": "MOD-J", "status": "supported",
     "publicApi": "ReferenceSession.import_bibtex", "bothProfiles": True,
     "note": "braces/quotes/escapes/accents/Unicode/macros; institutional & CJK authors preserved"},
    {"id": "references.collections_tags", "component": "references", "label": "分组/分类/标签",
     "route": "editors/references", "provider": "MOD-J", "status": "supported",
     "publicApi": "ReferenceSession.create_collection/add_to_collection/add_tag/search_entries",
     "bothProfiles": True, "note": "deleting a collection never deletes entries"},
    {"id": "references.attachments", "component": "references", "label": "附件引用（元数据/沙盒引用）",
     "route": "editors/references", "provider": "MOD-J", "status": "supported",
     "publicApi": "ReferenceSession.add_attachment/attachments_for/locate_entry",
     "bothProfiles": True,
     "note": "no user attachment copying and no filesystem access; metadata or sandbox-ref only"},
    {"id": "references.citation_styles", "component": "references", "label": "数字序/作者年份制引文与书目",
     "route": "editors/references", "provider": "MOD-J", "status": "supported",
     "publicApi": "styles.render; CitationPort.insert_citation/set_citation_style",
     "bothProfiles": True,
     "note": "numeric first-appearance numbering; author-year same-author/year a/b suffix; page rules p./pp.; bibliography reflow only"},
    {"id": "references.duplicate_merge", "component": "references", "label": "重复检测与合并/撤销",
     "route": "editors/references", "provider": "MOD-J", "status": "supported",
     "publicApi": "ReferenceSession.find_duplicates/merge_entries/undo/redo",
     "bothProfiles": True,
     "note": "aliases redirect old ids to primary; attachments/tags/collections merged; undo restores entries/aliases/attachments"},
    {"id": "references.citation_port_document_gap",
     "component": "references", "label": "文档正文引文锚点（MOD-F 缺口有限降级）",
     "route": "editors/references/citation_port", "provider": "MOD-J CitationPort + MOD-F public API",
     "status": "limited_degradation",
     "publicApi": "DocumentSession.insert_paragraph/delete_block/paragraph_order/to_snapshot",
     "bothProfiles": True,
     "note": "MOD-F has no native citation field/anchor or text-range replace API; CitationPort inserts undoable citation display paragraphs through public API and hosts the document-side anchor mapping; not claimed as native MOD-F field"},
    {"id": "references.s4_path", "component": "references", "label": "S4 引文路径（库→正文→条目→附件）",
     "route": "editors/references/citation_port", "provider": "MOD-J",
     "status": "supported", "publicApi": "CitationPort.locate_citation/locate_entry/refresh",
     "bothProfiles": True, "note": "two-way traceability within reference/citation subset; layout/figure refresh of full S4 remains later work"},
    {"id": "references.pdf_annotations", "component": "references", "label": "PDF 附件批注/笔记",
     "route": "unsupported", "provider": "—", "status": "unsupported",
     "publicApi": "—", "bothProfiles": True,
     "note": "J05 PDF annotation editing not implemented; no PDF/annotation files read"},
    {"id": "references.native_library_migration", "component": "references",
     "label": "EndNote/Zotero 原生库迁移/Word 引文域",
     "route": "unsupported", "provider": "—", "status": "unsupported",
     "publicApi": "—", "bothProfiles": True,
     "note": "No .enl/.enlp/.sqlite or zotero.sqlite / Word plugin field import/export; explicit unsupported_capability"},
    {"id": "references.external_desktop_unverified", "component": "references",
     "label": "真实 EndNote/Zotero 桌面软件重开/插件/云同步",
     "route": "external", "provider": "EndNote/Zotero desktop (not launched)",
     "status": "unverified_external", "publicApi": "—", "bothProfiles": True,
     "note": "Real desktop software, native libraries, Word plugin domains, cloud sync/login and PDF annotations are not downloaded/installed/launched; user libraries/config not read or written"},
]

UNVERIFIED_EXTERNAL = {
    "verified": False,
    "policy": "headless boundary: no EndNote/Zotero/Office/WPS/GUI launch; no user library/attachment/config read or write; no network",
    "softwareStatement": "EndNote and Zotero desktop software are not installed/downloaded/launched by this card; native library files and user configs were not accessed",
    "profiles": {
        "endnote": {
            "profileId": "endnote", "label": "EndNote 风格参考配置",
            "desktopSoftware": "EndNote desktop (not launched/verified)",
            "nativeLibraries": [".enl", ".enlp", ".sqlite", "EndNote XML"],
            "unverifiedCapabilities": ["real EndNote desktop open/import/export", "EndNote styles/filters",
                                       "Word plugin citation fields", "EndNote sync/login", "PDF annotations"],
            "verified": False,
            "reason": "headless_boundary_forbids_launching_gui_reference_software_or_reading_user_libraries",
            "requiredForVerification": "owner-approved isolated desktop window/VM and sandboxed library copies",
            "currentEvidence": "internal profile tests only (RIS/BibTeX, citation port, merge/undo)",
        },
        "zotero": {
            "profileId": "zotero", "label": "Zotero 风格参考配置",
            "desktopSoftware": "Zotero desktop (not launched/verified)",
            "nativeLibraries": ["zotero.sqlite", "storage/", "Zotero RDF/JSON"],
            "unverifiedCapabilities": ["real Zotero desktop open/import/export", "zotero.sqlite/storage",
                                       "Word/LibreOffice plugin fields", "Zotero sync/login", "PDF annotations"],
            "verified": False,
            "reason": "headless_boundary_forbids_launching_gui_reference_software_or_reading_user_libraries",
            "requiredForVerification": "owner-approved isolated desktop window/VM and sandboxed library copies",
            "currentEvidence": "internal profile tests only (RIS/BibTeX, citation port, merge/undo)",
        },
    },
}


def profile_ids():
    return list(PROFILES)


def profile_info(profile):
    if profile not in PROFILES:
        raise ValueError("unknown reference profile %r" % (profile,))
    return PROFILES[profile]


def capability_diff():
    by_status = {}
    for cap in CAPABILITIES:
        by_status[cap["status"]] = by_status.get(cap["status"], 0) + 1
    return {
        "profiles": {pid: dict(p) for pid, p in PROFILES.items()},
        "sharedInterfaces": dict(SHARED_INTERFACES),
        "capabilities": [dict(c) for c in CAPABILITIES],
        "summary": {"capabilities": len(CAPABILITIES), "byStatus": by_status,
                    "profiles": len(PROFILES),
                    "citationStyles": list(STYLE_IDS)},
        "styleSpecs": dict(STYLE_SPECS),
        "unverifiedExternal": unverified_external_report(),
    }


def unverified_external_report():
    return {
        "verified": False,
        "policy": UNVERIFIED_EXTERNAL["policy"],
        "softwareStatement": UNVERIFIED_EXTERNAL["softwareStatement"],
        "profiles": {k: dict(v) for k, v in UNVERIFIED_EXTERNAL["profiles"].items()},
    }
