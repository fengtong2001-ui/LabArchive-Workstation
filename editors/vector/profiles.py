"""Capability declarations and external-unverified report for MOD-K (stdlib only)."""
from __future__ import annotations

import copy

PROFILE_ID = "illustrator-style"
DOCUMENT_SCHEMA = "vector.document.v1"
SVG_SCHEMA = "vector.svg.v1"
SHAPE_TYPES = ("rect", "ellipse")
FRAME_DATA_KINDS = ("bars", "points")
ALIGN_MODES = ("left", "right", "top", "bottom", "centerX", "centerY")
DISTRIBUTE_AXES = ("horizontal", "vertical")
MARQUEE_BOUNDARY_RULE = "closed_intersect"

PROFILE = {
    "profileId": PROFILE_ID,
    "label": "Illustrator 风格科研矢量组版（内部参考配置）",
    "referenceKind": "internal-reference-profile",
    "desktopSoftware": "Adobe Illustrator desktop not installed/downloaded/launched; not a real Illustrator acceptance",
    "documentSchema": DOCUMENT_SCHEMA,
    "svgSchema": SVG_SCHEMA,
    "idSchemes": {
        "artboardId": "artboard-0001... stable per artboard",
        "layerId": "layer-0001... stable per layer",
        "shapeId": "shape-0001... stable per basic shape object",
        "frameId": "frame-0001... stable per linked data frame object",
        "linkId": "link-0001... stable per frame data binding link",
        "version": "r1, r2, ... monotonic document versions",
    },
    "coordinateSemantics": {
        "artboard": "page position (x,y) plus width/height; objects use artboard-local coordinates",
        "shape": "axis-aligned bounding box x,y,width,height with top-left origin; positive finite sizes",
        "frame": "outer box geometry/style/panel label fixed across data refresh; only content/binding change on data update",
    },
    "layerAndExportOrder": "artboardOrder -> artboard.layerOrder (back-to-front) -> layer.objectOrder (back-to-front); locked visible objects are exported with locked markers; invisible layers/objects are skipped",
    "marqueeBoundaryRule": MARQUEE_BOUNDARY_RULE + " (closed rectangle intersection: touching edges count as hit)",
    "lockSemantics": "locked objects and objects on locked layers are skipped by selection transforms/move/delete/align/distribute; direct mutation returns invalid_command/object_locked or layer_locked",
    "recalcIsolation": "move_artboard/reorder_layer/reorder_object/selection/transform never call the injected recalc port; only update_frame_data notifies frame data update",
}


def profile_info(profile_id=PROFILE_ID):
    if profile_id != PROFILE_ID:
        return None
    return copy.deepcopy(PROFILE)


CAPABILITIES = [
    {
        "id": "K01_selection_and_transform",
        "title": "框选、移动、按约束缩放与精确尺寸输入（可撤销重做）",
        "status": "supported",
        "publicApi": "VectorSession.marquee_select/select_object/move_selection/resize_selection/set_object_geometry/undo/redo",
        "note": "Marquee uses closed rectangle intersection with exact hit object IDs including locked visible objects; move/unconstrained or aspect-locked resize and exact geometry input validate finite numbers/positive sizes/aspect consistency; invalid input returns PACT ErrorResponse with unchanged snapshot; each transform participates in undo/redo.",
    },
    {
        "id": "K02_artboards_layers_zorder_lock_align",
        "title": "多画板/多图层、对象 z-order、锁定/解锁、跨画板图层移动、对齐与均匀分布",
        "status": "supported",
        "publicApi": "VectorSession.add_artboard/add_layer/reorder_layer/move_artboard/move_object/reorder_object/delete_object/set_object_locked/set_layer_locked/align_selection/distribute_selection/undo/redo",
        "note": "At least 2 artboards and multiple layers per artboard; layerOrder/objectOrder define paint order and SVG export order; locked objects/layers stay unchanged under transform/move/delete/align/distribute; artboard/layer layout operations trigger zero recalc notifications; undo/redo snapshots restore hierarchy.",
    },
    {
        "id": "K03_linked_data_frames_layout",
        "title": "同一画板两个独立链接图框：独立刷新、版本来源可追溯、更新图不改版面",
        "status": "supported",
        "publicApi": "VectorSession.add_data_frame/update_frame_data/refresh_frame/set_frame_frozen/get_frame_binding/frame_provenance",
        "note": "Each frame carries stable frameId/linkId, panel label, fixed outer geometry/style, and binding sourceId/sourceVersion/bindingVersion/contentDigest/frozen. Updating one frame changes only its content/binding; the other frame, panel labels, outer frame geometry/style, artboard/layer order and layout remain unchanged; source mismatch/missing/invalid data/frozen/locked errors are explicit PACT ErrorResponse keeping old value; same data referenced by two documents has independent layout state.",
    },
    {
        "id": "svg_render_subset",
        "title": "有限降级：确定性 SVG 序列化子集（矩形/椭圆/柱/点数据图框）",
        "status": "limited_degradation",
        "publicApi": "adapters.vector_render.render_svg/render_document/capabilities",
        "note": "Only deterministic SVG text/bytes for rect/ellipse shapes and bars/points data frames; layer/object order, locked/invisible rules, panel labels and basic geometry/style included; generic sans-serif text only with no external fonts; no PDF/PNG rasterization, paths/bezier/boolean, typography/subscript, colour management/masks/clipping, or native AI output.",
    },
    {
        "id": "K04_paths_anchors_bezier_boolean",
        "title": "路径编辑、锚点/控制柄、贝塞尔与布尔运算",
        "status": "unsupported",
        "publicApi": None,
        "note": "No editable paths, anchor/handle editing, curves/bezier booleans, fill rules or clipping are implemented; basic rect/ellipse boxes only.",
    },
    {
        "id": "K05_typography_fonts_subscript",
        "title": "排字、字体替换、上下标与特殊字符",
        "status": "unsupported",
        "publicApi": None,
        "note": "No rich typography, font matching/substitution, superscript/subscript or missing-glyph diagnostics; panel labels are plain escaped text rendered with generic sans-serif only.",
    },
    {
        "id": "K06_pdf_raster_full_scientific_svg_export",
        "title": "PDF/位图导出与完整科学 SVG 输出",
        "status": "unsupported",
        "publicApi": None,
        "note": "No PDF, PNG/JPEG/TIFF rasterization, embedded bitmaps, DPI/resolution export, filters/gradients or full Illustrator-compatible SVG feature set; only deterministic basic SVG text/bytes.",
    },
    {
        "id": "K07_color_management_masks_clipping",
        "title": "色彩配置、透明度、蒙版与裁切",
        "status": "unsupported",
        "publicApi": None,
        "note": "No ICC/CMYK colour management, opacity/blend modes, masks or clipping paths; colours are plain #RRGGBB strings on basic SVG attributes.",
    },
    {
        "id": "K08_adobe_illustrator_ai_native_roundtrip",
        "title": "Adobe Illustrator .ai 原生往返与可编辑性核验",
        "status": "unsupported",
        "publicApi": None,
        "note": "No .ai/.ait/.pdf-compatible native reader/writer or native layer round-trip; native format is not simulated.",
    },
    {
        "id": "illustrator_desktop_native_ai_external",
        "title": "真实 Adobe Illustrator 桌面软件与原生 .ai 文件",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Adobe Illustrator desktop software and native .ai documents were not installed/downloaded/launched/accessed by this card; external verification requires owner-approved isolated environment and separate evidence.",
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
            "K04_paths_anchors_bezier_boolean": "unsupported_capability",
            "K05_typography_fonts_subscript": "unsupported_capability",
            "K06_pdf_raster_full_scientific_svg_export": "unsupported_capability",
            "K07_color_management_masks_clipping": "unsupported_capability",
            "K08_adobe_illustrator_ai_native_roundtrip": "unsupported_capability",
            "illustrator_desktop_native_ai_external": "unverified_external",
        },
    }


def unverified_external_report():
    return {
        "verified": False,
        "profileId": PROFILE_ID,
        "policy": "headless boundary: no Adobe Illustrator/Illustrator desktop or GUI launch; no download/install; no user Illustrator project/font/config read or write; native .ai/.ait/.pdf parsing/writing not implemented",
        "softwareStatement": "Adobe Illustrator desktop software not installed/downloaded/launched by this card; native files, fonts and user data not accessed",
        "nativeFormats": [".ai", ".ait", ".pdf"],
        "features": {
            "desktopReopen": False,
            "nativeAiRoundTrip": False,
            "editableNativeLayers": False,
            "pdfExport": False,
            "rasterExport": False,
            "fontSubstitution": False,
            "cmykColorManagement": False,
            "maskClipping": False,
        },
        "requiredForVerification": "Owner-approved isolated machine with genuine Adobe Illustrator desktop and synthetic native .ai fixtures; never download/install/launch from this card or read user projects.",
        "noLaunchStatement": "This card did not launch, install, download or connect to Adobe Illustrator, any GUI toolkit or any user project/font/config file.",
    }
