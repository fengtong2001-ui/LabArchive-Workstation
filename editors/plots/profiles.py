"""Capability declarations and external-unverified report for MOD-E plots."""
from __future__ import annotations

import copy

PROFILE_ID = "origin-style"
ROLES_DECLARED = {
    "x": "X coordinate field bound by stable field ID",
    "y": "Y value field bound by stable field ID",
    "error": "Y error-bar magnitude field (non-negative, bound by stable field ID)",
    "ignore": "retained data column not bound to curves",
}
CAPABILITIES = [
    {
        "id": "E01_column_roles",
        "title": "列角色与稳定字段 ID 映射",
        "status": "supported",
        "publicApi": "PlotSession.add_field/set_field_role/reorder_fields/add_curve/curve_series",
        "note": "X/Y/error/ignore roles declared; curves and layers reference stable fieldId, never column index; field reorder keeps curve bindings and series values intact.",
    },
    {
        "id": "E02_layer_axis_editing",
        "title": "坐标轴与曲线/图层属性编辑",
        "status": "supported",
        "publicApi": "PlotSession.update_axis/set_axis_range/set_axis_ticks/set_axis_unit/update_curve/update_layer/undo/redo",
        "note": "Axis range/ticks/title/unit and curve style/legend edits are independent undoable model changes; raw field values are never mutated. Basic multiple axes/layers containers exist; shared-axis synchronization (E04) is not implemented.",
    },
    {
        "id": "E03_linear_least_squares_fit",
        "title": "确定性最小二乘线性拟合",
        "status": "supported",
        "publicApi": "PlotSession.linear_fit with injected LinearFitEngine port",
        "note": "Fit y=slope*x+intercept via injected fit_engine (workers/plots LinearFitEngine); records field IDs/range/parameters/residuals/inputDigest; residue tolerance abs(actual-reference)<=1e-10+1e-8*abs(reference); fit records immutable and separate from plot style/raw data.",
    },
    {
        "id": "E06_fit_controls_weighted_range_residuals",
        "title": "拟合权重/区间限制/排除原因/残差表（线性拟合子集）",
        "status": "limited_degradation",
        "publicApi": "PlotSession.linear_fit(weights=..., x_range=...)",
        "note": "Positive finite weights, inclusive xRange, explicit per-point exclusion reasons (missing_value/non_finite/invalid_weight/out_of_range) and full residual table exist for linear least squares only; nonlinear/polynomial/robust fits, confidence/prediction bands and residual diagnostics plots are not implemented.",
    },
    {
        "id": "E04_multiplot_overlay_shared_axis_sync",
        "title": "多图叠加与共享 X 轴同步",
        "status": "unsupported",
        "publicApi": None,
        "note": "Basic multiple layer/axis containers exist and can be edited independently, but linked/shared-axis range synchronization and multi-panel overlay workspace behaviors are not implemented; no silent sync is claimed.",
    },
    {
        "id": "E05_matrix_heatmap_contour",
        "title": "矩阵热图/等高线与缺失区域",
        "status": "unsupported",
        "publicApi": None,
        "note": "No matrix/heatmap/contour plot model or matrix missing-value handling is implemented.",
    },
    {
        "id": "E07_templates_batch_graphs",
        "title": "图模板与批图",
        "status": "unsupported",
        "publicApi": None,
        "note": "No template save/rebind/batch graph generation API or template files are implemented.",
    },
    {
        "id": "E08_3d_surface_and_native_origin_exchange",
        "title": "三维曲面与原生 Origin 工程交换",
        "status": "unsupported",
        "publicApi": None,
        "note": "No 3D surface model, viewpoint state or OPJ/OPJU reader/writer is implemented.",
    },
    {
        "id": "origin_desktop_native_opj_opju_exchange",
        "title": "真实 Origin 桌面重开与原生工程往返",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Origin/OriginPro desktop software and native .opj/.opju round-trip were not installed/downloaded/launched/accessed by this card; external verification requires owner-approved isolated environment and separate evidence.",
    },
]


def profile_info(profile_id=PROFILE_ID):
    if profile_id != PROFILE_ID:
        return None
    return {
        "profileId": PROFILE_ID,
        "label": "Origin 风格科学绘图（内部参考配置）",
        "referenceKind": "internal-reference-profile",
        "desktopSoftware": "Origin/OriginPro not installed/downloaded/launched; not a real Origin acceptance",
        "roles": copy.deepcopy(ROLES_DECLARED),
        "nativeFormats": [".opj", ".opju"],
        "publicCapabilities": ["E01", "E02", "E03", "linear-fit subset of E06"],
    }


def capability_diff():
    counts = {"supported": 0, "limited_degradation": 0, "unsupported": 0,
              "unverified_external": 0}
    for item in CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": copy.deepcopy(profile_info()),
        "roles": copy.deepcopy(ROLES_DECLARED),
        "capabilities": copy.deepcopy(CAPABILITIES),
        "summary": counts,
        "total": len(CAPABILITIES),
    }


def unverified_external_report():
    return {
        "verified": False,
        "profileId": PROFILE_ID,
        "policy": "headless boundary: no Origin/OriginPro/GUI launch; no download/install; no user Origin project/data/config read or write; native .opj/.opju parsing/writing not implemented",
        "softwareStatement": "Origin/OriginPro desktop software not installed/downloaded/launched by this card; native projects and user files not accessed",
        "nativeFormats": [".opj", ".opju"],
        "features": {
            "desktopReopen": False,
            "nativeProjectRoundTrip": False,
            "nativeGraphExport": False,
            "batchGraphTemplates": False,
            "matrixHeatmapContour": False,
        },
        "requiredForVerification": "owner-approved isolated Origin environment or documented offline fixtures; native OPJ/OPJU round-trip evidence must be recorded separately",
    }


__all__ = ["PROFILE_ID", "ROLES_DECLARED", "CAPABILITIES", "profile_info",
           "capability_diff", "unverified_external_report"]
