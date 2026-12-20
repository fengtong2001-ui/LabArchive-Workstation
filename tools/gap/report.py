"""GAP-01 full-catalog gap registry builder (pure Python 3.9 stdlib).

Reads docs/workstation/catalog.tsv and the curated read-only assessments, verifies
every cited evidence path exists, builds the 104-row x 2-platform matrix, summary,
P0 blocker list, P1/P2 extension cards and external/platform unverified registry.
Never modifies repository evidence or task state.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
from pathlib import Path

from .assessments import ASSESSMENTS
from .envelope import CONTRACT_VERSION, error_response, ok

TASK_ID = "GAP-01"
CATALOG_REL = "docs/workstation/catalog.tsv"
EXPECTED_HEADERS = ["ID", "模块", "参考配置", "优先级", "交付任务", "能力", "操作", "通过条件"]
WEIGHTS = {"P0": 5, "P1": 3, "P2": 1}
PROFILES = ["Excel", "WPS", "Prism", "ImageJ", "Fiji", "Origin", "Word",
            "PowerPoint", "FlowJo", "SPSS", "EndNote", "Zotero", "Illustrator"]
PROFILE_SLUGS = {
    "Excel": "excel", "WPS": "wps", "Prism": "prism", "ImageJ": "imagej",
    "Fiji": "fiji", "Origin": "origin", "Word": "word", "PowerPoint": "powerpoint",
    "FlowJo": "flowjo", "SPSS": "spss", "EndNote": "endnote", "Zotero": "zotero",
    "Illustrator": "illustrator",
}
PLATFORMS = ["macos-arm64", "windows-x64"]
STATUSES = ["passed_within_documented_scope", "partial", "not_implemented",
            "unverified", "blocked"]
PASS_STATUS = "passed_within_documented_scope"
STATUS_VOCABULARY = {
    "passed_within_documented_scope":
        "既有已复核无头/内部范围断言满足 catalog 操作与通过条件；不表示真实桌面软件/GUI 实机通过，外部未验另列。",
    "partial":
        "部分步骤/能力已实现并有内部断言，但缺少关键步骤、仅有限降级或存在未验子条件，计 0。",
    "not_implemented": "操作未实现或显式 unsupported，计 0。",
    "unverified": "需要真实外部软件/平台/GUI 实机等尚未运行的验证，计 0。",
    "blocked": "前置环境/宿主阻塞导致无法验证，计 0。",
}
DISCLAIMER = ("本报告不是对整体还原百分比的宣称，只是当前已验收/未验差距登记；"
              "权重 P0=5、P1=3、P2=1；仅 passed_within_documented_scope 计分，"
              "partial（含有限降级）/not_implemented/unverified/blocked 均计 0；"
              "Windows 当前没有实机验证，全部 Windows 项按 unverified 计 0。")
TASKS_REL = "docs/workstation/tasks.json"
PLAN_REL = "docs/workstation/PLAN.md"

EXTERNAL_SOFTWARE = [
    {"module": "MOD-A", "profiles": ["Excel"], "software": "Microsoft Excel",
     "evidence": ["docs/workstation/evidence/MOD-A/MOD-A-build-01/README.md",
                  "docs/workstation/evidence/MOD-A/MOD-A-build-01/09-final-check.txt"],
     "note": "内部无头表格模型/有限 xlsx 子集；真实 Excel GUI、公式引擎互操作与重开未验。"},
    {"module": "MOD-B", "profiles": ["WPS"],
     "software": "WPS Office 12.1.25205 (文字/表格/演示)",
     "evidence": ["docs/workstation/evidence/MOD-B/MOD-B-build-01/07-external-wps-reopen-unverified.json",
                  "adapters/wps_config/README.md"],
     "note": "配置适配器显式 verified=false；三组件 *.external.reopen 返回 unsupported_capability，未启动 WPS。"},
    {"module": "MOD-C", "profiles": ["Prism"], "software": "GraphPad Prism",
     "evidence": ["docs/workstation/evidence/MOD-C/MOD-C-build-01/README.md",
                  "docs/workstation/evidence/MOD-C/MOD-C-build-01/08-ref01-baseline-compare.txt"],
     "note": "仅内部无头统计模型与独立基准对照；真实 Prism GUI/图形/结果面板与重开未验。"},
    {"module": "MOD-D", "profiles": ["ImageJ"], "software": "ImageJ 1.53 desktop / ImageJ1 1.54p helper",
     "evidence": ["docs/workstation/evidence/MOD-D/MOD-D-build-01/ADR-03-image-engine.md",
                  "docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md"],
     "note": "ImageJ1 1.54p headless helper 已运行；真实 ImageJ.app 1.53 GUI/桌面打开未启动未验。"},
    {"module": "MOD-D", "profiles": ["Fiji"], "software": "Fiji (ImageJ distribution)",
     "evidence": ["docs/workstation/evidence/MOD-D/MOD-D-build-01/README.md",
                  "editors/image/README.md"],
     "note": "Fiji 未安装/未启动；仅内部 fiji 配置档共享 ImageJ1 helper，非 Fiji 应用/插件环境验收。"},
    {"module": "MOD-E", "profiles": ["Origin"], "software": "Origin / OriginPro",
     "evidence": ["docs/workstation/evidence/MOD-E/MOD-E-build-01/07-external-unverified.json",
                  "docs/workstation/evidence/MOD-E/MOD-E-build-01/ADR-08-plots-linear-fit.md"],
     "note": "真实 Origin 桌面/原生 .opj/.opju/导出未验；未下载/安装/启动。"},
    {"module": "MOD-F", "profiles": ["Word"], "software": "Microsoft Word / WPS Writer",
     "evidence": ["docs/workstation/evidence/MOD-F/MOD-F-build-01/README.md",
                  "adapters/doc_formats/README.md"],
     "note": "DOCX 仅内部 OOXML 子集与静态 PNG/文本降级；真实 Word/WPS 重开与复杂域未验。"},
    {"module": "MOD-G", "profiles": ["PowerPoint"], "software": "Microsoft PowerPoint / WPS Presentation",
     "evidence": ["docs/workstation/evidence/MOD-G/MOD-G-build-01/README.md",
                  "adapters/slide_formats/README.md"],
     "note": "PPTX 仅内部 OOXML 子集；真实 PowerPoint/WPS 重开、渲染、放映与动画未验。"},
    {"module": "MOD-H", "profiles": ["FlowJo"], "software": "FlowJo",
     "evidence": ["docs/workstation/evidence/MOD-H/MOD-H-build-01/07-external-unverified.json",
                  "docs/workstation/evidence/MOD-H/MOD-H-build-01/ADR-09-flow-events-workspace.md"],
     "note": "真实 FlowJo 桌面/原生 .wsp/完整 FCS 未验；仅合成 flowjo.workspace.v1 与 FCS 只读子集。"},
    {"module": "MOD-I", "profiles": ["SPSS"], "software": "IBM SPSS Statistics",
     "evidence": ["docs/workstation/evidence/MOD-I/MOD-I-build-01/07-external-unverified.json",
                  "docs/workstation/evidence/MOD-I/MOD-I-build-01/ADR-10-spss-statistics-workspace.md"],
     "note": "真实 SPSS 桌面/SAV/ZSAV/SPV/输出查看器未验；未下载/安装/启动。"},
    {"module": "MOD-J", "profiles": ["EndNote"], "software": "EndNote",
     "evidence": ["docs/workstation/evidence/MOD-J/MOD-J-build-01/07-external-unverified.json",
                  "editors/references/README.md"],
     "note": "真实 EndNote 桌面/原生 .enl/.enlp/.sqlite/Word 插件域/PDF 批注/同步未验。"},
    {"module": "MOD-J", "profiles": ["Zotero"], "software": "Zotero",
     "evidence": ["docs/workstation/evidence/MOD-J/MOD-J-build-01/07-external-unverified.json",
                  "editors/references/README.md"],
     "note": "真实 Zotero 桌面/zotero.sqlite/storage/Word 插件域/PDF 批注/同步未验。"},
    {"module": "MOD-K", "profiles": ["Illustrator"], "software": "Adobe Illustrator",
     "evidence": ["docs/workstation/evidence/MOD-K/MOD-K-build-01/07-external-unverified.json",
                  "editors/vector/README.md"],
     "note": "真实 Illustrator 桌面/原生 .ai/.ait/.pdf/可编辑图层未验；未下载/安装/启动。"},
    {"module": "MIG-01", "profiles": ["LabArchive legacy"],
     "software": "旧版 LabArchive macOS/Windows 桌面应用与真实旧库",
     "evidence": ["docs/workstation/evidence/MIG-01/MIG-01-build-01/ADR-13-legacy-migration.md",
                  "docs/workstation/evidence/MIG-01/MIG-01-build-01/README.md"],
     "note": "仅内部合成 labarchive.legacy.workspace.v1 子集；真实旧版应用、真实用户旧库/原文档/原生入口切换未验。"},
]

GLOBAL_UNVERIFIED_GAPS = [
    {"id": "GAP-PLATFORM-WINDOWS", "scope": "Windows x64 全部 13 配置 / 104 条",
     "status": "unverified",
     "detail": "当前仅 macOS arm64 宿主且不下载/安装 Windows VM；WIN-01（Windows 宿主与实机）为 TODO，全部 Windows 条目按未验计 0，纯标准库跨平台断言不能替代实机证据。",
     "evidence": [TASKS_REL, PLAN_REL, "docs/workstation/evidence/MIG-01/MIG-01-build-01/09-final-check.txt"]},
    {"id": "GAP-UI-GUI-IME", "scope": "全部 13 配置",
     "status": "unverified",
     "detail": "真实 GUI 窗口、菜单/工具栏、系统输入法候选、剪贴板、拖放、焦点/快捷键分发、三档窗口截图与操作录屏均未验；各模块仅无头状态机/模型与合成断言。",
     "evidence": [PLAN_REL, "tests/m1/README.md"]},
    {"id": "GAP-REAL-DESKTOP-REOPEN", "scope": "全部 13 配置",
     "status": "unverified",
     "detail": "真实 Excel/WPS/Prism/ImageJ/Fiji/Origin/Word/PowerPoint/FlowJo/SPSS/EndNote/Zotero/Illustrator 桌面软件重开、渲染、打印/PDF 导出与插件/宏均未验；未启动任何外部桌面软件。",
     "evidence": [PLAN_REL, "docs/workstation/evidence/MIG-01/MIG-01-build-01/README.md"]},
    {"id": "GAP-NATIVE-FORMATS", "scope": "全部 13 配置",
     "status": "unverified",
     "detail": "原生格式保真往返（.xlsx 完整部件、.docx 复杂域/修订、.pptx 母版/动画/媒体、.pzf/.pzfx、.opj/.opju、.wsp、.sav/.zsav/.spv、.enl/.sqlite、.ai/.ait 等）未验/多数显式 unsupported；仅内部有限 OOXML/PNG/JSON/文本子集。",
     "evidence": [PLAN_REL, "docs/workstation/evidence/GAP-01/GAP-01-build-01/00-pre-state.json"]},
    {"id": "GAP-PERF-CONCURRENCY-RECOVERY", "scope": "PLAN 第 27 节 T01–T06 性能与稳定性",
     "status": "unverified",
     "detail": "交互 P95、联动 P95、大文件导入取消、200 次循环项目内存、10 万行/100 MB 规模、跨进程并发、磁盘满/断电/三处终止进程全量性能与稳定性门槛（PLAN 26–30）未验；仅有 T04 子集与模块级故障注入。",
     "evidence": [PLAN_REL, "tests/m1/README.md"]},
]


class GapValidationError(Exception):
    def __init__(self, code, message, reason, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason
        self.details = dict(details or {})


def _err(exc):
    return error_response(exc.code, exc.message, reason=exc.reason,
                          details=exc.details)


def _assert_repo_file(root, rel):
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        raise GapValidationError("invalid_request", "invalid repo-relative evidence path",
                                 "invalid_evidence_path", {"path": str(rel)})
    parts = Path(rel).parts
    if ".." in parts or any(p in ("", ".") for p in parts):
        raise GapValidationError("invalid_request", "evidence path escapes repository",
                                 "invalid_evidence_path", {"path": rel})
    fp = Path(root) / rel
    if not fp.is_file():
        raise GapValidationError("validation_failed",
                                 "cited evidence file does not exist",
                                 "evidence_path_missing", {"path": rel})
    return fp


def _read_catalog(catalog_path, root):
    p = Path(catalog_path)
    if not p.is_absolute():
        p = Path(root) / p
    if not p.is_file():
        raise GapValidationError("invalid_request", "catalog.tsv not found",
                                 "catalog_missing", {"path": str(catalog_path)})
    try:
        raw = p.read_bytes()
        text = raw.decode("utf-8")
    except Exception as exc:
        raise GapValidationError("validation_failed",
                                 "catalog.tsv unreadable: %s" % exc,
                                 "catalog_unreadable", {"path": str(catalog_path)})
    try:
        records = list(csv.reader(text.splitlines(), delimiter="\t"))
    except Exception as exc:
        raise GapValidationError("validation_failed", "catalog.tsv parse error: %s" % exc,
                                 "catalog_parse_error", {})
    if not records or records[0] != EXPECTED_HEADERS:
        raise GapValidationError(
            "validation_failed", "catalog header mismatch",
            "catalog_header_mismatch", {"expected": EXPECTED_HEADERS,
                                        "actual": records[0] if records else None})
    rows = []
    seen = set()
    for idx, rec in enumerate(records[1:], start=2):
        if not rec or all(c == "" for c in rec):
            continue
        if len(rec) != len(EXPECTED_HEADERS):
            raise GapValidationError(
                "validation_failed", "catalog row has wrong column count",
                "catalog_row_invalid", {"line": idx, "columns": len(rec)})
        row = dict(zip(EXPECTED_HEADERS, rec))
        if any(not str(v).strip() for v in row.values()):
            raise GapValidationError("validation_failed", "catalog row has empty field",
                                     "catalog_row_invalid", {"line": idx})
        cid = row["ID"]
        if cid in seen:
            raise GapValidationError("validation_failed", "duplicate catalog ID",
                                     "catalog_duplicate_id", {"id": cid, "line": idx})
        seen.add(cid)
        if row["优先级"] not in WEIGHTS:
            raise GapValidationError("validation_failed", "invalid catalog priority",
                                     "catalog_invalid_priority",
                                     {"id": cid, "priority": row["优先级"]})
        if row["参考配置"] not in PROFILES:
            raise GapValidationError("validation_failed", "unknown catalog profile",
                                     "catalog_unknown_profile",
                                     {"id": cid, "profile": row["参考配置"]})
        if row["模块"] not in list("ABCDEFGHIJK"):
            raise GapValidationError("validation_failed", "unknown catalog module",
                                     "catalog_unknown_module",
                                     {"id": cid, "module": row["模块"]})
        rows.append({
            "catalogId": cid, "module": row["模块"], "profile": row["参考配置"],
            "priority": row["优先级"], "deliveryTask": row["交付任务"],
            "capability": row["能力"], "operation": row["操作"],
            "passCondition": row["通过条件"],
        })
    if len(rows) != 104:
        raise GapValidationError("validation_failed", "catalog must contain 104 rows",
                                 "catalog_row_count_mismatch", {"rows": len(rows)})
    by_profile = {}
    for row in rows:
        by_profile.setdefault(row["profile"], []).append(row)
    if sorted(by_profile) != sorted(PROFILES):
        raise GapValidationError("validation_failed", "catalog profiles mismatch",
                                 "catalog_profile_mismatch",
                                 {"actual": sorted(by_profile), "expected": sorted(PROFILES)})
    for prof in PROFILES:
        rs = by_profile[prof]
        if len(rs) != 8 or [sum(1 for r in rs if r["priority"] == pr) for pr in ("P0", "P1", "P2")] != [3, 3, 2]:
            raise GapValidationError("validation_failed",
                                     "profile rows/priority distribution invalid",
                                     "catalog_profile_mismatch",
                                     {"profile": prof, "rows": len(rs)})
        if len({r["module"] for r in rs}) != 1:
            raise GapValidationError("validation_failed", "profile mixes modules",
                                     "catalog_profile_mismatch", {"profile": prof})
    total_weight = sum(WEIGHTS[r["priority"]] for r in rows)
    if total_weight != 338:
        raise GapValidationError("validation_failed", "catalog total weight mismatch",
                                 "catalog_weight_mismatch", {"totalWeight": total_weight})
    return {
        "rows": rows,
        "profiles": list(PROFILES),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "rowCount": len(rows),
        "weights": dict(WEIGHTS),
        "totalWeight": total_weight,
    }


def _verify_assessments(catalog, root, table):
    ids = {r["catalogId"] for r in catalog["rows"]}
    akeys = set(table)
    if akeys != ids:
        raise GapValidationError(
            "validation_failed", "assessment coverage differs from catalog",
            "assessment_coverage_mismatch",
            {"missing": sorted(ids - akeys), "extra": sorted(akeys - ids)})
    for cid in sorted(ids):
        a = table[cid]
        if a["status"] not in STATUSES:
            raise GapValidationError("validation_failed", "invalid assessment status",
                                     "assessment_invalid_status",
                                     {"catalogId": cid, "status": a["status"]})
        if not isinstance(a["evidence"], list) or not a["evidence"]:
            raise GapValidationError("validation_failed", "assessment has no evidence",
                                     "assessment_missing_evidence", {"catalogId": cid})
        if not str(a.get("gap", "")).strip():
            raise GapValidationError("validation_failed", "assessment has empty gap reason",
                                     "assessment_missing_gap", {"catalogId": cid})
        for rel in a["evidence"]:
            _assert_repo_file(root, rel)
        for key in ("limitations", "unverifiedItems", "dependencies", "extraAcceptance"):
            if not isinstance(a.get(key), list):
                raise GapValidationError("validation_failed", "invalid assessment field " + key,
                                         "assessment_invalid_field",
                                         {"catalogId": cid, "field": key})



def _mac_entry(row, a):
    ev = sorted(set(a["evidence"]))
    passed = a["status"] == PASS_STATUS
    return {
        "platform": "macos-arm64",
        "status": a["status"],
        "countedAsPassed": passed,
        "weight": WEIGHTS[row["priority"]],
        "score": WEIGHTS[row["priority"]] if passed else 0,
        "evidence": ev,
        "gap": a["gap"],
        "limitations": list(a["limitations"]),
        "unverifiedItems": list(a["unverifiedItems"]),
        "dependencies": sorted(set(a["dependencies"])),
    }


def _windows_entry(row, a, root):
    ev = sorted(set(a["evidence"] + [TASKS_REL]))
    for rel in ev:
        _assert_repo_file(root, rel)
    return {
        "platform": "windows-x64",
        "status": "unverified",
        "countedAsPassed": False,
        "weight": WEIGHTS[row["priority"]],
        "score": 0,
        "evidence": ev,
        "gap": ("Windows 实机/宿主未验（WIN-01 TODO）：操作“%s”与通过条件“%s”"
                "未在 Windows x64 上运行；当前仅 macOS arm64 与纯标准库无头断言，"
                "不构成 Windows 通过。" % (row["operation"], row["passCondition"])),
        "limitations": ["无 Windows 实机/宿主运行证据；未下载/安装 Windows VM。"] +
                       list(a["limitations"]),
        "unverifiedItems": ["Windows x64 实机/宿主验证（WIN-01）",
                            "Windows 下操作与通过条件的实际运行证据"] +
                           list(a["unverifiedItems"]),
        "dependencies": sorted(set(a["dependencies"] + ["WIN-01"])),
    }


def _stats(items):
    status_counts = {s: 0 for s in STATUSES}
    status_weights = {s: 0 for s in STATUSES}
    total_weight = 0
    score = 0
    for row, entry in items:
        st = entry["status"]
        status_counts[st] += 1
        status_weights[st] += row["weight"]
        total_weight += row["weight"]
        score += entry["score"]
    passed = status_counts[PASS_STATUS]
    n = len(items)
    p0 = [(r, e) for r, e in items if r["priority"] == "P0"]
    p0_passed = sum(1 for r, e in p0 if e["countedAsPassed"])
    return {
        "rows": n,
        "totalWeight": total_weight,
        "score": score,
        "passedCount": passed,
        "statusCounts": status_counts,
        "statusWeights": status_weights,
        "weightedRatio": round(score / total_weight, 6) if total_weight else 0.0,
        "weightedPercent": round(score / total_weight * 100.0, 4) if total_weight else 0.0,
        "itemPassRatio": round(passed / n, 6) if n else 0.0,
        "itemPassPercent": round(passed / n * 100.0, 4) if n else 0.0,
        "p0Rows": len(p0),
        "p0Passed": p0_passed,
        "p0AllGreen": p0_passed == len(p0),
        "p0Blockers": len(p0) - p0_passed,
    }


def _summary(rows, catalog):
    platforms = {}
    for p in PLATFORMS:
        items = [(r, r["platforms"][p]) for r in rows]
        totals = _stats(items)
        by_profile = {}
        for prof in PROFILES:
            pitems = [(r, e) for r, e in items if r["profile"] == prof]
            st = _stats(pitems)
            st["module"] = pitems[0][0]["module"] if pitems else ""
            by_profile[prof] = st
        by_module = {}
        for mod in list("ABCDEFGHIJK"):
            mitems = [(r, e) for r, e in items if r["module"] == mod]
            if mitems:
                by_module[mod] = _stats(mitems)
        by_priority = {}
        for pr in ("P0", "P1", "P2"):
            pritems = [(r, e) for r, e in items if r["priority"] == pr]
            by_priority[pr] = _stats(pritems)
        platforms[p] = {
            "platform": p,
            "label": {"macos-arm64": "macOS arm64（现有无头宿主）",
                      "windows-x64": "Windows x64（无实机/宿主证据）"}[p],
            "hostStatus": {
                "macos-arm64": "现有 macOS arm64 宿主；仅内部无头断言已复核，真实桌面应用/GUI 未验。",
                "windows-x64": "Windows 实机/宿主未验（WIN-01 TODO）；无 Windows VM 下载/安装，全部项按 unverified 计 0。",
            }[p],
            "totals": totals,
            "byProfile": by_profile,
            "byModule": by_module,
            "byPriority": by_priority,
        }
    by_profile_platform = []
    for prof in PROFILES:
        for p in PLATFORMS:
            st = copy.deepcopy(platforms[p]["byProfile"][prof])
            st.update({"profile": prof, "platform": p})
            by_profile_platform.append(st)
    return {
        "schema": "gap.summary.v1",
        "task": TASK_ID,
        "contractVersion": CONTRACT_VERSION,
        "catalogPath": CATALOG_REL,
        "catalogSha256": catalog["sha256"],
        "disclaimer": DISCLAIMER,
        "weights": dict(WEIGHTS),
        "platformOrder": list(PLATFORMS),
        "profileOrder": list(PROFILES),
        "thresholds": {"weightedPassRatioTarget": 0.95,
                       "itemPassRatioTarget": 0.90,
                       "p0AllGreenRequiredPerPlatform": True},
        "platforms": platforms,
        "byProfilePlatform": by_profile_platform,
    }


def _build_gaps(rows):
    gaps = []
    for row in rows:
        for p in PLATFORMS:
            e = row["platforms"][p]
            if e["countedAsPassed"]:
                continue
            gaps.append({
                "catalogId": row["catalogId"], "profile": row["profile"],
                "module": row["module"], "priority": row["priority"],
                "deliveryTask": row["deliveryTask"], "capability": row["capability"],
                "platform": p, "status": e["status"], "weight": row["weight"],
                "reason": e["gap"], "evidence": list(e["evidence"]),
            })
    p0 = [g for g in gaps if g["priority"] == "P0"]
    p1 = [g for g in gaps if g["priority"] == "P1"]
    p2 = [g for g in gaps if g["priority"] == "P2"]
    by_platform = {}
    for p in PLATFORMS:
        gp = [g for g in gaps if g["platform"] == p]
        by_status = {s: sum(1 for g in gp if g["status"] == s) for s in STATUSES}
        by_platform[p] = {
            "gaps": len(gp),
            "byStatus": by_status,
            "p0Blockers": sum(1 for g in gp if g["priority"] == "P0"),
            "p1Unmet": sum(1 for g in gp if g["priority"] == "P1"),
            "p2Unmet": sum(1 for g in gp if g["priority"] == "P2"),
        }
    return {
        "schema": "gap.gaps.v1",
        "task": TASK_ID,
        "contractVersion": CONTRACT_VERSION,
        "catalogSha256": None,  # filled by caller
        "disclaimer": DISCLAIMER,
        "totalEntries": len(rows) * len(PLATFORMS),
        "passedEntries": sum(1 for r in rows for p in PLATFORMS
                             if r["platforms"][p]["countedAsPassed"]),
        "nonPassedEntries": len(gaps),
        "p0BlockerCounts": {"total": len(p0),
                            "macos-arm64": sum(1 for g in p0 if g["platform"] == "macos-arm64"),
                            "windows-x64": sum(1 for g in p0 if g["platform"] == "windows-x64")},
        "p1UnmetCounts": {"total": len(p1),
                          "macos-arm64": sum(1 for g in p1 if g["platform"] == "macos-arm64"),
                          "windows-x64": sum(1 for g in p1 if g["platform"] == "windows-x64")},
        "p2UnmetCounts": {"total": len(p2),
                          "macos-arm64": sum(1 for g in p2 if g["platform"] == "macos-arm64"),
                          "windows-x64": sum(1 for g in p2 if g["platform"] == "windows-x64")},
        "p0Blockers": p0,
        "byPlatform": by_platform,
        "gaps": gaps,
    }


def _build_cards(rows, table):
    cards = []
    for p in PLATFORMS:
        for prof in PROFILES:
            for row in rows:
                if row["profile"] != prof:
                    continue
                e = row["platforms"][p]
                if row["priority"] not in ("P1", "P2") or e["countedAsPassed"]:
                    continue
                a = table[row["catalogId"]]
                slug = PROFILE_SLUGS[prof]
                card_id = "GAP-EXT-%s-%s-%s" % (slug, row["catalogId"], p)
                rec = [
                    "通过条件：%s" % row["passCondition"],
                    "覆盖操作：%s" % row["operation"],
                ]
                if a["extraAcceptance"]:
                    rec.extend(a["extraAcceptance"])
                else:
                    if e["status"] == "partial":
                        rec.append("补齐差距说明中的缺失/有限降级部分，并为每条操作/边界补充独立断言，未补齐前不计通过。")
                    elif e["status"] == "not_implemented":
                        rec.append("实现该操作及通过条件，覆盖正常路径、边界与显式错误信封，并保留既有回归。")
                    else:
                        rec.append("在批准的隔离环境完成真实外部软件/实机验证并留存可复核证据，未验前不计通过。")
                if p == "windows-x64":
                    rec.append("在真实 Windows x64 实机/宿主（WIN-01）复跑同一断言并附 Windows 证据；不得以 macOS 或纯标准库结果代替。")
                deps = sorted(set(e["dependencies"] + [row["deliveryTask"]] +
                                  (["WIN-01"] if p == "windows-x64" else [])))
                cards.append({
                    "cardId": card_id,
                    "catalogId": row["catalogId"],
                    "profile": prof,
                    "targetProduct": prof,
                    "targetPlatform": p,
                    "module": row["module"],
                    "priority": row["priority"],
                    "weight": row["weight"],
                    "deliveryTask": row["deliveryTask"],
                    "capability": row["capability"],
                    "operation": row["operation"],
                    "passCondition": row["passCondition"],
                    "currentStatus": e["status"],
                    "currentEvidence": list(e["evidence"]),
                    "gapReason": e["gap"],
                    "limitations": list(e["limitations"]),
                    "dependencies": deps,
                    "recommendedAcceptance": rec,
                    "unverifiedItems": list(e["unverifiedItems"]),
                })
    return {
        "schema": "gap.p1p2-extension-cards.v1",
        "task": TASK_ID,
        "contractVersion": CONTRACT_VERSION,
        "disclaimer": "P1/P2 独立扩展子卡仅写入证据，不修改 tasks.json 的 34 项任务/依赖/状态/看板；是否立卡由主人/肥鱼决定。",
        "counts": {
            "total": len(cards),
            "macos-arm64": sum(1 for c in cards if c["targetPlatform"] == "macos-arm64"),
            "windows-x64": sum(1 for c in cards if c["targetPlatform"] == "windows-x64"),
            "P1": sum(1 for c in cards if c["priority"] == "P1"),
            "P2": sum(1 for c in cards if c["priority"] == "P2"),
        },
        "cards": cards,
    }


def _build_external(rows, summary, root):
    software = []
    for item in EXTERNAL_SOFTWARE:
        ev = sorted(set(item["evidence"]))
        for rel in ev:
            _assert_repo_file(root, rel)
        software.append({
            "module": item["module"], "profiles": list(item["profiles"]),
            "software": item["software"], "verificationStatus": "unverified",
            "verified": False, "evidence": ev, "note": item["note"],
            "requiredForVerification":
                "主人批准的隔离桌面窗口/独立机器与合成沙盒副本；不得访问真实用户库/工程/配置。",
        })
    covered = sorted({prof for item in software for prof in item["profiles"]})
    expected = sorted(PROFILES)
    missing = [p for p in expected if p not in covered]
    if missing:
        raise GapValidationError("validation_failed",
                                 "external registry does not cover all profiles",
                                 "external_coverage_mismatch", {"missing": missing})
    for g in GLOBAL_UNVERIFIED_GAPS:
        for rel in g["evidence"]:
            _assert_repo_file(root, rel)
    mac = summary["platforms"]["macos-arm64"]["totals"]
    win = summary["platforms"]["windows-x64"]["totals"]
    return {
        "schema": "gap.external-platform.v1",
        "task": TASK_ID,
        "contractVersion": CONTRACT_VERSION,
        "disclaimer": ("外部桌面软件与平台实机未验均计入分母计 0；本卡未下载/安装/启动任何 GUI/Office/"
                       "外部桌面程序，未读取/写入真实用户数据/库/工程/配置。"),
        "platforms": {
            "macos-arm64": {
                "realMachineEvidence": "现有 macOS arm64 宿主上运行无头/纯标准库断言；真实桌面软件/GUI 未启动未验。",
                "rows": mac["rows"], "weight": mac["totalWeight"],
                "passedCount": mac["passedCount"], "score": mac["score"],
                "statusCounts": copy.deepcopy(mac["statusCounts"]),
                "externalDesktopUnverified": True,
            },
            "windows-x64": {
                "realMachineEvidence": "无 Windows 实机/宿主；WIN-01 TODO；不下载/安装 Windows VM。",
                "rows": win["rows"], "weight": win["totalWeight"],
                "passedCount": 0, "score": 0,
                "statusCounts": copy.deepcopy(win["statusCounts"]),
                "allRowsUnverified": True,
                "winTaskState": "TODO",
                "blockers": ["WIN-01 Windows 宿主与实机 TODO",
                             "当前环境仅 macOS arm64，无 Windows 实机",
                             "不下载/安装 Windows VM 或外部依赖"],
                "evidence": [TASKS_REL, PLAN_REL],
            },
        },
        "externalSoftware": software,
        "globalUnverifiedGaps": copy.deepcopy(GLOBAL_UNVERIFIED_GAPS),
    }


def _render_summary_md(summary):
    lines = [
        "# GAP-01 全模块差距登记——按参考配置与平台汇总（04-summary-by-profile-platform）",
        "",
        "> " + summary["disclaimer"],
        "",
        "权重：P0=5、P1=3、P2=1；仅 `passed_within_documented_scope` 计分；"
        "`partial`（含 limited_degradation）/`not_implemented`/`unverified`/`blocked` 均计 0。",
        "",
        "## 平台总览",
        "",
        "| 平台 | 条目 | 总权重 | 得分 | 加权得分% | 未加权通过% | 通过 | partial | not_implemented | unverified | blocked | P0 通过 | P0 全绿 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for p in PLATFORMS:
        t = summary["platforms"][p]["totals"]
        sc = t["statusCounts"]
        lines.append("| %s | %d | %d | %d | %.4f%% | %.4f%% | %d | %d | %d | %d | %d | %d/%d | %s |" % (
            p, t["rows"], t["totalWeight"], t["score"], t["weightedPercent"],
            t["itemPassPercent"], sc["passed_within_documented_scope"], sc["partial"],
            sc["not_implemented"], sc["unverified"], sc["blocked"],
            t["p0Passed"], t["p0Rows"], "是" if t["p0AllGreen"] else "否"))
    lines += ["", "## 按参考配置 × 平台", "",
              "| 平台 | 配置 | 模块 | 条目 | 总权重 | 得分 | 加权得分% | 通过 | 部分 | 未实现 | 未验 | P0 通过 |",
              "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for rec in summary["byProfilePlatform"]:
        sc = rec["statusCounts"]
        lines.append("| %s | %s | %s | %d | %d | %d | %.4f%% | %d | %d | %d | %d | %d/%d |" % (
            rec["platform"], rec["profile"], rec["module"], rec["rows"],
            rec["totalWeight"], rec["score"], rec["weightedPercent"],
            sc["passed_within_documented_scope"], sc["partial"],
            sc["not_implemented"], sc["unverified"], rec["p0Passed"], rec["p0Rows"]))
    lines += ["", "## 按模块汇总（各平台）", "",
              "| 平台 | 模块 | 条目 | 总权重 | 得分 | 加权得分% | 通过 | 部分 | 未实现 | 未验 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for p in PLATFORMS:
        for mod, st in summary["platforms"][p]["byModule"].items():
            sc = st["statusCounts"]
            lines.append("| %s | %s | %d | %d | %d | %.4f%% | %d | %d | %d | %d |" % (
                p, mod, st["rows"], st["totalWeight"], st["score"], st["weightedPercent"],
                sc["passed_within_documented_scope"], sc["partial"],
                sc["not_implemented"], sc["unverified"]))
    lines += ["", "## 按优先级汇总（各平台）", "",
              "| 平台 | 优先级 | 条目 | 总权重 | 得分 | 加权得分% | 通过 | 部分 | 未实现 | 未验 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for p in PLATFORMS:
        for pr, st in summary["platforms"][p]["byPriority"].items():
            sc = st["statusCounts"]
            lines.append("| %s | %s | %d | %d | %d | %.4f%% | %d | %d | %d | %d |" % (
                p, pr, st["rows"], st["totalWeight"], st["score"], st["weightedPercent"],
                sc["passed_within_documented_scope"], sc["partial"],
                sc["not_implemented"], sc["unverified"]))
    lines += [
        "", "## 口径与阈值",
        "- 目标门槛：加权通过率 ≥95%、条目通过率 ≥90%、每个产品/平台 P0 100% 全绿；当前 macOS arm64 与 Windows x64 均未达到任一门槛。",
        "- `passed_within_documented_scope` 仅指既有已复核的无头/内部范围断言满足该行操作与通过条件；真实桌面软件、GUI、输入法、录屏、原生格式与 Windows 实机未验均单列在 07 登记，不冒充通过。",
        "- 有限降级/部分实现（`partial`）、未实现（`not_implemented`）、未验（`unverified`）均计 0；Windows 当前无实机证据，104 条全部 `unverified` 计 0。",
        "",
    ]
    return "\n".join(lines)


def _render_gaps_md(gaps):
    lines = [
        "# GAP-01 全量差距与 P0 阻断清单（05-gaps-and-p0-blockers）",
        "",
        "> " + gaps["disclaimer"],
        "",
        "- 总平台条目：%d（104 条 catalog × 2 平台）；已计通过：%d；未通过/未验差距：%d。" % (
            gaps["totalEntries"], gaps["passedEntries"], gaps["nonPassedEntries"]),
        "- P0 阻断条目：%d（macOS arm64 %d、Windows x64 %d）；P1 未达标：%d（macOS %d / Windows %d）；P2 未达标：%d（macOS %d / Windows %d）。" % (
            gaps["p0BlockerCounts"]["total"], gaps["p0BlockerCounts"]["macos-arm64"],
            gaps["p0BlockerCounts"]["windows-x64"],
            gaps["p1UnmetCounts"]["total"], gaps["p1UnmetCounts"]["macos-arm64"],
            gaps["p1UnmetCounts"]["windows-x64"],
            gaps["p2UnmetCounts"]["total"], gaps["p2UnmetCounts"]["macos-arm64"],
            gaps["p2UnmetCounts"]["windows-x64"]),
        "- P1/P2 独立扩展子卡：%d 张（见 06-p1p2-extension-cards.json/.md）。" % (
            gaps["p1UnmetCounts"]["total"] + gaps["p2UnmetCounts"]["total"]),
        "",
        "## P0 阻断清单（阻断发布范围；按平台）",
        "",
        "### macOS arm64（%d 项未达标）" % gaps["p0BlockerCounts"]["macos-arm64"],
        "",
        "| Catalog ID | 配置 | 模块 | 状态 | 差距/限制 |", "|---|---|---|---|---|",
    ]
    for g in gaps["p0Blockers"]:
        if g["platform"] == "macos-arm64":
            lines.append("| %s | %s | %s | %s | %s |" % (
                g["catalogId"], g["profile"], g["module"], g["status"],
                g["reason"].replace("|", "/")))
    lines += ["", "### Windows x64（%d 项全部未验）" % gaps["p0BlockerCounts"]["windows-x64"], "",
              "| Catalog ID | 配置 | 模块 | 状态 | 原因 |", "|---|---|---|---|---|"]
    for g in gaps["p0Blockers"]:
        if g["platform"] == "windows-x64":
            lines.append("| %s | %s | %s | %s | Windows 实机/宿主未验（WIN-01 TODO），不计通过。 |" % (
                g["catalogId"], g["profile"], g["module"], g["status"]))
    lines += ["", "## 全量差距按平台/状态分布", "",
              "| 平台 | 差距总数 | partial | not_implemented | unverified | P0 阻断 | P1 未达标 | P2 未达标 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for p in PLATFORMS:
        s = gaps["byPlatform"][p]
        lines.append("| %s | %d | %d | %d | %d | %d | %d | %d |" % (
            p, s["gaps"], s["byStatus"]["partial"], s["byStatus"]["not_implemented"],
            s["byStatus"]["unverified"], s["p0Blockers"], s["p1Unmet"], s["p2Unmet"]))
    lines += ["", "## 说明",
              "- P0 阻断以 catalog 的 P0（39 条 × 2 平台 = 78 项）中未达到 `passed_within_documented_scope` 者为准；"
              "即使内部模块任务卡已 DONE，有限降级/未验子条件（如 B02/B03 有限降级、C02 Welch CI 无独立基准、"
              "Fiji 仅内部配置档、J02 CitationPort 有限降级）以及全部 Windows 未验仍列为阻断差距。",
              "- P1/P2 逐项差距与独立子卡见 03 矩阵与 06 子卡；本文件不修改 tasks.json。", ""]
    return "\n".join(lines)


def _render_cards_md(cards_obj):
    cards = cards_obj["cards"]
    lines = [
        "# GAP-01 P1/P2 独立扩展子卡（06-p1p2-extension-cards）",
        "",
        "> " + cards_obj["disclaimer"],
        "",
        "总数：%d（macOS arm64 %d、Windows x64 %d；P1 %d、P2 %d）。每张子卡对应一条未达标 P1/P2 能力在某平台的独立任务，"
        "稳定 ID 格式 `GAP-EXT-<profileSlug>-<catalogId>-<platform>`。" % (
            cards_obj["counts"]["total"], cards_obj["counts"]["macos-arm64"],
            cards_obj["counts"]["windows-x64"], cards_obj["counts"]["P1"],
            cards_obj["counts"]["P2"]),
        "",
    ]
    for p in PLATFORMS:
        pc = [c for c in cards if c["targetPlatform"] == p]
        lines += ["## 平台：%s（%d 张）" % (p, len(pc)), ""]
        for prof in PROFILES:
            prc = [c for c in pc if c["profile"] == prof]
            if not prc:
                continue
            lines += ["### %s（%d 张）" % (prof, len(prc)), ""]
            for c in prc:
                lines += [
                    "#### %s" % c["cardId"],
                    "- 对应 catalog：`%s`（%s，%s，模块 %s，交付任务 %s，权重 %d）" % (
                        c["catalogId"], c["profile"], c["priority"], c["module"],
                        c["deliveryTask"], c["weight"]),
                    "- 当前状态：`%s`" % c["currentStatus"],
                    "- 能力/操作/通过条件：%s｜%s｜%s" % (
                        c["capability"], c["operation"], c["passCondition"]),
                    "- 当前证据：%s" % "、".join("`%s`" % x for x in c["currentEvidence"]),
                    "- 差距原因：%s" % c["gapReason"],
                    "- 依赖/前置：%s" % "、".join(c["dependencies"]),
                    "- 建议验收标准：%s" % "；".join(c["recommendedAcceptance"]),
                    "- 未验项：%s" % "；".join(c["unverifiedItems"]),
                    "",
                ]
    return "\n".join(lines)


def _render_external_md(ext):
    lines = [
        "# GAP-01 外部未验与平台差距登记（07-external-unverified-and-platforms）",
        "",
        "> " + ext["disclaimer"],
        "",
        "## 平台差距",
        "",
        "| 平台 | 实机/宿主证据 | 条目 | 总权重 | 通过 | 得分 | 状态分布 |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for p in PLATFORMS:
        x = ext["platforms"][p]
        sc = x["statusCounts"]
        lines.append("| %s | %s | %d | %d | %d | %d | %s |" % (
            p, x["realMachineEvidence"], x["rows"], x["weight"], x["passedCount"],
            x["score"], ", ".join("%s=%d" % (k, v) for k, v in sc.items() if v)))
    w = ext["platforms"]["windows-x64"]
    lines += ["", "Windows 阻塞/前置：", ""]
    for b in w["blockers"]:
        lines.append("- " + b)
    lines += ["- Win 任务状态：%s；证据：%s" % (
        w["winTaskState"], "、".join("`%s`" % x for x in w["evidence"])),
        "", "## 外部桌面软件未验（全部 verified=false）", "",
        "| 模块 | 配置 | 外部软件/环境 | 状态 | 说明与所需验证条件 | 证据 |",
        "|---|---|---|---|---|---|"]
    for s in ext["externalSoftware"]:
        lines.append("| %s | %s | %s | %s | %s（%s） | %s |" % (
            s["module"], "、".join(s["profiles"]), s["software"],
            s["verificationStatus"], s["note"], s["requiredForVerification"],
            "、".join("`%s`" % e for e in s["evidence"])))
    lines += ["", "## 全局未验/发布门槛差距", "",
              "| ID | 范围 | 状态 | 说明 | 证据 |", "|---|---|---|---|---|"]
    for g in ext["globalUnverifiedGaps"]:
        lines.append("| %s | %s | %s | %s | %s |" % (
            g["id"], g["scope"], g["status"], g["detail"],
            "、".join("`%s`" % e for e in g["evidence"])))
    lines += ["", "- 本卡未下载/安装任何依赖或外部桌面软件，未启动 GUI/Office/专业软件，未读取真实用户数据/库/工程/配置，未提交/推送。", ""]
    return "\n".join(lines)


def build_gap_report(root=None, catalog_path=None, assessments=None):
    """Build all GAP-01 report objects; returns ok(report=...) or ErrorResponse."""
    table = ASSESSMENTS if assessments is None else assessments
    if root is None:
        root = Path(__file__).resolve().parents[2]
    root = Path(root).resolve()
    if not root.is_dir():
        return error_response("invalid_request", "repository root is not a directory",
                              reason="invalid_repo_root", details={"root": str(root)})
    if catalog_path is None:
        catalog_path = root / CATALOG_REL
    try:
        catalog = _read_catalog(catalog_path, root)
        _verify_assessments(catalog, root, table)
        for rel in (TASKS_REL, PLAN_REL):
            _assert_repo_file(root, rel)
        rows = []
        for crow in catalog["rows"]:
            a = table[crow["catalogId"]]
            row = dict(crow)
            row["weight"] = WEIGHTS[crow["priority"]]
            row["platforms"] = {
                "macos-arm64": _mac_entry(crow, a),
                "windows-x64": _windows_entry(crow, a, root),
            }
            rows.append(row)
        matrix = {
            "schema": "gap.matrix.v1",
            "task": TASK_ID,
            "contractVersion": CONTRACT_VERSION,
            "catalogPath": CATALOG_REL,
            "catalogSha256": catalog["sha256"],
            "weights": dict(WEIGHTS),
            "platformOrder": list(PLATFORMS),
            "profileOrder": list(PROFILES),
            "fieldMapping": {
                "catalogId": "ID", "module": "模块", "profile": "参考配置",
                "priority": "优先级", "deliveryTask": "交付任务",
                "capability": "能力", "operation": "操作", "passCondition": "通过条件",
            },
            "statusVocabulary": dict(STATUS_VOCABULARY),
            "counts": {"rows": len(rows), "platformEntries": len(rows) * len(PLATFORMS)},
            "rows": rows,
        }
        summary = _summary(rows, catalog)
        gaps = _build_gaps(rows)
        gaps["catalogSha256"] = catalog["sha256"]
        cards = _build_cards(rows, table)
        ext = _build_external(rows, summary, root)
        report = {
            "matrix": matrix,
            "summary": summary,
            "gaps": gaps,
            "cards": cards,
            "externalPlatform": ext,
        }
        return ok(report=report, catalogSha256=catalog["sha256"])
    except GapValidationError as exc:
        return _err(exc)


def _dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def write_outputs(report, out_dir):
    """Write deterministic 03-07 JSON/Markdown artifacts to out_dir."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "03-gap-matrix.json": _dump_json(report["matrix"]),
        "04-summary-by-profile-platform.json": _dump_json(report["summary"]),
        "04-summary-by-profile-platform.md": _render_summary_md(report["summary"]),
        "05-gaps-and-p0-blockers.json": _dump_json(report["gaps"]),
        "05-gaps-and-p0-blockers.md": _render_gaps_md(report["gaps"]),
        "06-p1p2-extension-cards.json": _dump_json(report["cards"]),
        "06-p1p2-extension-cards.md": _render_cards_md(report["cards"]),
        "07-external-unverified-and-platforms.json": _dump_json(report["externalPlatform"]),
        "07-external-unverified-and-platforms.md": _render_external_md(report["externalPlatform"]),
    }
    for name, content in files.items():
        (out / name).write_text(content, encoding="utf-8")
    return ok(files=sorted(files), outDirName=out.name)


def generate_files(root=None, catalog_path=None, out_dir=None):
    """Convenience CLI helper: build + write; returns ok or ErrorResponse."""
    res = build_gap_report(root=root, catalog_path=catalog_path)
    if not res.get("ok"):
        return res
    if out_dir is None:
        return error_response("invalid_request", "out_dir is required",
                              reason="out_dir_required")
    summary = res["report"]["summary"]
    mac = summary["platforms"]["macos-arm64"]["totals"]
    win = summary["platforms"]["windows-x64"]["totals"]
    files = write_outputs(res["report"], out_dir)
    return ok(files=files["files"],
              macosScore=mac["score"], macosWeight=mac["totalWeight"],
              windowsScore=win["score"], windowsWeight=win["totalWeight"],
              p0Blockers=res["report"]["gaps"]["p0BlockerCounts"]["total"],
              extensionCards=res["report"]["cards"]["counts"]["total"],
              catalogSha256=res["catalogSha256"])
