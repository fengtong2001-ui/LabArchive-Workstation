"""Capability declarations and external-unverified report for DEMO-03."""
from __future__ import annotations

import copy

from editors.events import (capability_diff as events_capabilities,
                            unverified_external_report as events_external)
from editors.statistics import (capability_diff as statistics_capabilities,
                                unverified_external_report as statistics_external)
from editors.vector import (capability_diff as vector_capabilities,
                            unverified_external_report as vector_external)

PROFILE_ID = "demo03-m4-integration"
PROFILE = {
    "profileId": PROFILE_ID,
    "label": "M4 专业分析与组版联动（内部集成参考）",
    "referenceKind": "internal-integration-profile",
    "desktopSoftware": "FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ desktop not installed/downloaded/launched; not a real external acceptance",
    "modulesComposed": ["adapters.flow_formats", "editors.events", "workers.statistics",
                        "editors.statistics", "editors.vector", "adapters.vector_render",
                        "editors.references", "editors.document", "demo.s2.citations"],
}


def profile_info(profile_id=PROFILE_ID):
    if profile_id != PROFILE_ID:
        return None
    return copy.deepcopy(PROFILE)


CAPABILITIES = [
    {
        "id": "S3_events_subset_to_statistics_pipeline",
        "title": "S3 合成事件表→门控子集→统计表/频数与描述输出→组版图框",
        "status": "supported",
        "publicApi": "demo.s3.workflow.S3Workflow",
        "note": "Synthetic FCS/workspace -> EventSession parent/child gates -> stable event subset -> StatisticsSession variable dictionary with value labels/user missing/units registry -> descriptive/frequency output IDs -> MOD-K linked data frames; event IDs/row IDs/variable IDs/output IDs traceable.",
    },
    {
        "id": "S3_stale_upstream_change_and_explicit_refresh",
        "title": "S3 上游门控变更标记 stale 与显式 refresh 重算",
        "status": "supported",
        "publicApi": "S3Workflow.update_upstream_parent/refresh/current_summary/stale_view/render_layout/sync_layout_from_statistics",
        "note": "Upstream parent gate change marks EventSession statistics stale and integration summaries/layout as stale/current=false; stale reads refuse with invalid_command/statistics_stale; refresh recomputes events, stats filters/outputs and linked frames; standardized fields/units metadata unchanged.",
    },
    {
        "id": "S3_layout_isolation_and_snapshot",
        "title": "S3 版式操作不触发统计重算、第二文档独立与快照重开",
        "status": "supported",
        "publicApi": "S3Workflow.make_layout_document/render_layout; LinkedLayoutBoard",
        "note": "Artboard/layer layout operations do not call the stats/recalc port and do not modify event/statistics snapshots or outputs; same figure data in a second document keeps independent page positions; workflow snapshot reopens event/stats/layout state and continues refresh.",
    },
    {
        "id": "S4_citation_chain_both_profiles",
        "title": "S4 文献导入/重复合并撤销/引文样式切换/双向追溯/快照重开（endnote+zotero）",
        "status": "supported",
        "publicApi": "demo.s3.citations.run_s4_citations (composes demo.s2.citations.S4CitationWorkflow over MOD-J/MOD-F)",
        "note": "RIS+BibTeX import, duplicate merge with undo/redo and old citation redirection, numeric/author-year switch affecting only citation display paragraphs and bibliography, locate citation/entry/attachments in both directions, snapshot reopen and switch-again for endnote and zotero profiles.",
    },
    {
        "id": "S4_same_figure_layout_update",
        "title": "S4 组版同图更新只替换图内内容并保留排版坐标/其他图框/其他文档",
        "status": "supported",
        "publicApi": "LinkedLayoutBoard.update_frame_a/update_frame_b/make_second_document/render_artboard; MOD-K update_frame_data/vector_render.render_svg",
        "note": "Two independent linked frames A/B on one artboard across layers plus second artboard; updating one frame changes only its content/binding, keeps panel labels/outer geometry/style/layer order/other frame/second document unchanged; layout ops trigger zero recalc notifications; frozen/locked/mismatch/missing errors retain old values.",
    },
    {
        "id": "limited_synthetic_formats_and_basic_stats",
        "title": "有限降级：合成 FCS 子集/合成工作区、基础统计与 SVG 子集",
        "status": "limited_degradation",
        "publicApi": "adapters.flow_formats/FCS subset; workers.statistics basic frequency/descriptive; adapters.vector_render SVG subset",
        "note": "FCS only list-mode FLOAT32 FCS2.0/3.0 subset and internal flowjo.workspace.v1 (not .wsp); statistics limited to frequency/basic descriptive with discrete/range user missing; rendering limited to deterministic SVG rect/ellipse/bars/points (no PDF/raster/full SVG/fonts/colour management).",
    },
    {
        "id": "unsupported_advanced_modules_and_native_exchange",
        "title": "未实现：I04–I08/K04–K08 及 FlowJo/SPSS/Illustrator/Office 原生文件交换",
        "status": "unsupported",
        "publicApi": None,
        "note": "No crosstabs/regression/syntax replay/complex designs/SAV-ZSAV/SPV, no native WSP, no paths/bezier/typography/PDF/raster/color management/.ai roundtrip, no Office/ImageJ/EndNote/Zotero native library migration; external desktop software is not launched or verified.",
    },
    {
        "id": "external_desktop_apps_unverified",
        "title": "真实 FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ 桌面软件未验",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No external desktop application, native document, GUI, font or user library/data/config was downloaded, installed, launched or read; external verification requires owner-approved isolated environment.",
    },
]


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
            "unsupported_advanced_modules_and_native_exchange": "unsupported_capability",
            "external_desktop_apps_unverified": "unverified_external",
        },
    }


def module_capability_summaries():
    return {
        "events": events_capabilities(),
        "statistics": statistics_capabilities(),
        "vector": vector_capabilities(),
    }


def unverified_external_reports():
    reports = {
        "demo03_integration": {
            "verified": False,
            "profileId": PROFILE_ID,
            "policy": "headless integration boundary: no FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ/SPSS/Origin or GUI launch; no download/install; no user data/library/project/font/config read or write; native formats not implemented",
            "softwareStatement": "FlowJo, IBM SPSS Statistics, Adobe Illustrator, EndNote, Zotero, Office/WPS and ImageJ desktop software not installed/downloaded/launched by DEMO-03; only existing isolated headless assets used by regression tests",
            "nativeFormats": [".wsp", ".sav", ".zsav", ".spv", ".ai", ".ait", ".pdf", ".enl", ".rdf", ".sqlite", ".docx", ".pptx", ".xlsx"],
            "features": {
                "desktopReopen": False,
                "nativeExchange": False,
                "guiKeyboardRecording": False,
                "externalFontRendering": False,
                "realStatisticsEngines": False,
            },
            "requiredForVerification": "Owner-approved isolated environment with genuine external applications and synthetic native fixtures; never downloaded/installed/launched by this card.",
            "noLaunchStatement": "DEMO-03 did not launch, install, download or connect to any external desktop application, GUI toolkit or user library/data file.",
        },
        "events": events_external(),
        "statistics": statistics_external(),
        "vector": vector_external(),
    }
    return reports
