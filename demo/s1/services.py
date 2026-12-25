"""Integration-side resilience wrappers: worker fault containment and recovery hints.

The underlying editors are not modified.  This composition layer catches worker failures
at the injected stats port boundary and maps them to frozen PACT ErrorResponse envelopes
with recoverable actions, while other panes/sessions keep working.
"""
from __future__ import annotations

from shell.errors import error_response
from workers.stats import StatsEngine


class ResilientStatsEngine:
    """Stats worker port wrapper that converts crashes/missing deps into PACT errors."""

    def __init__(self, delegate=None):
        self.delegate = delegate if delegate is not None else StatsEngine()
        self.fail_mode = None
        self.calls = 0

    def fail_next(self, mode="exception"):
        self.fail_mode = mode

    def clear_failure(self):
        self.fail_mode = None

    def analyze(self, request):
        self.calls += 1
        trace = "demo-stats-%04d" % self.calls
        if self.fail_mode == "exception":
            try:
                raise RuntimeError("injected stats worker crash")
            except RuntimeError as exc:
                return error_response(
                    "internal_error", "stats worker crashed; previous result is not current",
                    reason="engine_exception",
                    details={"engine": "workers.stats", "exception": type(exc).__name__,
                             "recoverableState": "draft preserved"},
                    recoverable=True, actions=["retry"], trace_id=trace)
        if self.fail_mode == "missing_dependency":
            try:
                raise ImportError("stats backend module unavailable")
            except ImportError as exc:
                return error_response(
                    "internal_error", "stats worker dependency is unavailable",
                    reason="missing_dependency",
                    details={"dependency": "stats-backend", "exception": type(exc).__name__,
                             "recoverableState": "draft preserved"},
                    recoverable=True, actions=["retry"], trace_id=trace)
        try:
            return self.delegate.analyze(request)
        except Exception as exc:  # unexpected delegate failure is contained here
            return error_response(
                "internal_error", "stats worker raised an unexpected exception",
                reason="engine_exception",
                details={"engine": "workers.stats", "exception": type(exc).__name__},
                recoverable=True, actions=["retry"], trace_id=trace)


def recovery_hint(response) -> dict:
    """Translate a PACT error into a short user-facing recovery hint and actions."""
    err = (response or {}).get("error") or {}
    code = err.get("code") or "unknown"
    reason = err.get("reason") or (err.get("details") or {}).get("reason") or code
    actions = list(err.get("actions") or ["none"])
    hints = {
        "engine_exception": "分析引擎异常，其他窗格仍可编辑；修复后重试分析（retry）。",
        "missing_dependency": "分析依赖缺失，其他窗格仍可编辑；恢复依赖后重试（retry）。",
        "target_not_writable": "目标是只读文件，草稿与其他窗格保留；可另存为副本或修正权限（saveAs）。",
        "directory_not_writable": "目标目录只读，草稿与其他窗格保留；请另存为到可写目录或修正目录权限。",
        "external_modified": "目标已被外部修改；请对比后重载或另存（compare/reload/saveAs）。",
        "stale_fingerprint": "目标指纹已变化；已停止覆盖，请对比、重载或另存（compare/reload/saveAs）。",
        "cycle_detected": "链接会形成循环，已拒绝且未改任何状态；请移除环上的引用（reselect）。",
        "column_deleted": "引用的列/范围已失效；需显式重新选择，不会自动重连（reselect）。",
    }
    if code == "permission_denied" and reason in hints:
        hint = hints[reason]
    elif code == "fingerprint_mismatch" and reason in hints:
        hint = hints[reason]
    elif code == "cycle_detected":
        hint = hints["cycle_detected"]
    elif code == "ref_invalidated" and reason in hints:
        hint = hints[reason]
    elif reason in hints:
        hint = hints[reason]
    elif code in ("fingerprint_mismatch", "version_conflict", "commit_conflict"):
        hint = "检测到版本或外部修改冲突；未覆盖目标，可对比、重载或另存（compare/reload/saveAs）。"
    elif code in ("internal_error", "run_cancelled", "timeout", "resource_exhausted"):
        hint = "操作未完成且未发布当前结果；请重试（retry）。"
    else:
        hint = "操作被拒绝；请查看错误码与详情后重新选择或重载。"
    return {"code": code, "reason": reason, "recoverable": bool(err.get("recoverable")),
            "actions": actions, "hint": hint}
