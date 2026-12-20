"""Capability declarations and external-unverified report for MOD-H events."""
from __future__ import annotations

import copy

PROFILE_ID = "flowjo-style"
BOUNDARY_RULE = "inclusive"
CAPABILITIES = [
    {
        "id": "H01_sample_import_identity_missing_refs",
        "title": "样本导入、同名身份区分与缺失引用报告",
        "status": "supported",
        "publicApi": "adapters.flow_formats.resolve_workspace_samples + EventSession.import_workspace/list_samples/get_sample/workspace_report",
        "note": "Samples identified by sampleId + locator + optional SHA-256 (never basename); same-name samples in different directories remain distinct; missing sample files/references returned in explicit missing list; caller-provided bytes only, original hashes unchanged; snapshot reopen preserves identities/missing/data.",
    },
    {
        "id": "H02_scatter_rectangle_polygon_gates",
        "title": "图窗散点、矩形/多边形门与逐个成员身份",
        "status": "supported",
        "publicApi": "EventSession.scatter/create_rectangle_gate/create_polygon_gate/gate_members",
        "note": "Closed boundary rule (points on rectangle/polygon edges and vertices included); members are returned as sorted stable event IDs, not just counts; invalid bounds/vertices/self-intersection/out-of-bounds/empty gates fail explicitly with PACT ErrorResponse.",
    },
    {
        "id": "H03_parent_child_hierarchy_statistics",
        "title": "父子门层级、子集约束与同步统计",
        "status": "supported",
        "publicApi": "EventSession.create_*_gate(parent_gate_id=...)/update_gate/set_gate_parent/refresh_statistics/get_gate_statistics/gate_tree",
        "note": "Child members are computed as geometry members intersected with immediate parent members (therefore subset of parent, verified event-by-event); counts and percentOfParent/percentOfTotal denominators recomputed on refresh_statistics; Q03 fixture gives parent=4, child=2, 50% of parent, 40% of total; snapshot reopen preserves hierarchy/members/stats.",
    },
    {
        "id": "fcs_readonly_subset_parser",
        "title": "只读 FCS 2.0/3.0 列表模式子集与合成工作区清单",
        "status": "limited_degradation",
        "publicApi": "adapters.flow_formats.parse_fcs/parse_workspace_manifest/resolve_workspace_samples",
        "note": "Only FCS 2.0/3.0 list mode ($MODE=L), FLOAT32 or unsigned INTEGER 16/32-bit, ascending/descending byte order, TEXT+HEADER+DATA read-only subset and internal synthetic flowjo.workspace.v1 manifest; ANALYSIS/compensation/$SPILLOVER/$NEXTDATA/non-L/other datatypes are rejected explicitly; native FlowJo WSP not parsed/written.",
    },
    {
        "id": "H04_coordinate_transforms",
        "title": "线性/对数/双指数坐标变换",
        "status": "unsupported",
        "publicApi": None,
        "note": "Only raw channel values and scatter coordinates are exposed; no linear/log/biexponential transform pipeline or inverse lookup is implemented.",
    },
    {
        "id": "H05_templates_batch_processing",
        "title": "分组模板与批量处理",
        "status": "unsupported",
        "publicApi": None,
        "note": "No gate/statistics templates, batch application across workspace samples, or mismatch pausing workflow is implemented.",
    },
    {
        "id": "H06_compensation_matrices",
        "title": "补偿矩阵/通道顺序与补偿后基准",
        "status": "unsupported",
        "publicApi": None,
        "note": "FCS $SPILLOVER/$COMP keys are explicitly rejected by the parser; no compensation matrix application or compensated benchmark is supported.",
    },
    {
        "id": "H07_workspace_move_exchange",
        "title": "工作区移动、路径重连与原生交换",
        "status": "unsupported",
        "publicApi": None,
        "note": "Internal manifest resolution supports missing-reference reporting only; no native WSP exchange, moved-directory relink workflow, or cross-application exchange is implemented.",
    },
    {
        "id": "H08_layout_extensions",
        "title": "多图窗布局与固定扩展",
        "status": "unsupported",
        "publicApi": None,
        "note": "No graph-window layout, plugin/extension snapshot replay, or UI workspace layout is implemented.",
    },
    {
        "id": "flowjo_desktop_native_wsp_external",
        "title": "真实 FlowJo 桌面软件与原生 WSP 交换",
        "status": "unverified_external",
        "publicApi": None,
        "note": "FlowJo desktop software and native .wsp workspaces were not installed/downloaded/launched/accessed by this card; external verification needs an owner-approved isolated environment and separate evidence.",
    },
]


def profile_info():
    return {
        "profileId": PROFILE_ID,
        "label": "FlowJo 风格事件数据工作区（内部参考配置）",
        "referenceKind": "internal-reference-profile",
        "desktopSoftware": "FlowJo desktop not installed/downloaded/launched; not a real FlowJo acceptance",
        "boundaryRule": BOUNDARY_RULE,
        "eventIdScheme": "event-000001… stable per session; sample-sampleId stable from manifest/workspace",
        "gateIdScheme": "gate-0001…; rectangle/polygon closed-boundary inclusive",
        "statisticsDenominators": ["parentCount (total events for root gates)", "totalCount (sample event count)"],
        "nativeFormats": [".wsp", ".fcs (full format unsupported; read-only subset only)"],
    }


def capability_diff():
    counts = {"supported": 0, "limited_degradation": 0, "unsupported": 0,
              "unverified_external": 0}
    for item in CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": copy.deepcopy(profile_info()),
        "capabilities": copy.deepcopy(CAPABILITIES),
        "summary": counts,
        "total": len(CAPABILITIES),
    }


def unverified_external_report():
    return {
        "verified": False,
        "profileId": PROFILE_ID,
        "policy": "headless boundary: no FlowJo/Origin/Office/GUI launch; no download/install; no user FlowJo workspace/sample/config read or write; native .wsp and full FCS formats not supported",
        "softwareStatement": "FlowJo desktop software not installed/downloaded/launched by this card; native workspaces and user samples not accessed",
        "nativeFormats": [".wsp", ".fcs (full format)"],
        "features": {
            "desktopReopen": False,
            "nativeWorkspaceRoundTrip": False,
            "compensation": False,
            "coordinateTransforms": False,
            "batchTemplates": False,
            "extensionPlayback": False,
        },
        "requiredForVerification": "owner-approved isolated FlowJo environment or documented offline native workspace/sample fixtures; native WSP/FCS round-trip evidence must be recorded separately",
    }


__all__ = ["PROFILE_ID", "BOUNDARY_RULE", "CAPABILITIES", "profile_info",
           "capability_diff", "unverified_external_report"]
