"""G05 headless slideshow model: deterministic show navigation, audience-safe
view metadata, presenter-view support helpers and capability/external reports.

Pure Python 3.9 stdlib only (copy); no filesystem, wall clock, randomness, GUI,
Office, network or third-party dependencies.  Session integration lives in
``session.py``.
"""
from __future__ import annotations

import copy

SHOW_VIEWS = ("audience", "presenter")
MAX_TICK_SECONDS = 86400


class ShowError(ValueError):
    """Validation error mapped to a PACT 1.0.0 ErrorResponse by the session."""

    def __init__(self, reason, message=None, details=None,
                 code="validation_failed"):
        self.code = code
        self.reason = reason
        self.details = details if isinstance(details, dict) else {}
        super().__init__(message or reason)


def normalize_show_view(view):
    if not isinstance(view, str) or view not in SHOW_VIEWS:
        raise ShowError("invalid_show_view",
                        "show view must be 'audience' or 'presenter'",
                        {"view": view})
    return view


def normalize_show_tick(seconds):
    if isinstance(seconds, bool) or not isinstance(seconds, int):
        raise ShowError("invalid_show_tick", "tick seconds must be an integer",
                        {"seconds": seconds})
    if seconds < 0 or seconds > MAX_TICK_SECONDS:
        raise ShowError("invalid_show_tick",
                        "tick seconds must be 0..%d" % MAX_TICK_SECONDS,
                        {"seconds": seconds})
    return seconds


G05_PROFILE = {
    "profileId": "powerpoint-show-presenter-g05-headless",
    "label": "G05 PowerPoint 放映、演讲者视图与备注隔离（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-G05",
    "catalogId": "G05",
    "gapCardId": "GAP-EXT-powerpoint-G05-macos-arm64",
    "notRealDesktopAcceptance": True,
}

G05_CAPABILITIES = [
    {
        "id": "g05_start_show_from_selected_or_explicit_slide",
        "title": "从当前选中/活动页或指定页开始放映",
        "status": "supported",
        "publicApi": ["SlidesSession.start_show"],
        "note": "start_show(from_slide_id=None) starts from current selected slide when selection_slide_id is valid, otherwise from first slide, or from an explicit existing slideId; records deterministic showId/origin/start/current/slideOrder/total; empty deck, unknown slide, invalid arg and already-active show return atomic PACT errors.",
    },
    {
        "id": "g05_show_navigation_boundaries",
        "title": "放映导航 next/prev/goto/first/last 与首尾边界",
        "status": "supported",
        "publicApi": ["SlidesSession.show_next", "SlidesSession.show_prev",
                      "SlidesSession.show_goto", "SlidesSession.show_first",
                      "SlidesSession.show_last", "SlidesSession.next_slide",
                      "SlidesSession.prev_slide", "SlidesSession.goto_slide",
                      "SlidesSession.first_slide", "SlidesSession.last_slide"],
        "note": "Navigation follows presentation slide order recorded at start (current order including move_slide between shows); next/prev stay on first/last with noChange=true; goto accepts slideId or 0-based index (exactly one), same target noChange=true, invalid/out-of-range/unknown target PACT errors; navigation never changes presentation content/version/snapshot/undo/selection.",
    },
    {
        "id": "g05_audience_view_strict_notes_isolation",
        "title": "观众视图仅当前页可见内容且严格不含备注",
        "status": "supported",
        "publicApi": ["SlidesSession.get_audience_view",
                      "SlidesSession.audience_view"],
        "note": "Audience payload is built from scratch with current slide public shapes (text/placeholder/geometry/effective G04 style/local overrides/orphan state), page index/total, layout/master/themeId and page size; it never copies slide.notes/notesId/notesText/speakerNotes or next-slide presenter data; all slides' note strings are absent recursively and by substring even in presenter mode.",
    },
    {
        "id": "g05_presenter_view_notes_next_slide_mode",
        "title": "演讲者视图当前页备注、下一页预览与视图切换",
        "status": "supported",
        "publicApi": ["SlidesSession.set_show_view",
                      "SlidesSession.enter_presenter_view",
                      "SlidesSession.enter_audience_view",
                      "SlidesSession.switch_to_presenter",
                      "SlidesSession.get_presenter_view",
                      "SlidesSession.presenter_view",
                      "SlidesSession.get_show_view",
                      "SlidesSession.get_show_state"],
        "note": "Default start mode is audience; set_show_view/enter_presenter_view switches mode to presenter; presenter view (available only in presenter mode) contains current notesText/notesId, current audience-safe slide preview, nextSlide minimal preview (slideId/index/slideNumber/title, null at last slide), origin/start/page/total and deterministic elapsedSeconds; audience view remains note-free in every mode.",
    },
    {
        "id": "g05_exit_restore_origin_repeat_shows",
        "title": "退出回到起始原页、恢复选中态与重复放映",
        "status": "supported",
        "publicApi": ["SlidesSession.exit_show"],
        "note": "exit_show restores originSelection/originSelectionSlideId and reports restored origin slide/index, active=false, mode/view/showId cleared; non-active exit returns show_not_active; repeated start after exit creates new deterministic showId (show1, show2, ...), can start from another origin and preserves presentation/version/snapshot/undo.",
    },
    {
        "id": "g05_transient_snapshot_undo_legacy_g04_compat",
        "title": "放映瞬态、旧快照/G04 兼容与只读编辑保护",
        "status": "supported",
        "publicApi": ["SlidesSession.to_snapshot", "SlidesSession.export_snapshot",
                      "SlidesSession.from_snapshot", "SlidesSession.start_show",
                      "SlidesSession.exit_show"],
        "note": "Show state is transient and never serialized; snapshot/export are byte-identical before/during/after show and legacy 15-key/G04 design shape stays unchanged; reopened snapshot is not showing; audience/presenter read effective G04 themes/layouts/local overrides/page size without mutation; editing, selection changes, undo/redo and chart publish/refresh are rejected with atomic show_active while showing.",
    },
    {
        "id": "g05_logical_single_window_views_no_real_dual_screen",
        "title": "单窗口逻辑观众/演讲者视图，无真实双屏/窗口/渲染",
        "status": "limited_degradation",
        "publicApi": ["SlidesSession.get_audience_view",
                      "SlidesSession.get_presenter_view"],
        "note": "Both views are pure JSON logical structures in one headless session; no real second display, projector, fullscreen window, slide transition animation, pen/laser pointer, presenter console UI, audio/video or rendered typography/layout verification.",
    },
    {
        "id": "g05_deterministic_tick_timer_not_wall_clock",
        "title": "确定性 tick 计时器，不读系统时钟",
        "status": "limited_degradation",
        "publicApi": ["SlidesSession.tick"],
        "note": "Elapsed show time starts at 0 and changes only through explicit integer tick(seconds) calls (0..86400); no wall-clock timing precision, pause/resume semantics, per-slide timing, rehearsed timings or real-time countdown.",
    },
    {
        "id": "g05_real_powerpoint_wps_show_console_dual_screen_native_parts",
        "title": "真实 PowerPoint/WPS 放映控制台、双屏与原生放映设置部件",
        "status": "unsupported",
        "publicApi": [],
        "note": "No real Microsoft PowerPoint/WPS/LibreOffice slideshow launch, presenter console/window, dual-screen/projector output, hardware display control, transitions/animations, annotation tools, annotations persistence or native PPTX slideshow settings/notes-master parts editing in this headless card.",
    },
    {
        "id": "g05_real_powerpoint_wps_show_notes_isolation_parity",
        "title": "真实 PowerPoint/WPS 放映/备注隔离/退出恢复对拍",
        "status": "unverified_external",
        "publicApi": [],
        "note": "Real PowerPoint/WPS slideshow reopen, audience vs presenter display note isolation, presenter next-slide preview and exit restore parity were not verified; no external desktop software was downloaded, installed or launched.",
    },
    {
        "id": "g05_real_gui_dual_screen_visual_acceptance",
        "title": "真实 GUI/双屏/目视验收",
        "status": "unverified_external",
        "publicApi": [],
        "note": "No GUI interaction, dual-monitor/projector visual inspection, rendering/typography acceptance or real operator rehearsal was performed.",
    },
]

G05_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "powerpoint-show-presenter-g05-headless",
    "policy": "headless boundary: no Microsoft PowerPoint/WPS/LibreOffice/GUI/dual-screen launch; no download/install; no real user presentation/config read or write",
    "softwareStatement": "Microsoft PowerPoint, WPS Presentation and LibreOffice Impress desktop software were not downloaded, installed or launched by this card; real slideshow start/navigation, presenter console, audience no-notes isolation, dual-screen output and exit restore parity were not compared",
    "nativeFormats": [".pptx", ".ppsx", ".ppt", ".dps", ".odp"],
    "features": {
        "realPowerPointSlideshowStartNavigationParity": False,
        "realWpsSlideshowStartNavigationParity": False,
        "realPowerPointPresenterConsoleParity": False,
        "realWpsPresenterConsoleParity": False,
        "realAudienceDisplayNoteIsolationParity": False,
        "dualScreenProjectorOutput": False,
        "nativePptxSlideshowSettingsPartsWriteBack": False,
        "visualAcceptance": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine PowerPoint/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to PowerPoint, WPS, LibreOffice, any GUI toolkit, projector driver, display controller, printer driver or any real user presentation/data/config.",
}


def g05_profile_info():
    return copy.deepcopy(G05_PROFILE)


def g05_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in G05_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": g05_profile_info(),
        "capabilities": copy.deepcopy(G05_CAPABILITIES),
        "summary": counts,
        "total": len(G05_CAPABILITIES),
        "unsupportedCodes": {
            "g05_real_powerpoint_wps_show_console_dual_screen_native_parts": "unsupported",
            "g05_real_powerpoint_wps_show_notes_isolation_parity": "unverified_external",
            "g05_real_gui_dual_screen_visual_acceptance": "unverified_external",
        },
        "disclaimer": "G05 supports only internal headless logical slideshow start/navigation, note-free audience view, presenter view with current notes/next preview, deterministic view/tick/exit behavior and transient non-serialized show state; real PowerPoint/WPS slideshow/GUI/dual-screen/rendering/notes-master parity remains unsupported or unverified.",
    }


def g05_unverified_external_report():
    return copy.deepcopy(G05_UNVERIFIED_EXTERNAL)
