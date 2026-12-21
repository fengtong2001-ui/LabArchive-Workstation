#!/usr/bin/env python3
"""Offline JSON Lines RPC composition root for the macOS workbench.

The process owns one project/session graph.  It receives no shell commands from the
web view, never evaluates project files, and confines project file access to the
directory explicitly selected by the native host.
"""
from __future__ import annotations

import array
import base64
import copy
import hashlib
import io
import struct
import json
import os
import re
import secrets
import sys
import math
import shutil
import subprocess
import tempfile
import time
import traceback
from pathlib import Path

try:
    import numpy as _np
    from PIL import Image as _PILImage
    _PIL_BILINEAR = getattr(_PILImage, "Resampling", _PILImage).BILINEAR
    _FAST_IMG_OK = True
except ImportError:
    _np = None
    _PILImage = None
    _PIL_BILINEAR = None
    _FAST_IMG_OK = False

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.doc_formats.docx_subset import read_docx
from adapters.doc_formats import serialize_snapshot as export_docx
from adapters.grid_formats import serialize_snapshot as export_xlsx
from adapters.grid_formats.xlsx_subset import read_snapshot as read_xlsx, serialize_snapshot as write_xlsx
from adapters.imagej.engine import ImageJEngine
from core.links import LinkEngine
from runtime.export_assets import save_export_asset
from core.project import ProjectStore
from editors.document import DocumentSession
from editors.grid.batch import BatchGridSession as GridSession
from editors.prism import ColumnTable, PrismSession
from editors.prism.anova import compare_means as prism_compare_means
from editors.prism.anova import one_way_anova as prism_one_way_anova
from editors.references.citation_port import CitationPort
from editors.references.session import ReferenceSession
from hosts.fileio import FileTransactionManager
from workers.stats import StatsEngine
from runtime.image_channels import (ImageConversionError, dispose_prepared, prepare_image,
                                    prepare_image_8bit, threshold_crop_png, _png_gray,
                                    _decode_png, _channel_pixels)
from runtime.gel_profile import (analyze_pixels, detect_wb_crop_roi, equal_lane_boundaries,
                                 infer_roi_polarity, safe_relative_ratio)
from runtime.wb_box_quant import (decode_gray_native, detect_uniform_boxes, native_profile,
                                  measure_box_with_ring, _estimate_tilt_deg,
                                  _vertical_track_and_fwhm,
                                  rotate_native_bilinear, rotate_native_quarter_turns,
                                  write_native_gray_png)
from runtime.wb_pairing import (find_existing_blot_protein_rows, infer_protein_from_filename,
                                next_blot_id, pair_normalize_wb, summarize_wb_blots)


ALLOWED_SUFFIXES = {".xlsx", ".docx", ".png", ".tif", ".tiff", ".jpg", ".jpeg",
                   ".ris", ".bib", ".pdf"}
WORKSPACE_DIR = ".labarchive_workstation"
MEASUREMENT_HEADERS = {
    "F1": "实验模式", "G1": "组别", "H1": "样本/视野", "I1": "时间点",
    "J1": "通道", "K1": "ROI类型", "L1": "面积(px²)", "M1": "面积(μm²)",
    "N1": "背景均值", "O1": "扣背景IntDen", "P1": "内参值", "Q1": "内参比值",
    "R1": "阳性面积占比(%)", "S1": "细胞数", "T1": "单位", "U1": "纳入统计",
    "V1": "主指标", "W1": "主指标值", "X1": "原图SHA-256", "Y1": "ImageJ方法",
    "Z1": "愈合率(%)", "AA1": "基准面积(px²)", "AB1": "阈值范围",
    "AC1": "旋转角度(°)", "AD1": "波峰极性", "AE1": "峰左边界(px)",
    "AF1": "峰右边界(px)", "AG1": "峰净面积(AUC)", "AH1": "峰总面积",
    "AI1": "峰值高度", "AJ1": "峰面积占比(%)", "AK1": "相对基准峰",
    "AL1": "局部基线起点", "AM1": "局部基线终点", "AN1": "主轴方向", "AO1": "条带名称",
    "AP1": "泳道号", "AQ1": "条带角色", "AR1": "蛋白名称", "AS1": "膜组名称",
}
MEASUREMENT_FIELDS = {"mode": "F", "group": "G", "sample": "H", "timepoint": "I",
                      "channel": "J", "roiType": "K", "areaPx": "L", "areaUm2": "M",
                      "backgroundMean": "N", "netIntDen": "O", "referenceValue": "P",
                      "ratio": "Q", "positiveAreaPct": "R", "cellCount": "S", "unit": "T",
                      "included": "U", "primaryMetric": "V", "primaryValue": "W",
                      "originalSha256": "X", "method": "Y", "healingRatePct": "Z",
                      "baselineAreaPx": "AA", "thresholdRange": "AB"}
MEASUREMENT_FIELDS.update({"rotationDeg": "AC", "peakPolarity": "AD", "peakLeft": "AE",
                           "peakRight": "AF", "peakAUC": "AG", "peakTotalArea": "AH",
                           "peakHeight": "AI", "peakAreaPct": "AJ", "relativePeakRatio": "AK",
                           "peakBaselineStart": "AL", "peakBaselineEnd": "AM", "profileAxis": "AN", "label": "AO",
                           "laneIndex": "AP", "proteinRole": "AQ", "proteinName": "AR", "blotId": "AS"})


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json_safe(value):
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class RuntimeErrorResponse(Exception):
    def __init__(self, code, message, reason=None, details=None, recoverable=False,
                 actions=None):
        super().__init__(message)
        self.payload = {"code": code, "message": message, "reason": reason or code,
                        "details": details or {}, "recoverable": bool(recoverable),
                        "actions": actions or ["none"]}


class MacRuntime:
    def __init__(self):
        self.project_root = None
        self.project_id = None
        self.project_path = None
        self.fileio = None
        self.project_store = None
        self.store_sessions = {}
        self.files = []
        self.file_errors = {}
        self.file_bytes = {}
        self.file_fingerprints = {}
        self.grid_sessions = {}
        self.grid_rel_by_role = {}
        self.active_grid_role = "experiment"
        self._rotation_base = None
        self.image_engine = None
        self.image = None
        self.image_rel = None
        self.image_preview = None
        self.image_profile = "imagej-classic"
        self.image_channel = "gray"
        self.image_source_sha256 = None
        self.image_conversion = None
        self.image_precision_limit = None
        self.image_conversion_temp = None
        self.image_rotation_temp = None
        self.image_quant_path = None
        self.image_rotation_deg = 0.0
        self.image_rotation_normalized_deg = 0.0
        self.image_pad_color = "FFFFFF"
        self.image_profile_result = None
        self.image_profile_source = None
        self.image_profile_sequence = 0
        self.wb_slots = {}
        self.wb_notebook_state = None
        self.workspace_warnings = []
        self.image_batch_undo_rows = []
        self.image_threshold_result = None
        self.transwell_particles = []
        self.transwell_manual = []
        self.quant_mode = "wb"
        self.gray_rel = None
        self.prism = None
        self.workbench = None
        self.analysis_result = None
        self.stats_source = "workbook"
        self.stats_mode = None
        self.stats_metric = None
        self.stats_timepoint = None
        self.stats_channel = None
        self.stats_groups = []
        self.stats_svg = None
        self.stats_error = None
        self.document = None
        self.document_rel = None
        self.document_parts = {}
        self.document_source_hash = None
        self.document_draft_hash = None
        self.document_dynamic_field = None
        self.document_frozen_field = None
        self.document_intro = None
        self.document_bibliography_id = None
        self.references = None
        self.references_rel = None
        self.references_dirty = False
        self.reference_version_path = None
        self.citation_port = None
        self.links = None
        self.link_frozen_id = "analysis:mac:frozen"
        self.link_source_id = "analysis:mac"
        self.drafts = {}
        self.confirmed = {}
        self.draft_paths = {}
        self.confirmed_paths = {}
        self.save_stage = "clean"
        self.welch = False
        self._image_index = 0
        self._session_nonce = secrets.token_hex(6)

    def _require_project(self):
        if self.project_root is None:
            raise RuntimeErrorResponse("not_found", "请先打开项目文件夹", "project_not_open",
                                       recoverable=True, actions=["open"])

    def _project_child(self, rel, allow_missing=False):
        self._require_project()
        if not isinstance(rel, str) or not rel or "\\" in rel:
            raise RuntimeErrorResponse("invalid_request", "项目内路径无效", "invalid_path")
        pure = Path(rel)
        if pure.is_absolute() or any(p in ("", ".", "..") for p in pure.parts):
            raise RuntimeErrorResponse("permission_denied", "拒绝越出项目目录", "out_of_root",
                                       {"path": rel})
        cur = self.project_root
        for i, part in enumerate(pure.parts):
            cur = cur / part
            if cur.is_symlink():
                raise RuntimeErrorResponse("permission_denied", "项目路径含符号链接，已拒绝访问",
                                           "symlink_not_allowed", {"path": rel})
            if i < len(pure.parts) - 1 and cur.exists() and not cur.is_dir():
                raise RuntimeErrorResponse("permission_denied", "项目路径中间项不是目录",
                                           "not_a_directory", {"path": rel})
        resolved = cur.resolve()
        if resolved != self.project_root and self.project_root not in resolved.parents:
            raise RuntimeErrorResponse("permission_denied", "拒绝越出项目目录", "out_of_root",
                                       {"path": rel})
        if not allow_missing and not cur.is_file():
            raise RuntimeErrorResponse("not_found", "项目文件不存在", "file_not_found",
                                       {"path": rel}, True, ["reload"])
        return cur

    def _scan_files(self):
        found = []
        for base, dirs, names in os.walk(str(self.project_root), followlinks=False):
            base_path = Path(base)
            depth = len(base_path.relative_to(self.project_root).parts)
            dirs[:] = sorted(d for d in dirs if not (base_path / d).is_symlink()
                             and d not in {WORKSPACE_DIR, ".labarchive_txn", ".labarchive_backups"})
            if depth >= 6:
                dirs[:] = []
            for name in sorted(names):
                path = base_path / name
                if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ALLOWED_SUFFIXES:
                    continue
                rel = path.relative_to(self.project_root).as_posix()
                st = path.stat()
                found.append({"path": rel, "name": name, "extension": path.suffix.lower(),
                              "bytes": st.st_size})
        self.files = sorted(found, key=lambda x: x["path"].casefold())
        return self.files

    def _read(self, rel):
        self._project_child(rel)
        response = self.fileio.read_file(rel)
        if not response.get("ok"):
            err = response.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "permission_denied"),
                                       err.get("message", "项目文件读取失败"),
                                       err.get("reason"), err.get("details"),
                                       err.get("recoverable", False), err.get("actions", ["none"]))
        raw = response["bytes"]
        self.file_bytes[rel] = raw
        self.file_fingerprints[rel] = "sha256:" + _sha(raw)
        self._record_project_asset(rel, raw)
        return raw

    def _record_project_asset(self, rel, raw):
        """Use STORE-01 for project asset identity/revisions, never for original bytes."""
        if self.project_store is None:
            return
        asset_id = "asset-" + _sha(rel.encode("utf-8"))[:24]
        descriptor = json.dumps({"path": rel, "sha256": _sha(raw), "bytes": len(raw)},
                                ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        current = self.project_store.get_asset(asset_id)
        if not current.get("ok"):
            created = self.project_store.register_asset(
                rel, descriptor, format="local.file.reference.v1", title=Path(rel).name,
                fingerprint="sha256:" + _sha(raw), asset_id=asset_id)
            if not created.get("ok"):
                return
        elif current.get("asset", {}).get("fingerprint") != "sha256:" + _sha(raw):
            session = self.project_store.open_session(asset_id, title="refresh " + rel)
            if session.get("ok"):
                sid, base = session["sessionId"], session["baseRev"]
                edited = self.project_store.apply_edit(sid, base, "refresh-" + _sha(raw)[:20],
                                                       {"op": "setText", "text": descriptor},
                                                       actor="mac-host")
                if edited.get("ok"):
                    self.project_store.commit_session(sid, base, "refresh-" + _sha(raw), actor="mac-host")
                self.project_store.dispose_session(sid, "metadata-refresh-complete")
        if asset_id not in self.store_sessions:
            opened = self.project_store.open_session(asset_id, read_only=True, title=rel)
            if opened.get("ok"):
                self.store_sessions[asset_id] = opened["sessionId"]

    def _write_new(self, rel, data):
        p = self._project_child(rel, allow_missing=True)
        p.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(str(p), flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except Exception:
            try:
                p.unlink()
            except OSError:
                pass
            raise
        return p

    def _write_private(self, rel, data):
        p = self._project_child(rel, allow_missing=True)
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if p.parent.is_symlink():
            raise RuntimeErrorResponse("permission_denied", "工作站目录不能是符号链接",
                                       "symlink_not_allowed", {"path": rel})
        tmp = p.with_name("." + p.name + "." + secrets.token_hex(8) + ".tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(str(tmp), str(p))
        finally:
            if tmp.exists():
                tmp.unlink()
        return p

    def _load_workspace_state(self):
        rel = WORKSPACE_DIR + "/state.json"
        workspace = self.project_root / WORKSPACE_DIR
        if workspace.is_symlink():
            raise RuntimeErrorResponse("permission_denied", "工作站目录不能是符号链接",
                                       "symlink_not_allowed", {"path": WORKSPACE_DIR})
        path = workspace / "state.json"
        if path.is_symlink() or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stamp = time.strftime("%Y%m%d-%H%M%S")
            bak = workspace / ("state.json.corrupt.%s.bak" % stamp)
            n = 2
            while bak.exists():
                bak = workspace / ("state.json.corrupt.%s-%d.bak" % (stamp, n))
                n += 1
            try:
                shutil.copy2(str(path), str(bak))
                os.chmod(str(bak), 0o600)
                bak_name = bak.name
            except OSError:
                bak_name = "备份失败"
            self.workspace_warnings.append(
                "检测到工作站状态文件已损坏，已自动保留备份 %s，并以默认状态打开项目。" % bak_name
            )
            return None

    def _save_workspace_state(self):
        if not self.project_root:
            return
        state = {"schema": "mac-workstation.state.v1", "projectId": self.project_id,
                 "documentRel": self.document_rel,
                 "documentSourceHash": self.document_source_hash,
                 "documentDraftHash": self.document_draft_hash,
                 "documentSnapshot": self.document.to_snapshot() if self.document else None,
                 "documentParts": self.document_parts,
                 "documentDynamicField": self.document_dynamic_field,
                 "documentFrozenField": self.document_frozen_field,
                 "documentIntro": self.document_intro,
                 "documentBibliographyId": self.document_bibliography_id,
                 "referencesRel": self.references_rel,
                 "referencesSourceHash": self.file_fingerprints.get(self.references_rel),
                 "referencesSnapshot": self.references.to_snapshot() if self.references else None,
                 "referencesDirty": self.references_dirty,
                 "referenceVersionPath": self.reference_version_path,
                 "citationPort": self._citation_snapshot(),
                 "saveStage": self.save_stage,
                 "welch": self.welch,
                 "statsSource": self.stats_source,
                 "statsMode": self.stats_mode,
                 "statsMetric": self.stats_metric,
                 "statsTimepoint": self.stats_timepoint,
                 "statsChannel": self.stats_channel,
                 "lastImageRel": self.image_rel,
                 "lastImageChannel": self.image_channel,
                 "lastImageRotationDeg": self.image_rotation_deg,
                 "lastImagePadColor": self.image_pad_color,
                 "lastImageOriginalSha256": self.image_source_sha256,
                 "lastImageBatchRows": self.image_batch_undo_rows,
                 "draftPaths": self.draft_paths,
                 "confirmedPaths": self.confirmed_paths,
                 "baseFingerprints": self.file_fingerprints,
                 "wbNotebook": self.wb_notebook_state}
        data = json.dumps(_json_safe(state), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        self._write_private(WORKSPACE_DIR + "/state.json", data)

    def _citation_snapshot(self):
        if not self.citation_port:
            return None
        return {"style": self.citation_port.style, "anchors": self.citation_port.anchors,
                "anchorCounter": self.citation_port.anchor_counter,
                "versionCounter": self.citation_port.version_counter,
                "portVersion": self.citation_port.port_version,
                "bibliography": self.citation_port.bibliography}

    def _close_sessions(self):
        if self._rotation_base:
            dispose_prepared(self._rotation_base[2])
            self._rotation_base = None
        if self.image_engine is not None:
            try:
                self.image_engine.close()
            except Exception:
                pass
        self.image_engine = None
        self.image = None
        self.image_preview = None
        self.image_profile = "imagej-classic"
        if self.image_conversion_temp:
            shutil.rmtree(self.image_conversion_temp, ignore_errors=True)
        if self.image_rotation_temp:
            shutil.rmtree(self.image_rotation_temp, ignore_errors=True)
        self.image_conversion_temp = None
        self.image_rotation_temp = None
        self.image_quant_path = None
        self.image_rotation_deg = 0.0
        self.image_rotation_normalized_deg = 0.0
        self.image_pad_color = "FFFFFF"
        self.image_profile_result = None
        self.image_profile_source = None
        self.image_profile_sequence = 0
        self.wb_slots = {}
        self.wb_notebook_state = None
        self.image_batch_undo_rows = []
        self.image_source_sha256 = None
        self.image_conversion = None
        self.image_precision_limit = None
        self.image_threshold_result = None
        self.transwell_particles = []
        self.transwell_manual = []
        self.image_channel = "gray"
        self.quant_mode = "wb"
        self.grid_sessions = {}
        self.grid_rel_by_role = {}
        self.document = None
        self.document_dynamic_field = None
        self.document_frozen_field = None
        self.document_rel = None
        self.references = None
        self.citation_port = None
        self.prism = None
        self.workbench = None
        self.analysis_result = None
        self.stats_source = "workbook"
        self.stats_mode = None
        self.stats_metric = None
        self.stats_timepoint = None
        self.stats_channel = None
        self.stats_groups = []
        self.stats_svg = None
        self.stats_error = None
        self.links = None
        if self.project_store is not None:
            for session_id in list(self.store_sessions.values()):
                try:
                    self.project_store.dispose_session(session_id, "project-switch-or-close")
                except Exception:
                    pass
            self.store_sessions = {}
            self.project_store.close()
        self.project_store = None

    def project_open(self, path):
        p = Path(str(path or "")).expanduser()
        if not p.is_absolute():
            raise RuntimeErrorResponse("invalid_request", "项目路径必须由系统文件面板提供",
                                       "absolute_project_path_required")
        if p.is_symlink() or not p.is_dir():
            raise RuntimeErrorResponse("invalid_request", "项目路径必须是本地目录",
                                       "project_directory_required", {"path": str(p)})
        p = p.resolve()
        self._close_sessions()
        self.project_root = p
        self.project_path = str(p)
        self.project_id = "project:" + _sha(str(p).encode("utf-8"))[:16]
        self.fileio = FileTransactionManager(str(p))
        try:
            store_root = self._project_child(WORKSPACE_DIR + "/project-store", allow_missing=True)
            self.project_store = ProjectStore(str(store_root), project_id=self.project_id)
        except OSError as exc:
            self.project_store = None
            self.file_errors[WORKSPACE_DIR] = {"code": "permission_denied",
                                               "message": "本地项目元数据仓库不可写；原件仍可只读打开",
                                               "details": {"reason": str(exc)}}
        self.file_bytes = {}
        self.file_fingerprints = {}
        self.file_errors = {}
        self.workspace_warnings = []
        self.wb_notebook_state = None
        self.drafts = {}
        self.confirmed = {}
        self.draft_paths = {}
        self.confirmed_paths = {}
        self.save_stage = "clean"
        self.references_dirty = False
        self.reference_version_path = None
        self._scan_files()
        state = self._load_workspace_state()
        if state and state.get("projectId") == self.project_id:
            self.welch = bool(state.get("welch", False))
            self.references_dirty = bool(state.get("referencesDirty", False))
            self.reference_version_path = state.get("referenceVersionPath")
            self.stats_source = state.get("statsSource", "workbook")
            self.stats_mode = state.get("statsMode")
            self.stats_metric = state.get("statsMetric")
            self.stats_timepoint = state.get("statsTimepoint")
            self.stats_channel = state.get("statsChannel")
            self.image_rotation_deg = float(state.get("lastImageRotationDeg", 0.0) or 0.0)
            self.image_pad_color = str(state.get("lastImagePadColor", "FFFFFF") or "FFFFFF")
            self.image_batch_undo_rows = list(state.get("lastImageBatchRows") or [])
            nb_saved = state.get("wbNotebook")
            if isinstance(nb_saved, dict):
                self.wb_notebook_state = nb_saved
        from runtime.prism_workspace import Workspace
        try:
            self.workbench = Workspace(p)
        except (ValueError, OSError, KeyError) as exc:
            self.project_root = None
            raise RuntimeErrorResponse("validation_failed", "无法读取 Prism 工作区", str(exc))
        self._open_domain_files(state)
        self._stats_sync(run=True)
        if self.document:
            self._document_publish_current()
        return self.project_summary()

    def project_create_demo(self, parent=None):
        base = Path(str(parent or (Path.home() / "Documents"))).expanduser()
        if not base.is_absolute() or base.is_symlink() or not base.is_dir():
            raise RuntimeErrorResponse("invalid_request", "示例项目位置必须是本地目录",
                                       "demo_parent_invalid")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base_name = "实验档案科研示例-" + stamp
        candidate = base / base_name
        n = 2
        while candidate.exists():
            candidate = base / (base_name + "-" + str(n))
            n += 1
        candidate.mkdir(mode=0o700)
        try:
            self._write_demo_files(candidate)
        except Exception:
            # A failed creation is kept for diagnosis; no pre-existing path is replaced.
            raise
        return self.project_open(str(candidate))

    @staticmethod
    def _write_demo_files(project):
        sys.path.insert(0, str(ROOT))
        from demo.s2.artifacts import build_wb_png
        from editors.document import DocumentSession
        from adapters.doc_formats import serialize_snapshot as serialize_docx
        from adapters.grid_formats import serialize_snapshot
        from editors.grid import GridSession

        def workbook(name, vals, prefix):
            grid = GridSession(prefix, display_name=name, sheet_name="数据")
            for cell, val, typ in (("A1", "样本编号", "text"), ("B1", "灰度均值", "text")):
                grid.set_cell_value(cell, val, typ)
            for i, (sample, value) in enumerate(vals, 2):
                grid.set_cell_value("A%d" % i, sample, "text")
                grid.set_cell_value("B%d" % i, value, "number")
            result = serialize_snapshot(grid.snapshot(), "xlsx")
            if not result.get("ok"):
                raise ValueError("demo workbook export failed: " + str(result))
            return result["bytes"]

        (project / "实验组").mkdir()
        (project / "对照组").mkdir()
        (project / "images").mkdir()
        (project / "attachments").mkdir()
        (project / "实验组" / "实验组.xlsx").write_bytes(
            workbook("实验组.xlsx", [("0007", 1.0), ("0008", 2.0), ("0009", 3.0)], "experiment"))
        (project / "对照组" / "对照组.xlsx").write_bytes(
            workbook("对照组.xlsx", [("0101", 4.0), ("0102", 5.0), ("0103", 6.0)], "control"))
        (project / "gray_records.xlsx").write_bytes(workbook("gray_records.xlsx", [], "gray"))
        (project / "images" / "wb-band-01.png").write_bytes(build_wb_png(10, 200, (2, 1, 4, 2)))
        (project / "images" / "wb-band-02.png").write_bytes(build_wb_png(20, 120, (1, 1, 3, 2)))
        from runtime.sample_images import scratch_sample, transwell_sample
        (project / "images" / "scratch-0h.png").write_bytes(scratch_sample(gap_width=30))
        (project / "images" / "scratch-24h.png").write_bytes(scratch_sample(gap_width=12))
        (project / "images" / "transwell-ctrl.png").write_bytes(transwell_sample(6))
        (project / "images" / "transwell-treat.png").write_bytes(transwell_sample(3))
        pdf = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
               b"2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
        (project / "attachments" / "method-note.pdf").write_bytes(pdf)

        doc = DocumentSession("mac-demo-doc", document_id="mac-demo-doc",
                              title="实验档案 V2.5 科研演示报告")
        doc.set_header("实验档案工作站 · 本地合成样例", "Header")
        doc.insert_paragraph("实验档案工作站：合成数据联动报告", "Title", bookmark="title")
        doc.insert_paragraph("此工作区由应用在本地生成；样本为可复验合成值，不含真实实验资料。", "Normal")
        method = doc.insert_paragraph("方法：比较实验组与对照组的灰度均值。", "Normal", bookmark="methods")
        intro = doc.insert_paragraph("统计结果：", "Normal", bookmark="results")["result"]["blockId"]
        paper_payload = {"sourceId": "analysis:mac", "resultVersion": "r1",
                         "inputDigest": "seed", "value": 1.0,
                         "method": "two-sample t-test", "parameters": {"equal_variance": True},
                         "inputRefs": [{"locator": "实验组!B2:B4"}, {"locator": "对照组!B2:B4"}],
                         "sourceLocator": "实验组!B2:B4"}
        dyn = doc.insert_field(paper_payload, field_name="pValue", label="P",
                               in_paragraph_id=intro).get("result", {}).get("fieldId")
        frozen_res = doc.freeze_field(dyn) if dyn else {"ok": False}
        doc.insert_paragraph("文献与附件均保存在当前项目目录中。", "Normal")
        data = serialize_docx(doc.export_snapshot(), "docx")
        if not data.get("ok"):
            raise ValueError("demo document export failed: " + str(data))
        (project / "report.docx").write_bytes(data["bytes"])
        (project / "references.ris").write_text(
            "TY  - JOUR\nTI  - Synthetic Western blot quantification\nAU  - Chen, Lin\nPY  - 2025\nDO  - 10.1000/demo.001\nER  -\n\n"
            "TY  - JOUR\nTI  - Synthetic Western blot quantification duplicate\nAU  - Chen, Lin\nPY  - 2025\nDO  - 10.1000/demo.001\nER  -\n\n"
            "TY  - JOUR\nTI  - Local reproducibility in microscopy\nAU  - Wang, Mei\nPY  - 2024\nER  -\n", encoding="utf-8")

    def _open_domain_files(self, workspace_state=None):
        self._scan_files()
        xlsx = [f for f in self.files if f["extension"] == ".xlsx"]
        experiment = next((f for f in xlsx if any(k in f["path"].lower() for k in ("experiment", "实验组", "exp"))), None)
        control = next((f for f in xlsx if any(k in f["path"].lower() for k in ("control", "对照", "ctrl"))), None)
        gray = next((f for f in xlsx if "gray_records" in f["path"].lower() or "灰度记录" in f["path"]), None)
        if not experiment and xlsx:
            experiment = xlsx[0]
        if not control and len(xlsx) > 1:
            control = next((f for f in xlsx if f != experiment), None)
        for role, item in (("experiment", experiment), ("control", control), ("wb", gray)):
            if item:
                try:
                    self._load_grid(role, item["path"])
                except Exception as exc:
                    self.file_errors[item["path"]] = {"code": getattr(exc, "code", "unsupported_capability"),
                                                       "message": getattr(exc, "message", str(exc)),
                                                       "details": getattr(exc, "details", {})}
        self.grid_rel_by_role = {role: item["path"] for role, item in
                                 (("experiment", experiment), ("control", control), ("wb", gray)) if item}
        self.gray_rel = self.grid_rel_by_role.get("wb")
        # Analysis must be available before document bindings are seeded so the first
        # dynamic field and its frozen snapshot both refer to the real input version.
        self._stats_sync(run=True)

        self.image_engine = self._new_image_engine()
        images = [f for f in self.files if f["extension"] in (".png", ".tif", ".tiff", ".jpg", ".jpeg")]
        preferred = next((f for f in images if "wb-band-01" in f["path"].lower()), None)
        self.image_rel = (preferred or (images[0] if images else None))["path"] if images else None

        doc_file = next((f for f in self.files if f["extension"] == ".docx"), None)
        if doc_file:
            self.document_rel = doc_file["path"]
            raw = self._read(self.document_rel)
            try:
                parsed = read_docx(raw, Path(self.document_rel).name)
                self._load_document_or_state(parsed, self.document_rel, raw, workspace_state)
            except Exception as exc:
                self.file_errors[self.document_rel] = {"code": getattr(exc, "code", "unsupported_capability"),
                                                       "message": getattr(exc, "message", str(exc)),
                                                       "details": getattr(exc, "details", {})}
        ref_file = next((f for f in self.files if f["extension"] in (".ris", ".bib")), None)
        if ref_file:
            self.references_rel = ref_file["path"]
            raw_ref = self._read(self.references_rel)
            if workspace_state and workspace_state.get("referencesRel") == self.references_rel \
                    and workspace_state.get("referencesSnapshot") \
                    and workspace_state.get("referencesSourceHash") == self.file_fingerprints.get(self.references_rel):
                try:
                    self.references = ReferenceSession.from_snapshot(
                        workspace_state["referencesSnapshot"], session_id="mac-refs-" + self._session_nonce)
                except Exception:
                    self.references = None
            elif workspace_state and workspace_state.get("referencesRel") == self.references_rel \
                    and workspace_state.get("referencesSnapshot"):
                self.file_errors[self.references_rel] = {"code": "fingerprint_mismatch",
                                                         "message": "文献原件已外部变化；已重载 RIS/BibTeX，不应用旧工作站合并状态"}
                self.references_dirty = False
                self.reference_version_path = None
            if self.references is None:
                self.references = ReferenceSession("mac-refs-" + self._session_nonce)
                text = raw_ref.decode("utf-8-sig", "replace")
                res = (self.references.import_ris(text, source_name=Path(self.references_rel).name,
                                                  on_duplicate="import") if self.references_rel.lower().endswith(".ris")
                       else self.references.import_bibtex(text, source_name=Path(self.references_rel).name,
                                                          on_duplicate="import"))
                if not res.get("ok"):
                    self.file_errors[self.references_rel] = res.get("error") or {
                        "code": "unsupported_capability", "message": "文献文件不能按当前格式完整读取"}
                    self.references = None
            if self.references:
                self._attach_reference_files()
        if self.document and self.references:
            self.citation_port = CitationPort(self.references, self.document,
                                              session_id="mac-cite-" + self._session_nonce)
            if workspace_state and workspace_state.get("citationPort") \
                    and workspace_state.get("referencesRel") == self.references_rel \
                    and workspace_state.get("referencesSourceHash") == self.file_fingerprints.get(self.references_rel):
                cp = workspace_state["citationPort"]
                try:
                    self.citation_port.style = cp.get("style", self.citation_port.style)
                    self.citation_port.anchors = cp.get("anchors") or []
                    self.citation_port.anchor_counter = int(cp.get("anchorCounter", 0))
                    self.citation_port.version_counter = int(cp.get("versionCounter", 1))
                    self.citation_port.port_version = cp.get("portVersion", "r1")
                    self.citation_port.bibliography = cp.get("bibliography") or []
                except Exception:
                    pass
        if workspace_state and workspace_state.get("projectId") == self.project_id:
            for rel, internal in (workspace_state.get("draftPaths") or {}).items():
                try:
                    expected = (workspace_state.get("baseFingerprints") or {}).get(rel)
                    current = self.file_fingerprints.get(rel)
                    if expected and current == expected:
                        self.drafts[rel] = self._project_child(internal).read_bytes()
                        self.draft_paths[rel] = internal
                    elif current:
                        self.file_errors[rel] = {"code": "fingerprint_mismatch",
                                                 "message": "草稿基线与磁盘原件不同，已保留原件并暂停载入草稿"}
                except Exception:
                    continue
            for role, rel in self.grid_rel_by_role.items():
                if rel not in self.drafts:
                    continue
                try:
                    parsed = read_xlsx(self.drafts[rel], Path(rel).name)
                    self.grid_sessions[role] = GridSession(
                        role + "-" + self._session_nonce, asset_id="asset:" + self.project_id + ":" + rel,
                        display_name=Path(rel).name, snapshot=parsed)
                except Exception as exc:
                    self.file_errors[rel] = {"code": getattr(exc, "code", "unsupported_capability"),
                                             "message": getattr(exc, "message", "工作站草稿无法恢复"),
                                             "details": getattr(exc, "details", {})}
            for rel, internal in (workspace_state.get("confirmedPaths") or {}).items():
                try:
                    expected = (workspace_state.get("baseFingerprints") or {}).get(rel)
                    current = self.file_fingerprints.get(rel)
                    if expected and current == expected and rel in self.drafts:
                        self.confirmed[rel] = self._project_child(internal).read_bytes()
                        self.confirmed_paths[rel] = internal
                except Exception:
                    continue
            # Rehydrate editor sessions from the confirmed workspace drafts while the
            # originals remain the fingerprint-checked commit targets.
            for role, rel in self.grid_rel_by_role.items():
                if rel not in self.drafts:
                    continue
                try:
                    snapshot = read_xlsx(self.drafts[rel], Path(rel).name)
                    self.grid_sessions[role] = GridSession(
                        role + "-" + self._session_nonce,
                        asset_id="asset:" + self.project_id + ":" + rel,
                        display_name=Path(rel).name, snapshot=snapshot)
                except Exception as exc:
                    self.file_errors[rel] = {"code": getattr(exc, "code", "unsupported_capability"),
                                             "message": getattr(exc, "message", str(exc))}
                    self.drafts.pop(rel, None)
            if self.drafts or self.references_dirty:
                self.save_stage = workspace_state.get("saveStage", "confirmed" if self.confirmed else "draft")
        self._scan_files()

    def _load_document_or_state(self, parsed, rel, raw, workspace_state):
        if workspace_state and workspace_state.get("documentRel") == rel:
            persisted = workspace_state.get("documentSnapshot")
            base_hash = workspace_state.get("documentSourceHash")
            if persisted and base_hash in (_sha(raw), workspace_state.get("documentDraftHash")):
                self.document = DocumentSession.from_snapshot(persisted,
                                                               session_id="mac-doc-" + self._session_nonce)
                self.document_parts = workspace_state.get("documentParts") or parsed.get("preservedParts") or {}
                self.document_dynamic_field = workspace_state.get("documentDynamicField")
                self.document_frozen_field = workspace_state.get("documentFrozenField")
                self.document_intro = workspace_state.get("documentIntro")
                self.document_bibliography_id = workspace_state.get("documentBibliographyId")
                self.document_source_hash = _sha(raw)
                self.document_draft_hash = workspace_state.get("documentDraftHash")
            else:
                self._new_document(parsed, rel, _sha(raw))
        else:
            self._new_document(parsed, rel, _sha(raw))

    def _new_image_engine(self):
        java = os.environ.get("LABARCHIVE_IMAGEJ_JAVA")
        jar = os.environ.get("LABARCHIVE_IMAGEJ_JAR")
        classes = os.environ.get("LABARCHIVE_IMAGEJ_HELPER_CLASSES")
        return ImageJEngine(java_path=java, jar_path=jar, helper_classes=classes)

    def _load_grid(self, role, rel):
        raw = self._read(rel)
        try:
            parsed = read_xlsx(raw, Path(rel).name)
        except Exception as exc:
            raise RuntimeErrorResponse(getattr(exc, "code", "unsupported_capability"),
                                       getattr(exc, "message", "XLSX 文件超出当前可读子集"),
                                       "xlsx_open_failed", getattr(exc, "details", {}),
                                       True, ["saveAs", "reload"])
        self.grid_sessions[role] = GridSession(
            role + "-" + self._session_nonce, asset_id="asset:" + self.project_id + ":" + rel,
            display_name=Path(rel).name, snapshot=parsed)

    def _new_document(self, parsed, rel, source_hash):
        self.document = DocumentSession.from_snapshot(parsed["snapshot"], session_id="mac-doc-" + self._session_nonce)
        self.document_parts = parsed.get("preservedParts") or {}
        self.document_rel = rel
        self.document_source_hash = source_hash
        self.document_dynamic_field = next((fid for fid, f in self.document.fields.items()
                                            if f.get("dynamic") and f.get("fieldName") == "pValue"), None)
        self.document_frozen_field = next((fid for fid, f in self.document.fields.items()
                                           if f.get("frozen") and f.get("fieldName") == "pValue"), None)
        self.document_intro = next((b.get("id") for b in self.document.blocks
                                    if b.get("type") == "paragraph"), None)
        self.document_bibliography_id = None
        if not self.document_dynamic_field and self.document_intro and self.paper_result():
            res = self.document.insert_field(self._analysis_binding(), field_name="pValue", label="P",
                                              in_paragraph_id=self.document_intro)
            if res.get("ok"):
                self.document_dynamic_field = res.get("fieldId") or (res.get("result") or {}).get("fieldId")
        if self.document_dynamic_field and not self.document_frozen_field:
            frozen = self.document.freeze_field(self.document_dynamic_field)
            if frozen.get("ok"):
                self.document_frozen_field = (frozen.get("result") or {}).get("fieldId")

    def _attach_reference_files(self):
        entries = self.references.list_entries()
        pdfs = [p for p in self.files if p["extension"] == ".pdf"]
        for entry_index, item in enumerate(entries):
            eid = item.get("entryId")
            path = next((p for p in pdfs if Path(p["path"]).stem.casefold() in
                         (str(item.get("title", "")).casefold(), str(item.get("doi", "")).casefold())), None)
            if path is None and len(pdfs) == 1 and entry_index == 0:
                path = pdfs[0]
            if path:
                raw = self._read(path["path"])
                self.references.add_attachment(eid, kind="sandbox-ref", label=path["name"],
                                               filename=path["name"], sandboxRef=path["path"],
                                               mediaType="application/pdf", sizeBytes=len(raw),
                                               sha256=_sha(raw))

    def _grid_values(self, role):
        session = self.grid_sessions.get(role)
        if not session:
            return [], []
        snap = session.snapshot()
        sheets = snap.get("sheets") or []
        if not sheets:
            return [], []
        cells = sheets[0].get("cells") or {}
        rows = {}
        for addr, rec in cells.items():
            m = re.match(r"^([A-Z]+)([0-9]+)$", addr)
            if m:
                rows.setdefault(int(m.group(2)), {})[m.group(1)] = rec
        values, samples = [], []
        for row in sorted(rows):
            a = rows[row].get("A") or {}
            b = rows[row].get("B") or {}
            value = b.get("cachedValue") if b.get("valueType") == "formulaText" else b.get("value")
            if row == 1:
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values.append(float(value))
                samples.append({"id": a.get("value"), "idType": a.get("valueType"),
                                "row": row, "value": value})
        return values, samples

    @staticmethod
    def _record_value(record):
        if not isinstance(record, dict):
            return None
        value = record.get("cachedValue") if record.get("valueType") == "formulaText" else record.get("value")
        return value

    def _measurement_rows(self):
        session = self.grid_sessions.get("wb")
        if not session:
            return []
        rows = {}
        for addr, record in ((session.snapshot().get("sheets") or [{}])[0].get("cells") or {}).items():
            match = re.match(r"^([A-Z]+)([0-9]+)$", addr)
            if match:
                rows.setdefault(int(match.group(2)), {})[match.group(1)] = self._record_value(record)
        result = []
        for row_num, cells in sorted(rows.items()):
            if row_num == 1 or not cells.get("A") or not cells.get("F"):
                continue
            result.append({"row": row_num, "rowId": cells.get("A"), "imageFile": cells.get("B"),
                           "roiId": cells.get("C"), "mean": cells.get("D"), "intDen": cells.get("E"),
                           "mode": cells.get("F"), "group": cells.get("G"), "sample": cells.get("H"),
                           "timepoint": cells.get("I"), "channel": cells.get("J"), "roiType": cells.get("K"),
                           "areaPx": cells.get("L"), "areaUm2": cells.get("M"),
                           "backgroundMean": cells.get("N"), "netIntDen": cells.get("O"),
                           "referenceValue": cells.get("P"), "ratio": cells.get("Q"),
                           "positiveAreaPct": cells.get("R"), "cellCount": cells.get("S"),
                           "unit": cells.get("T"), "included": cells.get("U"),
                           "primaryMetric": cells.get("V"), "primaryValue": cells.get("W"),
                           "originalSha256": cells.get("X"), "method": cells.get("Y"),
                           "healingRatePct": cells.get("Z"), "baselineAreaPx": cells.get("AA"),
                           "thresholdRange": cells.get("AB"), "rotationDeg": cells.get("AC"),
                           "peakPolarity": cells.get("AD"), "peakLeft": cells.get("AE"),
                           "peakRight": cells.get("AF"), "peakAUC": cells.get("AG"),
                           "peakTotalArea": cells.get("AH"), "peakHeight": cells.get("AI"),
                           "peakAreaPct": cells.get("AJ"), "relativePeakRatio": cells.get("AK"),
                           "peakBaselineStart": cells.get("AL"), "peakBaselineEnd": cells.get("AM"),
                           "profileAxis": cells.get("AN"), "label": cells.get("AO"),
                           "laneIndex": cells.get("AP"), "proteinRole": cells.get("AQ"),
                           "proteinName": cells.get("AR"), "blotId": cells.get("AS")})
        return result

    @staticmethod
    def _sample_sd(values):
        if len(values) < 2:
            return None
        mean = sum(values) / len(values)
        return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))

    def _image_groups_for_stats(self):
        rows = self._measurement_rows()
        wb_pair = getattr(self, "stats_wb_pair", None)
        if isinstance(wb_pair, dict) and wb_pair.get("targetProtein") and wb_pair.get("internalProtein"):
            paired = pair_normalize_wb(rows, wb_pair)
            if paired.get("ok"):
                result_groups = [{"groupId": "g%d" % i, "name": g["name"], "values": g["values"]}
                                 for i, g in enumerate(paired["groups"], 1)]
                samples = [{"row": x.get("row"), "rowId": x["sourceRef"]["rowId"],
                            "sample": f"{x['blotId']}-L{x['laneIndex']}",
                            "group": x["group"], "value": float(x["normalizedValue"]), "unit": paired["unit"]}
                           for x in paired["pairs"] if not x["excluded"]]
                self.stats_metric = paired["metric"]
                return result_groups, samples, {"modes": ["wb"], "metrics": [paired["metric"]],
                                                "timepoints": [], "channels": [],
                                                "rowCount": len(rows), "selectedRowCount": len(samples),
                                                "wbPair": wb_pair}
        usable = [r for r in rows if str(r.get("included", "true")).strip().lower() not in
                  ("false", "0", "no", "否", "excluded")]
        if self.stats_mode not in {r.get("mode") for r in usable}:
            self.stats_mode = next((r.get("mode") for r in reversed(usable)), None)
        mode_rows = [r for r in usable if r.get("mode") == self.stats_mode]
        metric_options = sorted({str(r.get("primaryMetric")) for r in mode_rows if r.get("primaryMetric")})
        default_metric = {"wb": "netIntDen", "wound": "healingRatePct",
                          "transwell": "cellCount", "if_ihc": "positiveAreaPct"}.get(self.stats_mode)
        if self.stats_metric not in metric_options:
            self.stats_metric = default_metric if default_metric in metric_options else (metric_options[0] if metric_options else None)
        timepoints = sorted({str(r.get("timepoint")) for r in mode_rows if r.get("timepoint")})
        if self.stats_mode == "wound" and self.stats_timepoint not in timepoints:
            order = {"0h": 0, "12h": 1, "24h": 2, "48h": 3}
            self.stats_timepoint = max(timepoints, key=lambda t: order.get(t, -1)) if timepoints else None
        channels = sorted({str(r.get("channel")) for r in mode_rows if r.get("channel")})
        if self.stats_channel not in channels:
            self.stats_channel = channels[0] if len(channels) == 1 else None
        selected = [r for r in mode_rows if r.get("primaryMetric") == self.stats_metric]
        if self.stats_timepoint:
            selected = [r for r in selected if r.get("timepoint") == self.stats_timepoint]
        if self.stats_channel:
            selected = [r for r in selected if r.get("channel") == self.stats_channel]
        groups = {}
        samples = []
        for r in selected:
            value = r.get("primaryValue")
            group = str(r.get("group") or "").strip()
            if not group or not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
                continue
            groups.setdefault(group, []).append(float(value))
            samples.append({"row": r["row"], "rowId": r["rowId"], "sample": r.get("sample"),
                            "group": group, "value": float(value), "unit": r.get("unit")})
        result_groups = [{"groupId": "g%d" % i, "name": name, "values": values}
                         for i, (name, values) in enumerate(groups.items(), 1)]
        return result_groups, samples, {"modes": sorted({r.get("mode") for r in usable if r.get("mode")}),
                                        "metrics": metric_options, "timepoints": timepoints,
                                        "channels": channels,
                                        "rowCount": len(rows), "selectedRowCount": len(samples)}

    @staticmethod
    def _svg_stats(groups):
        width, height = 520, 250
        left, right, top, bottom = 54, 18, 18, 48
        plot_w, plot_h = width - left - right, height - top - bottom
        values = [v for g in groups for v in g.get("values", [])]
        if not values:
            return '<svg class="stats-svg" viewBox="0 0 520 250" role="img" aria-label="暂无可绘制数据"></svg>'
        means = [sum(g["values"]) / len(g["values"]) for g in groups]
        sds = [MacRuntime._sample_sd(g["values"]) or 0.0 for g in groups]
        low = min(min(values), min(m - s for m, s in zip(means, sds)))
        high = max(max(values), max(m + s for m, s in zip(means, sds)))
        pad = (high - low) * 0.12 or 1.0
        low -= pad
        high += pad
        y = lambda v: top + (high - v) / (high - low) * plot_h
        series = ["var(--viz-1)", "var(--viz-2)", "var(--viz-3)", "var(--viz-4)", "var(--viz-5)"]
        pieces = [f'<svg class="stats-svg" viewBox="0 0 {width} {height}" role="img" aria-label="按组均值、标准差与原始散点">',
                  f'<line x1="{left}" y1="{top+plot_h}" x2="{width-right}" y2="{top+plot_h}" stroke="var(--bd-strong)"/>',
                  f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top+plot_h}" stroke="var(--bd-strong)"/>']
        slot = plot_w / max(1, len(groups))
        for index, group in enumerate(groups):
            color = series[index % len(series)]
            center = left + slot * (index + .5)
            mean = means[index]
            sd = sds[index]
            pieces.append(f'<line x1="{center:.2f}" y1="{y(mean-sd):.2f}" x2="{center:.2f}" y2="{y(mean+sd):.2f}" stroke="{color}" stroke-width="2"/>')
            pieces.append(f'<line x1="{center-8:.2f}" y1="{y(mean-sd):.2f}" x2="{center+8:.2f}" y2="{y(mean-sd):.2f}" stroke="{color}"/><line x1="{center-8:.2f}" y1="{y(mean+sd):.2f}" x2="{center+8:.2f}" y2="{y(mean+sd):.2f}" stroke="{color}"/>')
            pieces.append(f'<path d="M {center-7:.2f} {y(mean):.2f} H {center+7:.2f}" stroke="{color}" stroke-width="4"/>')
            label = str(group["name"]).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            for j, value in enumerate(group["values"]):
                jitter = ((j * 7 + index * 3) % 13 - 6) * 1.4
                pieces.append(f'<circle cx="{center+jitter:.2f}" cy="{y(value):.2f}" r="3.1" fill="{color}" fill-opacity=".75"><title>{label}: {value:g}</title></circle>')
            pieces.append(f'<text x="{center:.2f}" y="{height-18}" text-anchor="middle" fill="var(--ink-2)" font-size="12">{label}</text>')
        pieces.append('</svg>')
        return "".join(pieces)

    def _stats_sync(self, run=True):
        self.stats_error = None
        self.prism = None
        self.analysis_result = None
        groups = []
        summary = {}
        if self.stats_source == "image":
            groups, samples, summary = self._image_groups_for_stats()
            if len(summary.get("channels", [])) > 1 and not self.stats_channel:
                self.stats_error = {"reason": "mixed_channels", "message": "记录包含多个通道，请先选择单一通道"}
            units = {r.get("unit") for r in samples if r.get("unit")}
            if len(units) > 1:
                self.stats_error = {"reason": "mixed_units", "message": "所选数据包含不同单位，已停止合并统计"}
            if self.stats_error:
                groups, samples = [], []
        else:
            exp, exp_rows = self._grid_values("experiment")
            ctrl, ctrl_rows = self._grid_values("control")
            samples = []
            if exp:
                groups.append({"groupId": "experiment", "name": "实验组", "values": exp})
            if ctrl:
                groups.append({"groupId": "control", "name": "对照组", "values": ctrl})
            summary = {"experimentN": len(exp), "controlN": len(ctrl)}
        self.stats_groups = groups
        self.stats_svg = self._svg_stats(groups)
        if self.stats_error or len(groups) < 2 or any(len(g["values"]) < 2 for g in groups):
            if not self.stats_error:
                self.stats_error = {"reason": "insufficient_samples",
                                    "message": "每组至少需要 2 个有效样本，当前记录不会复用旧 P 值"}
            self.analysis_result = None
            return None
        if len(groups) == 2:
            table = ColumnTable("table:" + self.project_id, "按组比较")
            table.ensure_column("experiment", groups[0]["name"])
            table.ensure_column("control", groups[1]["name"])
            for i, value in enumerate(groups[0]["values"], 1):
                table.set_cell_value("experiment", i, value, "number")
            for i, value in enumerate(groups[1]["values"], 1):
                table.set_cell_value("control", i, value, "number")
            self.prism = PrismSession("prism:" + self.project_id, table=table,
                                      stats_engine=StatsEngine(),
                                      analysis_columns=["experiment", "control"])
            self.prism.run_analysis(equal_variance=not self.welch, alternative="two-sided", alpha=0.05)
            self.analysis_result = self.prism.result_public()
            if self.stats_source == "image":
                self.analysis_result["source"] = {"kind": "image_measurements", "mode": self.stats_mode,
                                                  "metric": self.stats_metric, "timepoint": self.stats_timepoint,
                                                  "unit": (samples[0].get("unit") if samples else None),
                                                  "rowIds": [r.get("rowId") for r in samples]}
        else:
            anova = prism_one_way_anova(groups=groups,
                                        source={"kind": "image_measurements", "mode": self.stats_mode,
                                                "metric": self.stats_metric, "timepoint": self.stats_timepoint})
            if not anova.get("ok"):
                self.analysis_result = None
                self.stats_error = anova.get("error")
                return None
            comparisons = prism_compare_means(source=anova, method="holm", alpha=0.05)
            record = anova["result"]
            self.analysis_result = {"ok": True, "method": record["method"],
                                    "methodLabel": record["methodLabel"],
                                    "inputDigest": record["inputDigest"],
                                    "resultVersion": "r%d" % (len(samples) + 1),
                                    "values": {"fValue": record["F"], "pValue": record["pValue"],
                                               "df1": record["dfBetween"], "df2": record["dfWithin"],
                                               "etaSquared": record["etaSquared"]},
                                    "groups": record["groups"], "anova": record,
                                    "multipleComparisons": comparisons.get("result") if comparisons.get("ok") else None,
                                    "comparisonError": comparisons.get("error") if not comparisons.get("ok") else None,
                                    "source": {"kind": "image_measurements", "mode": self.stats_mode,
                                               "metric": self.stats_metric, "timepoint": self.stats_timepoint,
                                               "unit": (samples[0].get("unit") if samples else None),
                                               "rowIds": [r.get("rowId") for r in samples]}}
        self.stats_error = None
        return self.analysis_result

    def _analysis_binding(self):
        result = self.paper_result()
        if not result or not result.get("ok"):
            return None
        values = result.get("values") or {}
        if result.get("analysisId"):
            return dict(result, sourceId=self.link_source_id, value=values["pValue"],
                        sourceLocator=result["analysisId"], inputRefs=[{"locator":result["analysisId"]}])
        return {"sourceId": self.link_source_id,
                "resultVersion": result.get("resultVersion", "r1"),
                "inputDigest": result.get("inputDigest", ""),
                "value": values.get("pValue"), "method": result.get("method"),
                "parameters": result.get("parameters"),
                "inputRefs": ([{"locator": "gray_records.xlsx"}] if self.stats_source == "image" else
                              [{"locator": "实验组!B2:B"}, {"locator": "对照组!B2:B"}]),
                "sourceLocator": ("gray_records.xlsx" if self.stats_source == "image" else "实验组!B2:B")}

    def _document_publish_current(self):
        if not self.document:
            return
        payload = self._analysis_binding()
        if not payload:
            payload = {"sourceId": self.link_source_id,
                       "resultVersion": "unavailable-" + secrets.token_hex(4),
                       "inputDigest": "unavailable", "value": None,
                       "method": "insufficient_or_incompatible_samples",
                       "parameters": {"source": self.stats_source,
                                      "mode": self.stats_mode,
                                      "metric": self.stats_metric,
                                      "timepoint": self.stats_timepoint},
                       "inputRefs": ([{"locator": "gray_records.xlsx"}] if self.stats_source == "image" else []),
                       "sourceLocator": "gray_records.xlsx" if self.stats_source == "image" else "experiment/control workbook"}
        if payload.get("value") is None:
            before = self.document.to_snapshot()
            self.document.publish_source(payload)
            self.document.refresh_dynamic()
            if self.document.to_snapshot() != before:
                self._mark_document_draft()
            return
        if not self.document_dynamic_field and self.document_intro:
            created = self.document.insert_field(payload, field_name="pValue", label="P",
                                                 in_paragraph_id=self.document_intro)
            if created.get("ok"):
                self.document_dynamic_field = created.get("fieldId") or (created.get("result") or {}).get("fieldId")
                if not self.document_frozen_field and self.document_dynamic_field:
                    frozen = self.document.freeze_field(self.document_dynamic_field)
                    if frozen.get("ok"):
                        self.document_frozen_field = (frozen.get("result") or {}).get("fieldId")
        if self.links is None:
            self.links = LinkEngine("links:" + self.project_id)
            self.links.add_node(self.link_source_id, payload, kind="analysis", asset_id="asset:" + self.project_id)
            self.links.paste(self.link_source_id, "reference", new_id="document:dynamic")
            self.links.paste(self.link_source_id, "frozen", new_id=self.link_frozen_id)
        else:
            node = self.links.graph.nodes.get(self.link_source_id)
            if node:
                self.links.write(self.link_source_id, payload, expected_version=node.version)
        if self.document.sources.get(self.link_source_id) != payload:
            before = self.document.to_snapshot()
            self.document.publish_source(payload)
            self.document.refresh_dynamic()
            if self.document.to_snapshot() != before:
                self._mark_document_draft()

    def project_summary(self):
        store_status = self.project_store.recovery_report() if self.project_store else None
        return {"projectId": self.project_id, "projectPath": self.project_path,
                "name": self.project_root.name if self.project_root else "",
                "fileCount": len(self.files), "files": list(self.files),
                "fileErrors": self.file_errors,
                "coreProjectStore": ({"assetCount": len(self.project_store.assets),
                                      "activeSessions": len(self.store_sessions),
                                      "originalWriteEnabled": store_status.get("originalWriteEnabled", False)}
                                     if store_status else {"available": False}),
                "saveStage": self.save_stage,
                "warnings": list(self.workspace_warnings),
                "wbNotebook": self.wb_notebook_state,
                "roles": {"experiment": self.grid_rel_by_role.get("experiment"),
                          "control": self.grid_rel_by_role.get("control"),
                          "grayRecords": self.gray_rel, "document": self.document_rel,
                          "references": self.references_rel, "image": self.image_rel}}

    def project_files(self):
        self._require_project()
        return {"projectPath": self.project_path, "files": self._scan_files()}

    def project_import_images(self, paths):
        """Copy only native-panel-selected images into the current project's images/ folder."""
        self._require_project()
        if not isinstance(paths, list):
            raise RuntimeErrorResponse("invalid_request", "导入路径必须是文件列表", "invalid_import_selection")
        if not paths:
            raise RuntimeErrorResponse("run_cancelled", "未选择要导入的图片", "user_cancelled",
                                       recoverable=True, actions=["retry"])
        if len(paths) > 256:
            raise RuntimeErrorResponse("validation_failed", "一次最多导入 256 张图片", "too_many_images",
                                       {"count": len(paths), "limit": 256})
        images_dir = self._project_child("images", allow_missing=True)
        if images_dir.exists() and not images_dir.is_dir():
            raise RuntimeErrorResponse("permission_denied", "项目 images 路径不是目录", "not_a_directory",
                                       {"path": "images"})
        images_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        imported = []
        reserved = set()
        try:
            for raw_path in paths:
                if not isinstance(raw_path, str) or not raw_path:
                    raise RuntimeErrorResponse("invalid_request", "所选图片路径为空", "invalid_image_path")
                source = Path(raw_path).expanduser()
                if not source.is_absolute() or source.is_symlink() or not source.is_file():
                    raise RuntimeErrorResponse("permission_denied", "只接受原生文件面板选中的普通图片文件",
                                               "invalid_selected_file")
                suffix = source.suffix.lower()
                if suffix not in (".png", ".tif", ".tiff", ".jpg", ".jpeg"):
                    raise RuntimeErrorResponse("unsupported_capability", "仅支持 PNG/TIFF/JPG 图片导入",
                                               "unsupported_image_format", {"extension": suffix})
                data = source.read_bytes()
                stem = source.stem or "image"
                name = stem + suffix
                ordinal = 2
                while name in reserved or (images_dir / name).exists():
                    name = "%s-%d%s" % (stem, ordinal, suffix)
                    ordinal += 1
                relative = "images/" + name
                self._write_new(relative, data)
                reserved.add(name)
                imported.append({"path": relative, "bytes": len(data), "sha256": _sha(data)})
        except Exception:
            for item in imported:
                try:
                    self._project_child(item["path"]).unlink()
                except Exception:
                    pass
            raise
        self._scan_files()
        for item in imported:
            self._record_project_asset(item["path"], self._project_child(item["path"]).read_bytes())
        self.image_rel = imported[0]["path"]
        result = self.project_summary()
        result["importedImages"] = imported
        return result

    def grid_open(self, role, rel=None):
        self._require_project()
        if role not in ("experiment", "control", "wb"):
            raise RuntimeErrorResponse("invalid_request", "未知表格会话", "unknown_grid_role")
        if rel:
            if Path(rel).suffix.lower() != ".xlsx":
                raise RuntimeErrorResponse("unsupported_capability", "仅支持明确列出的 XLSX 子集",
                                           "unsupported_workbook_format", {"path": rel})
            self._load_grid(role, rel)
            self.grid_rel_by_role[role] = rel
            if role == "wb":
                self.gray_rel = rel
        if role not in self.grid_sessions:
            raise RuntimeErrorResponse("not_found", "该项目没有此类工作簿", "workbook_not_found",
                                       {"role": role}, True, ["open"])
        self.active_grid_role = role
        return self.grid_view(role)

    def grid_view(self, role=None):
        role = role or self.active_grid_role
        session = self.grid_sessions.get(role)
        if not session:
            return {"role": role, "path": None, "rows": [], "columns": [], "undo": 0, "redo": 0}
        snap = session.snapshot()
        sheet = (snap.get("sheets") or [{}])[0]
        cells = sheet.get("cells") or {}
        row_num = {}
        col_num = {}
        for addr, record in cells.items():
            m = re.match(r"^([A-Z]+)([0-9]+)$", addr)
            if not m:
                continue
            col, row = m.group(1), int(m.group(2))
            row_num.setdefault(row, {})[col] = {"value": record.get("value"),
                                                "valueType": record.get("valueType"),
                                                "formula": record.get("formula")}
            col_num[col] = 0
        def col_key(name):
            n=0
            for c in name:n=n*26+ord(c)-64
            return n
        columns = sorted(col_num, key=col_key)
        rows = [{"row": n, "cells": row_num[n]} for n in sorted(row_num)
                if not (role == "wb" and not any(c.get("value") not in (None, "") for c in row_num[n].values()))]
        return {"role": role, "path": self.grid_rel_by_role.get(role),
                "sheet": sheet.get("name"), "columns": columns, "rows": rows,
                "summary": session.summary(), "undo": len(session.undo_stack),
                "redo": len(session.redo_stack)}

    def grid_edit(self, role, cell, value, value_type=None):
        session = self.grid_sessions.get(role)
        if not session:
            raise RuntimeErrorResponse("not_found", "工作簿尚未打开", "workbook_not_open")
        if value_type == "number":
            try:
                value = float(value) if "." in str(value) else int(value)
            except (TypeError, ValueError):
                raise RuntimeErrorResponse("validation_failed", "数值单元格需要有效数字", "invalid_number")
        command_id = "mac-edit-" + secrets.token_hex(6)
        if value_type == "text":
            result = session.set_cell_value(cell, str(value), "text", command_id=command_id)
        else:
            result = session.edit_cell(cell, str(value), command_id=command_id)
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "validation_failed"),
                                       result.get("error", {}).get("message", "表格编辑失败"),
                                       details=result.get("error", {}).get("details"))
        self._mark_grid_draft(role)
        self._stats_sync(run=True)
        self._document_publish_current()
        return {"edit": result, "grid": self.grid_view(role), "stats": self.stats_view()}

    def _mark_grid_draft(self, role, *, save_state=True):
        rel = self.grid_rel_by_role.get(role)
        if not rel:
            return
        result = export_xlsx(self.grid_sessions[role].snapshot(), "xlsx")
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "unsupported_capability"),
                                       result.get("error", {}).get("message", "XLSX 导出失败"),
                                       details=result.get("error", {}).get("details"))
        self.drafts[rel] = result["bytes"]
        self.confirmed.pop(rel, None)
        self.confirmed_paths.pop(rel, None)
        target = self.draft_paths.get(rel) or WORKSPACE_DIR + "/drafts/" + _sha(rel.encode("utf-8")) + ".draft"
        self._write_private(target, result["bytes"])
        self.draft_paths[rel] = target
        self.save_stage = "draft"
        if save_state:
            self._save_workspace_state()

    def stats_view(self):
        result = self.paper_result()
        exp, exp_rows = self._grid_values("experiment")
        ctrl, ctrl_rows = self._grid_values("control")
        group_summaries = [{"name": g["name"], "n": len(g["values"]),
                            "mean": sum(g["values"]) / len(g["values"]) if g["values"] else None,
                            "sd": self._sample_sd(g["values"])} for g in self.stats_groups]
        image_rows = self._measurement_rows() if self.stats_source == "image" else []
        modes = sorted({r["mode"] for r in image_rows if r.get("mode")})
        mode_rows = [r for r in image_rows if r.get("mode") == self.stats_mode]
        metrics = sorted({str(r["primaryMetric"]) for r in mode_rows if r.get("primaryMetric")})
        timepoints = sorted({str(r["timepoint"]) for r in mode_rows if r.get("timepoint")})
        channels = sorted({str(r["channel"]) for r in mode_rows if r.get("channel")})
        binding = self.workbench.state["paperBinding"] if getattr(self,"workbench",None) else {}
        error = self.stats_error
        if binding.get("analysisId"):
            error = ({"reason": "analysis_not_ready", "message": "Prism 分析已失效，请检查数据并重算"}
                     if binding["stale"] else None)
        return {"available": bool(result and result.get("ok")), "welch": self.welch, "prismSummary": binding,
                "legacyResult": self.analysis_result, "legacyError": self.stats_error,
                "source": self.stats_source, "mode": self.stats_mode, "metric": self.stats_metric,
                "timepoint": self.stats_timepoint,
                "wbMeta": summarize_wb_blots(self._measurement_rows()),
                "result": result, "error": error,
                "experiment": exp_rows, "control": ctrl_rows,
                "imageRows": image_rows, "groups": group_summaries,
                "svg": self.stats_svg,
                "options": {"modes": modes, "metrics": metrics, "timepoints": timepoints,
                            "channels": channels},
                "summary": {"experimentN": len(exp), "controlN": len(ctrl),
                            "groupCount": len(group_summaries),
                            "meanExperiment": result.get("values", {}).get("mean1") if result else None,
                            "sdExperiment": result.get("values", {}).get("sd1") if result else None,
                            "meanControl": result.get("values", {}).get("mean2") if result else None,
                            "sdControl": result.get("values", {}).get("sd2") if result else None,
                            "selection": {"mode": self.stats_mode, "metric": self.stats_metric,
                                          "timepoint": self.stats_timepoint,
                                          "channel": self.stats_channel}}}

    def stats_set_welch(self, value, legacy_only=False):
        self.welch = bool(value)
        current = self.paper_result()
        if not legacy_only and current and current.get("analysisId") and current["method"] in ("ttest_independent","ttest_welch"):
            self.prism_call("prism.analysis.run", dict(analysisId=current["analysisId"],tableId=current["tableId"],
                test="ttest_welch" if self.welch else "ttest_independent",
                params=dict(current["parameters"], equalVariance=not self.welch)))
        self._stats_sync(run=True)
        self._document_publish_current()
        return self.stats_view()

    def stats_configure(self, source=None, mode=None, metric=None, timepoint=None, channel=None, keep_binding=False):
        if source is not None:
            if source not in ("image", "workbook"):
                raise RuntimeErrorResponse("validation_failed", "未知统计数据源", "invalid_stats_source",
                                           {"source": source})
            if self.workbench and not keep_binding and self.workbench.state["paperBinding"].get("analysisId"):
                self.prism_call("legacy", {})
            self.stats_source = source
        if mode is not None:
            self.stats_mode = str(mode) or None
        if metric is not None:
            self.stats_metric = str(metric) or None
        if timepoint is not None:
            self.stats_timepoint = str(timepoint) or None
        if channel is not None:
            self.stats_channel = str(channel) or None
        self._stats_sync(run=True)
        self._document_publish_current()
        if self.project_root:
            self._save_workspace_state()
        return self.stats_view()

    def measurement_delete(self, row_id, project_id=None, *, staged=False):
        session = self.grid_sessions.get("wb")
        if not session:
            raise RuntimeErrorResponse("not_found", "测量工作簿尚未打开", "workbook_not_open")
        if project_id is not None and project_id != self.project_id:
            raise RuntimeErrorResponse("validation_failed", "项目已切换，请刷新记录", "project_changed")
        if not isinstance(row_id, str) or not row_id.strip() or len(row_id) > 256 or not row_id.isprintable():
            raise RuntimeErrorResponse("validation_failed", "测量编号无效", "invalid_measurement_id")
        sheet = session.snapshot()["sheets"][0]
        cells = sheet["cells"]
        matches = [int(addr[1:]) for addr, rec in cells.items()
                   if re.fullmatch(r"A[0-9]+", addr) and self._record_value(rec) == row_id]
        if not matches and re.fullmatch(r"measure-(?:[0-9]{6,}|[0-9a-f]{16})", row_id):
            return {"alreadyAbsent": True, "deletedRowId": None, "grid": self.grid_view("wb"),
                    "stats": self.stats_view(), "project": self.project_summary()}
        if len(matches) != 1 or matches[0] <= 1 or not self._record_value(cells.get(f"F{matches[0]}") or {}):
            raise RuntimeErrorResponse("validation_failed", "测量编号缺失或重复，请刷新核对", "invalid_measurement_id")

        # Include the empty row below the data so one paste also clears the tail.
        first = matches[0]
        last = max(int(re.search(r"[0-9]+$", addr).group()) for addr in cells)
        selection, clipboard = session.selection, session.clipboard
        redo = list(session.redo_stack)
        try:
            if not (session.select_range(f"A{first+1}:AS{last+1}", sheet["name"]).get("ok")
                    and session.copy_selection(sheet["name"]).get("ok")
                    and session.paste_clipboard(f"A{first}", sheet["name"],
                                                command_id="measurement-delete-" + secrets.token_hex(5)).get("ok")):
                raise RuntimeErrorResponse("validation_failed", "测量记录无法移动", "measurement_shift_failed")
        finally:
            session.selection, session.clipboard = selection, clipboard

        if staged:
            return
        rel = self.grid_rel_by_role["wb"]
        previous = self.drafts.get(rel)
        stage = self.save_stage
        confirmed = self.confirmed.get(rel), self.confirmed_paths.get(rel)
        try:
            self._mark_grid_draft("wb")
            self._stats_sync(run=True)
            self._document_publish_current()
            self._save_workspace_state()
        except Exception:
            session.undo()
            session.redo_stack[:] = redo
            self.save_stage = stage
            if previous is None:
                self.drafts.pop(rel, None)
                self.draft_paths.pop(rel, None)
            else:
                self.drafts[rel] = previous
                self._write_private(self.draft_paths[rel], previous)
            for mapping, value in zip((self.confirmed, self.confirmed_paths), confirmed):
                if value is not None:
                    mapping[rel] = value
            self._stats_sync(run=True)
            self._document_publish_current()
            self._save_workspace_state()
            raise
        return {"deletedRowId": row_id, "grid": self.grid_view("wb"), "stats": self.stats_view(),
                "project": self.project_summary()}

    def _open_image_at_rotation(self, rotation_deg, pad_color, channel, profile,
                                restore_calibration=None):
        """Rebuild the selected 8-bit channel from the read-only source at one total angle."""
        angle = float(rotation_deg)
        if not math.isfinite(angle) or abs(angle) > 360.0:
            raise RuntimeErrorResponse("validation_failed", "旋转角度必须在 -360° 到 +360° 之间",
                                       "invalid_rotation_angle", {"rotationDeg": rotation_deg})
        pad = str(pad_color or "FFFFFF").strip().lstrip("#").upper()
        if not re.fullmatch(r"[0-9A-F]{6}", pad):
            raise RuntimeErrorResponse("validation_failed", "补边颜色必须是六位 RGB 十六进制值",
                                       "invalid_pad_color")
        normalized = angle % 360.0
        if math.isclose(normalized, 360.0, abs_tol=1e-9) or math.isclose(normalized, 0.0, abs_tol=1e-9):
            normalized = 0.0
        source = self._project_child(self.image_rel)
        # One immutable selected channel per project. Recheck bytes even for
        # same-name replacements with preserved timestamps.
        key = (source, channel, _sha(source.read_bytes()))
        base = self._rotation_base
        reuse = base and base[0] == key and Path(base[1]).is_file()
        using_base = reuse and (normalized or base[2].get("fromOpen"))
        if using_base:
            prepared_path, prepared = base[1:]
        else:
            prepare = prepare_image_8bit if normalized else prepare_image
            prepared_path, prepared = prepare(source, channel)
        profile_source = None
        opened = None
        rotation_dir = None
        derived_path = prepared_path
        try:
            if prepared["originalSha256"] != key[2] or _sha(source.read_bytes()) != key[2]:
                raise ImageConversionError("source_changed", "图像已变化，请重新打开")
            if normalized != 0.0:
                rotation_dir = tempfile.mkdtemp(prefix="labarchive-image-rotation-")
                rotated = Path(rotation_dir) / "rotated-channel.png"
                quarter_turns = round(normalized / 90.0)
                if _FAST_IMG_OK:
                    image = _PILImage.frombytes("L", (prepared["convertedWidth"], prepared["convertedHeight"]), prepared["pixels8"])
                    image.rotate(-normalized, expand=True, resample=_PILImage.BILINEAR,
                                 fillcolor=round(self._pad_lum8(pad))).save(rotated, compress_level=1)
                elif (quarter_turns % 4) and math.isclose(normalized, quarter_turns * 90.0,
                                                        abs_tol=1e-9):
                    width, height = prepared["convertedWidth"], prepared["convertedHeight"]
                    pixels = prepared["pixels8"]
                    turns = quarter_turns % 4
                    out_width, out_height = ((height, width) if turns in (1, 3)
                                             else (width, height))
                    out = bytearray(out_width * out_height)
                    for y in range(height):
                        for x in range(width):
                            if turns == 1:
                                nx, ny = height - 1 - y, x
                            elif turns == 2:
                                nx, ny = width - 1 - x, height - 1 - y
                            else:
                                nx, ny = y, width - 1 - x
                            out[ny * out_width + nx] = pixels[y * width + x]
                    rotated.write_bytes(_png_gray(out_width, out_height, bytes(out)))
                else:
                    angle_arg = ("%.6f" % normalized).rstrip("0").rstrip(".")
                    proc = subprocess.run(["/usr/bin/sips", "-r", angle_arg, "--padColor", pad,
                                           str(prepared_path), "--out", str(rotated)],
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          text=True, timeout=90)
                    if proc.returncode != 0 or not rotated.is_file():
                        raise ImageConversionError("rotation_failed", "sips 无法生成精细旋转派生图",
                                                   {"exit": proc.returncode,
                                                    "stderr": proc.stderr[-1000:]})
                raw = rotated.read_bytes()
                if len(raw) < 33 or raw[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
                    raise ImageConversionError("rotation_failed", "旋转派生图头无效")
                width, height = struct.unpack_from(">II", raw, 16)
                if not width or not height or width * height > 200_000_000:
                    raise ImageConversionError("rotation_failed", "旋转派生图尺寸无效")
                # Quantify the actual file, independent of display LUT or contrast.
                w, h, pixels = _channel_pixels(_decode_png(raw), "gray")
                if (w, h) != (width, height):
                    raise ImageConversionError("rotation_failed", "派生图尺寸不一致")
                profile_source = dict(width=w, height=h, pixels=pixels)
                derived_path = str(rotated)
            from editors.image import ImageSession
            self._image_index += 1
            opened = ImageSession.open_image_file(self.image_engine, derived_path,
                                                  session_id="mac-image-" + self._session_nonce,
                                                  image_id="image-" + str(self._image_index),
                                                  display_name=Path(self.image_rel).name,
                                                  profile=profile)
            if restore_calibration:
                result = opened.set_calibration(restore_calibration.get("pixelWidth", 1.0),
                                                restore_calibration.get("pixelHeight", 1.0),
                                                restore_calibration.get("unit", "pixel"))
                if not result.get("ok"):
                    raise RuntimeErrorResponse("validation_failed", "无法恢复 ImageJ1 标定",
                                               "image_calibration_restore_failed")
            # Retain the last confirmed ImageJ session until the candidate renders.
            candidate = opened.render_display()
            if not candidate.get("ok"):
                raise RuntimeErrorResponse("validation_failed", "旋转预览生成失败", "preview_failed")
            preview_png = self._display_preview_png(candidate["display"])
            if self.image is not None:
                self.image.close_image()
                self.image = None
            if self.image_conversion_temp:
                shutil.rmtree(self.image_conversion_temp, ignore_errors=True)
            if self.image_rotation_temp:
                shutil.rmtree(self.image_rotation_temp, ignore_errors=True)
            self.image = opened
            self.image_profile = profile
            self.image_channel = channel
            self.image_source_sha256 = prepared.get("originalSha256")
            self.image_conversion = prepared.get("conversion")
            self.image_precision_limit = prepared.get("precisionLimit")
            self.image_quant_path = Path(derived_path)
            if base and not reuse:
                dispose_prepared(base[2])
                self._rotation_base = None
            if "pixels8" in prepared:
                self._rotation_base = (key, prepared_path, prepared)
                if not normalized:
                    profile_source = dict(width=prepared["convertedWidth"], height=prepared["convertedHeight"],
                                          pixels=prepared["pixels8"])
                self.image_conversion_temp = None
            else:
                self.image_conversion_temp = prepared.get("temporaryDirectory")
            self.image_rotation_temp = rotation_dir
            self.image_rotation_deg = angle
            self.image_rotation_normalized_deg = normalized
            self.image_pad_color = pad
            self.image_threshold_result = None
            self.image_profile_result = None
            self.image_profile_source = profile_source
            self.image_profile_sequence += 1
            self.transwell_particles = []
            self.transwell_manual = []
            return self._image_preview_response(candidate, preview_png)
        except Exception:
            if opened is not None and opened is not self.image:
                opened.close_image()
            if not using_base:
                dispose_prepared(prepared)
            if rotation_dir:
                shutil.rmtree(rotation_dir, ignore_errors=True)
            raise

    def image_open(self, rel=None, channel="gray", profile=None, rotation_deg=None, pad_color=None):
        self._require_project()
        previous_rel = self.image_rel
        previous_calibration = (dict(self.image.calibration)
                                if self.image is not None and (rel is None or rel == previous_rel) else None)
        previous_profile = (getattr(self.image, "profile_id", None)
                            if self.image is not None and (rel is None or rel == previous_rel) else None)
        if rel:
            if Path(rel).suffix.lower() not in (".png", ".tif", ".tiff", ".jpg", ".jpeg"):
                raise RuntimeErrorResponse("unsupported_capability", "图像定量仅接受 PNG/TIFF/JPG 图像",
                                           "unsupported_image_format", {"path": rel})
            self._project_child(rel)
        if not (rel or previous_rel):
            raise RuntimeErrorResponse("not_found", "项目中没有可打开的 PNG/TIFF/JPG 图像",
                                       "image_not_found", recoverable=True, actions=["open"])
        if channel not in ("gray", "r", "g", "b"):
            raise RuntimeErrorResponse("validation_failed", "通道必须为灰阶、R、G 或 B", "invalid_channel")
        profile = profile or previous_profile or "imagej-classic"
        if profile not in ("imagej-classic", "fiji"):
            raise RuntimeErrorResponse("validation_failed", "未知 ImageJ 显示配置", "invalid_image_profile",
                                       {"profile": profile})
        same_image = not rel or rel == previous_rel
        target_rotation = (self.image_rotation_deg if same_image and rotation_deg is None
                           else float(rotation_deg or 0.0))
        target_pad = pad_color or (self.image_pad_color if same_image else "FFFFFF")
        try:
            self.image_rel = rel or previous_rel
            response = self._open_image_at_rotation(target_rotation, target_pad, channel, profile, previous_calibration)
            self.image_threshold_result = None
        except ImageConversionError as exc:
            self.image_rel = previous_rel
            raise RuntimeErrorResponse("unsupported_capability", str(exc), exc.reason, exc.details,
                                       recoverable=True, actions=["reselect"])
        except Exception as exc:
            self.image_rel = previous_rel
            raise RuntimeErrorResponse("internal_error", "ImageJ1 无头读取失败；原图未改动",
                                       "imagej_open_failed", {"path": self.image_rel,
                                                                "detail": str(exc),
                                                                "degraded": True})
        return response

    def _display_preview_png(self, preview):
        """Turn ImageJ's raw 8/16-bit preview buffer into a genuine PNG.

        ImageJHelper has already applied any 90/180/270 degree rotation to the
        pixel buffer and returns the resulting display width/height. The PNG
        encoder must therefore use those dimensions without rotating twice.
        Sixteen-bit output is ImageJ big-endian uint16; the display-only PNG
        uses the high byte as its 8-bit presentation value.
        """
        preview_path = Path(preview.get("previewPath") or "")
        if not preview_path.is_file():
            raise RuntimeErrorResponse("not_found", "ImageJ1 预览像素文件缺失", "preview_file_missing")
        raw = preview_path.read_bytes()
        if _sha(raw) != preview.get("previewSha256"):
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 预览原始像素散列不匹配",
                                       "preview_pixel_hash_mismatch")
        width, height = int(preview.get("width", 0)), int(preview.get("height", 0))
        output_depth = int(preview.get("outputBitDepth", 0))
        if width < 1 or height < 1 or width * height > 200_000_000:
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 预览尺寸无效", "invalid_preview_dimensions",
                                       {"width": width, "height": height})
        pixel_count = width * height
        if output_depth == 8:
            if len(raw) != pixel_count:
                raise RuntimeErrorResponse("validation_failed", "8-bit 预览字节数与尺寸不匹配",
                                           "preview_length_mismatch",
                                           {"expectedBytes": pixel_count, "actualBytes": len(raw)})
            pixels8 = raw
        elif output_depth == 16:
            if len(raw) != pixel_count * 2:
                raise RuntimeErrorResponse("validation_failed", "16-bit 预览字节数与尺寸不匹配",
                                           "preview_length_mismatch",
                                           {"expectedBytes": pixel_count * 2, "actualBytes": len(raw)})
            pixels8 = raw[::2]
        else:
            raise RuntimeErrorResponse("unsupported_capability", "ImageJ1 预览位深只支持 8/16-bit",
                                       "unsupported_preview_bit_depth", {"outputBitDepth": output_depth})
        png = self._fast_png_gray(width, height, pixels8)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeErrorResponse("internal_error", "预览 PNG 编码器没有生成 PNG 签名",
                                       "preview_png_encode_failed")
        return png

    def _image_preview_response(self, preview=None, preview_png=None):
        preview = preview or self.image.render_display()
        self.image_preview = preview
        if not preview.get("ok"):
            return {"path": self.image_rel, "summary": self.image.summary(),
                    "previewError": preview.get("error"), "engine": "ImageJ1", "degraded": True}
        display = preview.get("display") or {}
        preview_png = preview_png or self._display_preview_png(display)
        width, height = int(display["width"]), int(display["height"])
        return {"path": self.image_rel, "summary": self.image.summary(),
                "previewDataURL": "data:image/png;base64," + base64.b64encode(preview_png).decode("ascii"),
                "previewSha256": display.get("previewSha256"),
                "previewPNGsha256": _sha(preview_png),
                "previewWidth": width, "previewHeight": height,
                "previewRotation": self.image_rotation_deg,
                "rotationNormalizedDeg": self.image_rotation_normalized_deg,
                "padColor": self.image_pad_color,
                "rotationAppliedToPixels": True,
                "previewOutputBitDepth": display.get("outputBitDepth", 8),
                "previewRawPixelHash": display.get("rawPixelHash"),
                "displayState": self.image.display_state(),
                "profile": self.image.profile_id,
                "engine": "ImageJ1",
                "imagejVersion": self.image.measurement_engine_info.get("imagejVersion"),
                "originalSha256": self.image_source_sha256, "channel": self.image_channel,
                "conversion": self.image_conversion, "precisionLimit": self.image_precision_limit,
                "degraded": False}

    def image_set_display(self, params):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        params = params if isinstance(params, dict) else {}
        if params.get("reset"):
            result = self.image.reset_display()
            if not result.get("ok"):
                error = result.get("error") or {}
                raise RuntimeErrorResponse(error.get("code", "validation_failed"),
                                           error.get("message", "重置图像显示失败"),
                                           error.get("reason"), error.get("details"))
        elif params.get("windowLow") is not None or params.get("windowHigh") is not None:
            result = self.image.set_display_window(float(params.get("windowLow", 0)),
                                                   float(params.get("windowHigh", self.image._max_value())))
            if not result.get("ok"):
                error = result.get("error") or {}
                raise RuntimeErrorResponse(error.get("code", "validation_failed"),
                                           error.get("message", "显示窗宽设置失败"),
                                           error.get("reason"), error.get("details"))
        if params.get("brightness") is not None or params.get("contrast") is not None:
            result = self.image.set_brightness_contrast(params.get("brightness"), params.get("contrast"))
            if not result.get("ok"):
                error = result.get("error") or {}
                raise RuntimeErrorResponse(error.get("code", "validation_failed"),
                                           error.get("message", "显示亮度/对比度设置失败"),
                                           error.get("reason"), error.get("details"))
        if params.get("rotationDeg") is not None or params.get("rotation") is not None:
            target = params.get("rotationDeg", params.get("rotation"))
            calibration = dict(self.image.calibration)
            try:
                response = self._open_image_at_rotation(target, params.get("padColor", self.image_pad_color),
                                             self.image_channel, self.image_profile, calibration)
            except (ValueError, TypeError) as exc:
                raise RuntimeErrorResponse("validation_failed", "旋转角度无效", "invalid_rotation_angle",
                                           {"detail": str(exc)})
            except ImageConversionError as exc:
                raise RuntimeErrorResponse("unsupported_capability", str(exc), exc.reason, exc.details,
                                           recoverable=True, actions=["retry"])
            except RuntimeErrorResponse:
                raise
            except Exception as exc:
                raise RuntimeErrorResponse("internal_error", "旋转派生图重载失败；原图未改动",
                                           "rotation_reload_failed", {"detail": str(exc)})
            return response
        return self._image_preview_response()

    def _profile_pixel_buffer(self):
        path = Path(self.image_quant_path or "")
        if not path.is_file():
            raise RuntimeErrorResponse("not_found", "当前图像派生文件已失效", "image_pixels_missing")
        temporary = None
        try:
            if _FAST_IMG_OK:
                with _PILImage.open(path) as im:
                    if im.mode == "L":
                        return im.width, im.height, im.tobytes()
            raw = path.read_bytes()
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                temporary = tempfile.mkdtemp(prefix="labarchive-profile-decode-")
                decoded_path = Path(temporary) / "decoded.png"
                proc = subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(path), "--out",
                                       str(decoded_path)], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, timeout=90)
                if proc.returncode != 0 or not decoded_path.is_file():
                    raise RuntimeErrorResponse("unsupported_capability", "无法解码当前图像通道用于波峰分析",
                                               "profile_decode_failed", {"exit": proc.returncode})
                raw = decoded_path.read_bytes()
            decoded = _decode_png(raw)
            width, height, pixels = _channel_pixels(decoded, "gray")
            return width, height, pixels
        except ImageConversionError as exc:
            raise RuntimeErrorResponse("unsupported_capability", str(exc), exc.reason, exc.details)
        finally:
            if temporary:
                shutil.rmtree(temporary, ignore_errors=True)

    def _check_profile_source(self):
        if self.image and _sha(self._project_child(self.image_rel).read_bytes()) != self.image_source_sha256:
            self.image_profile_source = self.image_profile_result = None
            raise RuntimeErrorResponse("conflict", "图像已变化，请重新打开", "stale_profile")

    def _analyze_current_profile(self, options, profile_id=None):
        self._check_profile_source()
        if self.image_profile_source is None:
            width, height, pixels = self._profile_pixel_buffer()
            self.image_profile_source = {"width": width, "height": height, "pixels": pixels}
        source = self.image_profile_source
        try:
            result = analyze_pixels(source["width"], source["height"], source["pixels"],
                                    roi=options.get("roi"), projection_cache=source.setdefault("_projection", {}), polarity=options.get("polarity", "dark_bands"),
                                    axis=options.get("axis", "auto"),
                                    smoothing=options.get("smoothing", 3),
                                    sensitivity=options.get("sensitivity", 0.65),
                                    min_prominence=options.get("minProminence", 0),
                                    min_peak_distance=options.get("minPeakDistance", 0),
                                    baseline=options.get("baseline", "local"),
                                    boundaries=options.get("boundaries"),
                                    band_metadata=options.get("bandMetadata"),
                                    reference_peak=options.get("referencePeak", None))
        except (ValueError, TypeError, OverflowError) as exc:
            raise RuntimeErrorResponse("validation_failed", "波峰分析参数无效", "invalid_profile_parameters",
                                       {"detail": str(exc)})
        if profile_id is None:
            self.image_profile_sequence += 1
            profile_id = "gel-%s-%d" % (self._session_nonce, self.image_profile_sequence)
        result.update({"profileId": profile_id, "rotationDeg": self.image_rotation_deg,
                       "originalSha256": self.image_source_sha256, "channel": self.image_channel,
                       "imageRel": self.image_rel,
                       "sensitivity": float(options.get("sensitivity", 0.65)),
                       "minProminence": float(options.get("minProminence", 0.0)),
                       "minPeakDistance": int(options.get("minPeakDistance", 0) or 0)})
        self.image_profile_result = result
        return result

    def image_profile_compute(self, params=None):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        params = dict(params or {})
        options = {key: params.get(key) for key in
                   ("roi", "polarity", "axis", "smoothing", "sensitivity", "minProminence",
                    "minPeakDistance", "baseline", "referencePeak", "bandMetadata") if key in params}
        result = self._analyze_current_profile(options)
        return result

    def image_profile_recompute(self, params=None):
        params = dict(params or {})
        current = self.image_profile_result or {}
        if not current or params.get("profileId") != current.get("profileId"):
            raise RuntimeErrorResponse("conflict", "图像或波峰结果已变化，请重新扫描", "stale_profile")
        options = {key: current.get(key) for key in
                   ("roi", "polarity", "axis", "smoothing", "sensitivity", "minProminence",
                    "minPeakDistance", "baseline", "referencePeak")}
        # Keep user-facing source options alongside the result arrays.
        options.update({key: current.get(key) for key in ("smoothing", "polarity", "axis", "baseline")})
        for key in ("boundaries", "bandMetadata", "baseline", "referencePeak"):
            if key in params:
                options[key] = params[key]
        return self._analyze_current_profile(options, current["profileId"])

    def image_measure_batch(self, params=None):
        self._check_profile_source()
        params = dict(params or {})
        profile = self.image_profile_result or {}
        if (not self.image or not profile or params.get("profileId") != profile.get("profileId") or
                profile.get("originalSha256") != self.image_source_sha256 or
                float(profile.get("rotationDeg", 0.0)) != float(self.image_rotation_deg)):
            raise RuntimeErrorResponse("conflict", "波峰结果与当前图像不一致，请重新扫描", "stale_profile")
        requested = params.get("bands") or []
        selected = {int(item.get("number")): item for item in requested
                    if isinstance(item, dict) and item.get("number") is not None}
        profile_bands = {int(item["number"]): item for item in profile.get("bands", [])}
        reference = params["referencePeak"] if "referencePeak" in params else profile.get("referencePeak")
        if reference in ("", 0, "0"):
            reference = None
        if reference is not None:
            reference = int(reference)
            if reference not in profile_bands:
                raise RuntimeErrorResponse("validation_failed", "请选择有效内参峰", "invalid_reference_peak")
        ref_area = profile_bands[reference]["netArea"] if reference is not None else None
        chosen = []
        for number, band in profile_bands.items():
            meta = selected.get(number) or {}
            if not meta.get("included", band.get("included", True)):
                continue
            band = dict(band)
            band["relativeRatio"] = safe_relative_ratio(band["netArea"], ref_area) if ref_area is not None else None
            band["group"] = str(meta.get("group", band.get("group") or params.get("group") or "实验组")).strip()
            band["label"] = str(meta.get("label", band.get("label") or "条带%d" % number)).strip()
            if not band["label"]:
                band["label"] = "条带%d" % number
            if not band["group"]:
                raise RuntimeErrorResponse("validation_failed", "每个纳入的波峰必须指定分组",
                                           "profile_group_required", {"peak": number})
            chosen.append(band)
        if not chosen:
            raise RuntimeErrorResponse("validation_failed", "请至少选择一个波峰写入", "no_selected_peaks")
        if self.image_source_sha256 != _sha(self._project_child(self.image_rel).read_bytes()):
            raise RuntimeErrorResponse("conflict", "原图内容已变化，拒绝写入旧波峰结果", "source_image_changed")
        blot_id = str(params.get("blotId") or "").strip()
        protein_name = str(params.get("proteinName") or "").strip()
        protein_role = str(params.get("proteinRole") or "").strip().lower()
        if protein_role and protein_role not in ("target", "internal"):
            raise RuntimeErrorResponse("validation_failed", "条带角色必须是目的蛋白或内参", "invalid_protein_role")
        replace_existing = bool(params.get("replaceExistingProtein"))
        conflict_policy = str(params.get("conflictPolicy") or "").strip().lower()
        replaced_row_ids = []
        if blot_id and protein_name:
            existing_rows = self._measurement_rows()
            conflicts = find_existing_blot_protein_rows(existing_rows, blot_id, protein_name)
            if conflicts:
                if replace_existing or conflict_policy == "replace":
                    replaced_row_ids = [r["rowId"] for r in conflicts if r.get("rowId")]
                elif conflict_policy == "new_blot":
                    blot_id = next_blot_id(existing_rows)
                else:
                    return {
                        "conflict": True,
                        "reason": "wb_protein_conflict",
                        "blotId": blot_id,
                        "proteinName": protein_name,
                        "existingCount": len(conflicts),
                        "suggestedNewBlotId": next_blot_id(existing_rows),
                        "message": "「%s」中已存在「%s」的 %d 条旧记录，请选择覆盖更新或另存为新膜组。" % (
                            blot_id, protein_name, len(conflicts)),
                    }
        pending = []
        area_width = profile["roi"]["width"]
        area_height = profile["roi"]["height"]
        for seq_idx, band in enumerate(chosen, 1):
            meta = selected.get(int(band["number"])) or {}
            raw_lane = meta.get("laneIndex")
            try:
                lane_index = int(raw_lane) if raw_lane not in (None, "") else seq_idx
            except (TypeError, ValueError):
                raise RuntimeErrorResponse("validation_failed", "泳道号必须为正整数", "invalid_lane_index")
            if lane_index <= 0:
                raise RuntimeErrorResponse("validation_failed", "泳道号必须为正整数", "invalid_lane_index")
            length = max(1, int(band["right"]) - int(band["left"]))
            area_px = length * (area_height if profile["axis"] == "x" else area_width)
            group = band["group"]
            data = {"mode": "wb", "group": group,
                    "sample": params.get("sample", "视野1"),
                    "timepoint": params.get("timepoint", "0h"), "channel": self.image_channel,
                    "roiType": "gel-profile-peak", "areaPx": area_px,
                    "backgroundMean": (float(band["baselineStart"]) + float(band["baselineEnd"])) / 2.0,
                    "netIntDen": band["netArea"], "referenceValue": ref_area,
                    "ratio": band["relativeRatio"], "included": True,
                    "primaryMetric": "peakAUC", "primaryValue": band["netArea"],
                    "unit": "intensity·px²", "originalSha256": self.image_source_sha256,
                    "method": "ImageJ1 2D Net IntDen (Gel Lane Profile * ROI cross-section; matches ImageJ1 Net IntDen)",
                    "imageFile": Path(self.image_rel).name,
                    "roiId": "%s#%d" % (profile["profileId"], band["number"]),
                    "mean": (band["netArea"] / area_px if area_px else None),
                    "intDen": band["totalArea"], "rotationDeg": self.image_rotation_deg,
                    "peakPolarity": profile["polarity"], "peakLeft": band["left"],
                    "peakRight": band["right"], "peakAUC": band["netArea"],
                    "peakTotalArea": band["totalArea"], "peakHeight": band["peakHeight"],
                    "peakAreaPct": band["areaPct"], "relativePeakRatio": band["relativeRatio"],
                    "peakBaselineStart": band["baselineStart"], "peakBaselineEnd": band["baselineEnd"],
                    "profileAxis": profile["axis"], "label": band["label"],
                    "laneIndex": lane_index if (blot_id or protein_name or raw_lane not in (None, "")) else None,
                    "proteinRole": protein_role or None,
                    "proteinName": protein_name or None,
                    "blotId": blot_id or None}
            pending.append(data)
        saved_rows = self._append_rows(pending, replaced_row_ids)
        self._mark_grid_draft("wb")
        self.image_batch_undo_rows = [item["rowId"] for item in saved_rows]
        self.stats_wb_pair = None
        self.stats_source, self.stats_mode, self.stats_metric = "image", "wb", "peakAUC"
        self.stats_timepoint, self.stats_channel = str(params.get("timepoint", "0h")), self.image_channel
        self._stats_sync(run=True)
        self._document_publish_current()
        self._save_workspace_state()
        return {"rowIds": self.image_batch_undo_rows, "count": len(saved_rows),
                "replacedCount": len(replaced_row_ids),
                "blotId": blot_id or None, "proteinName": protein_name or None,
                "proteinRole": protein_role or None,
                "wbMeta": summarize_wb_blots(self._measurement_rows()),
                "grid": self.grid_view("wb"), "stats": self.stats_view(),
                "document": self.document_view() if self.document else None, "profileId": profile["profileId"]}

    def _wb_thumbnail_data_url(self, image_file, sha_hint="", max_width=640):
        if not image_file or not self.project_path:
            return None
        root = Path(self.project_path)
        candidate = None
        fallback = None
        for entry in self.project_files().get("files", []):
            rel = entry.get("path") or ""
            p = root / rel
            if p.name == image_file and p.is_file() and not p.is_symlink():
                if sha_hint:
                    try:
                        if _sha(p.read_bytes()) == sha_hint:
                            candidate = p
                            break
                    except OSError:
                        pass
                if fallback is None:
                    fallback = p
        target = candidate or fallback
        if target is None:
            return None
        meta = None
        try:
            _, meta = prepare_image_8bit(target, channel="gray")
            w, h = int(meta["convertedWidth"]), int(meta["convertedHeight"])
            px = meta["pixels8"]
            if w > max_width:
                scale = max_width / float(w)
                nw = max(1, int(round(w * scale)))
                nh = max(1, int(round(h * scale)))
                small = bytearray(nw * nh)
                for y in range(nh):
                    sy = min(h - 1, int(y * h / nh))
                    row_off = sy * w
                    dst_off = y * nw
                    for x in range(nw):
                        sx = min(w - 1, int(x * w / nw))
                        small[dst_off + x] = px[row_off + sx]
                w, h, px = nw, nh, bytes(small)
            png = _png_gray(w, h, px)
            return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        except Exception:
            return None
        finally:
            if meta is not None:
                try:
                    dispose_prepared(meta)
                except Exception:
                    pass

    def image_wb_pair_preview(self, params=None):
        self._require_project()
        params = dict(params or {})
        rows = self._measurement_rows()
        summary = summarize_wb_blots(rows)
        if not params.get("targetProtein") or not params.get("internalProtein"):
            return {"ok": False, "error": "", "pairs": [], "diagnostics": {"warnings": []},
                    "wbBlots": summary["wbBlots"], "wbSuggestedPairs": summary["wbSuggestedPairs"],
                    "blotLaneTemplates": summary["blotLaneTemplates"]}
        paired = pair_normalize_wb(rows, params)
        paired["wbBlots"] = summary["wbBlots"]
        paired["wbSuggestedPairs"] = summary["wbSuggestedPairs"]
        paired["blotLaneTemplates"] = summary["blotLaneTemplates"]
        if params.get("includeThumbnails"):
            paired["targetThumbnailURL"] = self._wb_thumbnail_data_url(
                paired.get("targetImageFile"), paired.get("targetOriginalSha256"))
            paired["internalThumbnailURL"] = self._wb_thumbnail_data_url(
                paired.get("internalImageFile"), paired.get("internalOriginalSha256"))
        return paired

    @staticmethod
    def _fast_png_gray(w, h, pixels8):
        if _FAST_IMG_OK:
            arr = _np.frombuffer(pixels8, dtype=_np.uint8).reshape((int(h), int(w)))
            buf = io.BytesIO()
            _PILImage.fromarray(arr).save(buf, format="PNG", compress_level=1)
            return buf.getvalue()
        return _png_gray(w, h, pixels8)

    @staticmethod
    def _pad_lum8(pad_hex):
        p = (pad_hex or "FFFFFF").strip().lstrip("#").upper()
        if len(p) == 6:
            return 0.2126 * int(p[0:2], 16) + 0.7152 * int(p[2:4], 16) + 0.0722 * int(p[4:6], 16)
        return 255.0

    @staticmethod
    def _rotate_box_center(cx, cy, old_w, old_h, new_w, new_h, delta_deg):
        rad = math.radians(float(delta_deg))
        c, s = math.cos(rad), math.sin(rad)
        dx = float(cx) - (float(old_w) - 1.0) / 2.0
        dy = float(cy) - (float(old_h) - 1.0) / 2.0
        nx = (float(new_w) - 1.0) / 2.0 + dx * c - dy * s
        ny = (float(new_h) - 1.0) / 2.0 + dx * s + dy * c
        return max(0.0, min(float(new_w) - 1.0, nx)), max(0.0, min(float(new_h) - 1.0, ny))

    @staticmethod
    def _fast_decode_gray_native(source, channel):
        if _FAST_IMG_OK and channel == "gray" and Path(source).suffix.lower() in (".png", ".tif", ".tiff"):
            try:
                with _PILImage.open(source) as im:
                    if im.mode == "L":
                        arr = _np.asarray(im, dtype=_np.uint8)
                        if arr.ndim == 2:
                            arr_c = _np.ascontiguousarray(arr)
                            h, w = arr_c.shape
                            return {"width": int(w), "height": int(h), "bitDepth": 8, "maxVal": 255,
                                    "pixelsNative": arr_c.tobytes(), "npArray": arr_c}
                    elif im.mode in ("I;16", "I;16B", "I;16L"):
                        arr = _np.asarray(im, dtype=_np.uint16)
                        if arr.ndim == 2:
                            arr_c = _np.ascontiguousarray(arr)
                            h, w = arr_c.shape
                            px = array.array("H")
                            px.frombytes(arr_c.tobytes())
                            return {"width": int(w), "height": int(h), "bitDepth": 16, "maxVal": 65535,
                                    "pixelsNative": px, "npArray": arr_c}
            except Exception:
                pass
        native = decode_gray_native(source, channel)
        w0, h0 = int(native["width"]), int(native["height"])
        bd0, mv0 = int(native["bitDepth"]), int(native["maxVal"])
        px0 = native["pixelsNative"]
        np0 = None
        if _FAST_IMG_OK:
            if bd0 == 16:
                np0 = _np.frombuffer(px0, dtype=_np.uint16).reshape((h0, w0)).copy()
            else:
                raw_b = px0 if isinstance(px0, (bytes, bytearray)) else bytes(px0)
                np0 = _np.frombuffer(raw_b, dtype=_np.uint8).reshape((h0, w0)).copy()
        return {"width": w0, "height": h0, "bitDepth": bd0, "maxVal": mv0,
                "pixelsNative": px0, "npArray": np0}

    def _wb_slot_load_pixels(self, rel, channel, rotation_deg, pad_color, src_cache=None):
        source = self._project_child(rel)
        if Path(rel).suffix.lower() not in (".png", ".tif", ".tiff", ".jpg", ".jpeg"):
            raise RuntimeErrorResponse("unsupported_capability", "条带图仅支持 PNG/TIFF/JPG", "unsupported_image_format")
        angle = float(rotation_deg or 0.0)
        if not math.isfinite(angle) or abs(angle) > 360.0:
            raise RuntimeErrorResponse("validation_failed", "旋转角度必须在 -360° 到 +360° 之间", "invalid_rotation_angle")
        pad = str(pad_color or "FFFFFF").strip().lstrip("#").upper()
        if not re.fullmatch(r"[0-9A-F]{6}", pad):
            raise RuntimeErrorResponse("validation_failed", "补边颜色无效", "invalid_pad_color")
        normalized = angle % 360.0
        if math.isclose(normalized, 360.0, abs_tol=1e-9) or math.isclose(normalized, 0.0, abs_tol=1e-9):
            normalized = 0.0
        if src_cache and src_cache.get("path") == rel and src_cache.get("channel") == channel:
            cache = src_cache
        else:
            src_sha = _sha(source.read_bytes())
            native = self._fast_decode_gray_native(source, channel)
            cache = {"path": rel, "channel": channel, "srcSha": src_sha,
                     "width": native["width"], "height": native["height"],
                     "bitDepth": native["bitDepth"], "maxVal": native["maxVal"],
                     "pixelsNative": native["pixelsNative"], "npArray": native["npArray"]}
        src_sha = cache["srcSha"]
        w, h = cache["width"], cache["height"]
        bit_depth, max_val = cache["bitDepth"], cache["maxVal"]
        px_native = cache["pixelsNative"]
        np_arr = cache.get("npArray")
        rot_dir = None
        try:
            pixels8 = None
            if normalized != 0.0:
                quarter = round(normalized / 90.0)
                if (quarter % 4) and math.isclose(normalized, quarter * 90.0, abs_tol=1e-9):
                    if _FAST_IMG_OK and np_arr is not None:
                        rarr = _np.ascontiguousarray(_np.rot90(np_arr, k=-(quarter % 4)))
                        h, w = rarr.shape
                        if bit_depth == 16:
                            px_native = array.array("H")
                            px_native.frombytes(rarr.tobytes())
                            pixels8 = (rarr >> 8).astype(_np.uint8).tobytes()
                        else:
                            pixels8 = rarr.tobytes()
                            px_native = pixels8
                    else:
                        w, h, px_native = rotate_native_quarter_turns(w, h, px_native, bit_depth, quarter)
                elif _FAST_IMG_OK and np_arr is not None:
                    lum8 = self._pad_lum8(pad)
                    if bit_depth == 16:
                        pad_f = float(max(0, min(65535, int(round(lum8 * 257.0)))))
                        # Use mode='F' float32 to avoid Pillow I;16 bilinear wrap bug.
                        rf = _PILImage.fromarray(np_arr.astype(_np.float32)).rotate(
                            -normalized, resample=_PIL_BILINEAR, expand=True, fillcolor=pad_f)
                        rarr = _np.clip(_np.rint(_np.asarray(rf)), 0, 65535).astype(_np.uint16)
                        h, w = rarr.shape
                        px_native = array.array("H")
                        px_native.frombytes(rarr.tobytes())
                        pixels8 = (rarr >> 8).astype(_np.uint8).tobytes()
                    else:
                        pad8 = int(max(0, min(255, int(round(lum8)))))
                        r8 = _PILImage.fromarray(np_arr).rotate(
                            -normalized, resample=_PIL_BILINEAR, expand=True, fillcolor=pad8)
                        rarr = _np.asarray(r8, dtype=_np.uint8)
                        h, w = rarr.shape
                        pixels8 = rarr.tobytes()
                        px_native = pixels8
                elif bit_depth == 16:
                    w, h, px_native = rotate_native_bilinear(w, h, px_native, 16, normalized, pad)
                else:
                    rot_dir = tempfile.mkdtemp(prefix="labarchive-wb-slot-")
                    src_tmp = Path(rot_dir) / "src.png"
                    rotated = Path(rot_dir) / "rot.png"
                    write_native_gray_png(src_tmp, w, h, px_native, 8)
                    angle_arg = ("%.6f" % normalized).rstrip("0").rstrip(".")
                    proc = subprocess.run(["/usr/bin/sips", "-r", angle_arg, "--padColor", pad,
                                           str(src_tmp), "--out", str(rotated)],
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=90)
                    if proc.returncode != 0 or not rotated.is_file():
                        raise RuntimeErrorResponse("internal_error", "无法旋转条带图；原图未改动", "slot_rotation_failed")
                    rot_dec = decode_gray_native(rotated, "gray")
                    w, h, px_native = int(rot_dec["width"]), int(rot_dec["height"]), rot_dec["pixelsNative"]
                    bit_depth, max_val = int(rot_dec["bitDepth"]), int(rot_dec["maxVal"])
            if pixels8 is None:
                if _FAST_IMG_OK and bit_depth == 16 and normalized == 0.0 and np_arr is not None:
                    pixels8 = (np_arr >> 8).astype(_np.uint8).tobytes()
                elif bit_depth == 16:
                    pixels8 = bytes(max(0, min(255, int(v) >> 8)) for v in px_native)
                else:
                    pixels8 = px_native if isinstance(px_native, bytes) else bytes(px_native)
            png = self._fast_png_gray(w, h, pixels8)
            return {
                "path": rel, "imageFile": Path(rel).name, "originalSha256": src_sha,
                "channel": channel, "rotationDeg": angle, "padColor": pad,
                "width": w, "height": h, "pixels": pixels8,
                "pixelsNative": px_native, "bitDepth": bit_depth, "maxVal": max_val,
                "srcCache": cache,
                "previewDataURL": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
            }
        finally:
            if rot_dir:
                shutil.rmtree(rot_dir, ignore_errors=True)

    @classmethod
    def _crop_png_data_url(cls, width, height, pixels, roi=None, max_width=1200):
        w, h = int(width), int(height)
        if _FAST_IMG_OK:
            arr = _np.frombuffer(pixels, dtype=_np.uint8).reshape((h, w))
            if roi:
                x0 = max(0, min(w - 1, int(roi.get("x", 0))))
                y0 = max(0, min(h - 1, int(roi.get("y", 0))))
                x1 = max(x0 + 1, min(w, x0 + max(1, int(roi.get("width", w)))))
                y1 = max(y0 + 1, min(h, y0 + max(1, int(roi.get("height", h)))))
                arr = arr[y0:y1, x0:x1]
                h, w = arr.shape
            im = _PILImage.fromarray(arr)
            if w > max_width:
                scale = max_width / float(w)
                nw = max(1, int(round(w * scale)))
                nh = max(1, int(round(h * scale)))
                im = im.resize((nw, nh), _PIL_BILINEAR)
                w, h = nw, nh
            buf = io.BytesIO()
            im.save(buf, format="PNG", compress_level=1)
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), w, h
        if roi:
            x0 = max(0, min(w - 1, int(roi.get("x", 0))))
            y0 = max(0, min(h - 1, int(roi.get("y", 0))))
            x1 = max(x0 + 1, min(w, x0 + max(1, int(roi.get("width", w)))))
            y1 = max(y0 + 1, min(h, y0 + max(1, int(roi.get("height", h)))))
            cw, ch = x1 - x0, y1 - y0
            buf = bytearray(cw * ch)
            for dy in range(ch):
                src_off = (y0 + dy) * w + x0
                dst_off = dy * cw
                buf[dst_off:dst_off + cw] = pixels[src_off:src_off + cw]
            w, h, px = cw, ch, bytes(buf)
        else:
            px = pixels
        if w > max_width:
            scale = max_width / float(w)
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            small = bytearray(nw * nh)
            for y in range(nh):
                sy = min(h - 1, int(y * h / nh))
                roff = sy * w
                doff = y * nw
                for x in range(nw):
                    sx = min(w - 1, int(x * w / nw))
                    small[doff + x] = px[roff + sx]
            w, h, px = nw, nh, bytes(small)
        png = _png_gray(w, h, px)
        return "data:image/png;base64," + base64.b64encode(png).decode("ascii"), w, h

    @staticmethod
    def _measure_custom_boxes_fast(w, h, pixels_native, roi, polarity, bit_depth, max_val,
                                   box_w, box_h, bg_band_px, bg_method, smoothing,
                                   custom_boxes, first_lane_marker=False):
        """Fast custom-box integration reusing wb_box_quant.measure_box_with_ring without full analyze_pixels."""
        if roi:
            rx = max(0, min(w - 1, int(roi.get("x", 0))))
            ry = max(0, min(h - 1, int(roi.get("y", 0))))
            rw = max(1, min(w - rx, int(roi.get("width", w - rx))))
            rh = max(1, min(h - ry, int(roi.get("height", h - ry))))
        else:
            rx, ry, rw, rh = 0, 0, w, h
        use_roi = {"x": rx, "y": ry, "width": rw, "height": rh}
        bg_px = max(1, min(64, int(round(bg_band_px if bg_band_px is not None else 8))))
        bg_m = "ring_median" if bg_method == "ring_median" else "ring_mean"
        clean_cb = sorted(
            [cb for cb in custom_boxes if isinstance(cb, dict) and "cx" in cb and "cy" in cb],
            key=lambda cb: float(cb["cx"]),
        )
        raw_centers = []
        est_fwhms = []
        need_h = not (box_h is not None and int(box_h) > 0)
        for cb in clean_cb:
            cx_v = max(rx + 1, min(rx + rw - 1, float(cb["cx"])))
            cy_v = max(ry + 1, min(ry + rh - 1, float(cb["cy"])))
            raw_centers.append((cx_v, cy_v))
            if need_h:
                _, fh = _vertical_track_and_fwhm(w, h, pixels_native, cx_v, ry, ry + rh, 8, polarity, max_val)
                est_fwhms.append(fh)
        if raw_centers:
            if not need_h:
                uni_h = max(6, min(h, int(round(box_h))))
            else:
                med_fwhm = sorted(est_fwhms)[len(est_fwhms) // 2] if est_fwhms else 12.0
                min_enclose = int(round(med_fwhm * 1.35))
                desired_h = max(min_enclose, min(int(round(med_fwhm * 2.5)), max(56, min_enclose)))
                max_fit_h = max(18, rh - 2) if rh > 24 else rh
                uni_h = max(18, min(min(h, max_fit_h), desired_h))
            if box_w is not None and int(box_w) > 0:
                uni_w = max(6, min(w, int(round(box_w))))
            else:
                min_sp = (max(12.0, min(raw_centers[i + 1][0] - raw_centers[i][0] for i in range(len(raw_centers) - 1)))
                          if len(raw_centers) >= 2 else float(rw))
                uni_w = max(14, min(w, int(round(min_sp * 0.72))))
        else:
            uni_w = max(6, min(w, int(round(box_w or 40))))
            uni_h = max(6, min(h, int(round(box_h or 26))))
        tilt_deg = _estimate_tilt_deg(raw_centers)
        suggested_rot = round(-tilt_deg, 2) if abs(tilt_deg) >= 0.3 else 0.0
        bands = []
        total_net = 0.0
        for idx, (cx_v, cy_v) in enumerate(raw_centers, 1):
            bx = max(0, min(max(0, w - uni_w), int(round(cx_v - uni_w / 2.0))))
            by = max(0, min(max(0, h - uni_h), int(round(cy_v - uni_h / 2.0))))
            m = measure_box_with_ring(
                w, h, pixels_native,
                {"x": bx, "y": by, "width": uni_w, "height": uni_h},
                polarity=polarity, bg_band_px=bg_px, bg_method=bg_m, max_val=max_val,
            )
            total_net += m["netIntDen"]
            norm_cx = (cx_v - rx) / float(max(1, rw))
            bands.append({
                "number": idx, "left": bx, "right": bx + uni_w - 1,
                "cx": round(cx_v, 1), "cy": round(cy_v, 1), "normCx": round(norm_cx, 4),
                "box": m["box"], "upperRing": m["upperRing"], "lowerRing": m["lowerRing"],
                "boxArea": m["boxArea"], "rawIntDen": m["rawIntDen"], "totalArea": m["rawIntDen"],
                "netArea": m["netIntDen"], "netIntDen": m["netIntDen"],
                "signedNetIntDen": m["signedNetIntDen"],
                "bgMean": m["bgMean"], "bgRawMean": m["bgRawMean"],
                "baselineStart": m["bgMean"], "baselineEnd": m["bgMean"],
                "peakHeight": m["peakHeight"],
                "saturatedCount": m["saturatedCount"], "saturatedPct": m["saturatedPct"],
                "saturatedWarning": m["saturatedWarning"], "edgeClamped": m["edgeClamped"],
                "relativeRatio": None, "areaPct": 0.0,
            })
        for b in bands:
            b["areaPct"] = (b["netIntDen"] / total_net * 100.0) if total_net > 0 else 0.0
        if bands:
            bnds = [bands[0]["left"]]
            for i in range(len(bands) - 1):
                bnds.append(int(round((bands[i]["right"] + bands[i + 1]["left"]) / 2.0)))
            bnds.append(bands[-1]["right"])
        else:
            bnds = []
        return {
            "width": w, "height": h, "axis": "x", "polarity": polarity,
            "baseline": "local", "smoothing": int(smoothing or 3),
            "positions": [], "raw": [], "smoothed": [],
            "quantMethod": "uniform_box", "bitDepth": int(bit_depth), "maxVal": int(max_val),
            "boxW": uni_w if bands else None, "boxH": uni_h if bands else None,
            "boxes": [b["box"] for b in bands if b.get("box")],
            "bgBandPx": bg_px, "bgMethod": bg_m,
            "estimatedTiltDeg": tilt_deg, "suggestedRotationDeg": suggested_rot,
            "firstLaneMarker": bool(first_lane_marker), "customBoxes": True,
            "peakCount": len(bands), "bands": bands, "boundaries": bnds,
            "manualSplits": False, "roi": use_roi,
            "saturatedBandCount": sum(1 for b in bands if b["saturatedWarning"]),
            "totalNetArea": total_net,
        }

    def _wb_slot_analyze(self, slot, options, profile_id=None, pixels_unchanged=False):
        full_w, full_h = slot["width"], slot["height"]
        prev_crop = slot.get("cropRoi")
        if "cropRoi" in options:
            raw_roi = options.get("cropRoi")
            if raw_roi:
                x0 = max(0, min(full_w - 1, int(raw_roi.get("x", 0))))
                y0 = max(0, min(full_h - 1, int(raw_roi.get("y", 0))))
                rw = max(1, min(full_w - x0, int(raw_roi.get("width", full_w - x0))))
                rh = max(1, min(full_h - y0, int(raw_roi.get("height", full_h - y0))))
                slot["cropRoi"] = {"x": x0, "y": y0, "width": rw, "height": rh}
            else:
                slot["cropRoi"] = None
            slot["autoCropped"] = bool(options.get("_autoCrop"))
        crop_roi = slot.get("cropRoi")
        crop_changed = ("cropRoi" in options and crop_roi != prev_crop)
        skip_preview = bool(pixels_unchanged and not crop_changed and slot.get("previewDataURL"))
        use_roi = crop_roi or {"x": 0, "y": 0, "width": full_w, "height": full_h}
        pol = options.get("polarity", slot.get("polarity"))
        if not pol:
            pol = infer_roi_polarity(full_w, full_h, slot["pixels"], use_roi)
        if options.get("resetSplits") or options.get("autoSplits"):
            bounds = None
            slot["keepEmptySegments"] = False
        elif options.get("equalSplitCount"):
            n_lanes = max(1, int(options["equalSplitCount"]))
            axis_hint = options.get("axis", slot.get("axis", "auto"))
            is_x = (use_roi["width"] >= use_roi["height"]) if axis_hint == "auto" else (axis_hint == "x")
            start = use_roi["x"] if is_x else use_roi["y"]
            end = (use_roi["x"] + use_roi["width"] - 1) if is_x else (use_roi["y"] + use_roi["height"] - 1)
            bounds = equal_lane_boundaries(start, end, n_lanes)
            slot["keepEmptySegments"] = True
        elif "boundaries" in options:
            bounds = options.get("boundaries")
        else:
            # Only interior cuts are user lines. Rotation may change both ROI endpoints.
            manual = slot.get("manualBounds")
            bounds = None
            if manual is not None:
                # Manual profiles include the old ROI endpoints, even after pixel reload.
                axis = options.get("axis", slot.get("axis", "auto"))
                if axis == "auto":
                    axis = "x" if use_roi["width"] >= use_roi["height"] else "y"
                start = use_roi[axis]
                span = use_roi["width" if axis == "x" else "height"] - 1
                old_span = max(1, manual[-1] - manual[0])
                mapped = {start + round((cut - manual[0]) * span / old_span)
                          for cut in manual[1:-1]}
                bounds = sorted(cut for cut in mapped if start < cut < start + span)
        if "keepEmptySegments" in options:
            slot["keepEmptySegments"] = bool(options["keepEmptySegments"])
        trim_pct = 0.06 if (crop_roi is not None and options.get("trimEdgesPct") is None) else float(options.get("trimEdgesPct") or 0.0)
        if "quantMethod" in options and options.get("quantMethod") in ("uniform_box", "profile_peak"):
            qmethod = options["quantMethod"]
        elif any(k in options for k in ("boundaries", "equalSplitCount", "resetSplits", "autoSplits")):
            qmethod = "profile_peak"
        else:
            qmethod = slot.get("quantMethod", "uniform_box")
        for key_name in ("boxW", "boxH", "bgBandPx", "bgMethod", "firstLaneMarker"):
            if key_name in options:
                slot[key_name] = options[key_name]
        if "customBoxes" in options:
            slot["customBoxes"] = options["customBoxes"]
        if options.get("resetBoxes") or options.get("autoDetectBoxes"):
            slot["customBoxes"] = None
            slot["boxW"] = None
            slot["boxH"] = None
        if options.get("initialEmpty") and not options.get("autoDetectBoxes"):
            cb_in = options.get("customBoxes")
            if not (isinstance(cb_in, list) and len(cb_in) > 0):
                slot["customBoxes"] = []
                slot["boxW"] = None
                slot["boxH"] = None
        if qmethod == "uniform_box":
            cb_slot = slot.get("customBoxes")
            if isinstance(cb_slot, list) and len(cb_slot) == 0:
                bg_px = max(1, int(slot.get("bgBandPx", 8) or 8))
                bg_method = "ring_median" if slot.get("bgMethod") == "ring_median" else "ring_mean"
                result = {
                    "width": full_w, "height": full_h, "axis": "x", "polarity": pol,
                    "baseline": "local", "smoothing": int(options.get("smoothing", slot.get("smoothing", 3))),
                    "positions": [], "raw": [], "smoothed": [],
                    "quantMethod": "uniform_box",
                    "bitDepth": int(slot.get("bitDepth", 8)), "maxVal": int(slot.get("maxVal", 255)),
                    "boxW": None, "boxH": None, "boxes": [],
                    "bgBandPx": bg_px, "bgMethod": bg_method,
                    "estimatedTiltDeg": 0.0, "suggestedRotationDeg": 0.0,
                    "firstLaneMarker": bool(slot.get("firstLaneMarker", False)),
                    "customBoxes": True, "peakCount": 0, "bands": [], "boundaries": [],
                    "manualSplits": False, "roi": dict(use_roi),
                    "saturatedBandCount": 0, "totalNetArea": 0.0,
                }
            elif isinstance(cb_slot, list) and len(cb_slot) > 0:
                try:
                    result = self._measure_custom_boxes_fast(
                        full_w, full_h, slot.get("pixelsNative", slot["pixels"]),
                        crop_roi, pol,
                        int(slot.get("bitDepth", 8)), int(slot.get("maxVal", 255)),
                        slot.get("boxW"), slot.get("boxH"),
                        slot.get("bgBandPx", 8), slot.get("bgMethod", "ring_mean") or "ring_mean",
                        int(options.get("smoothing", slot.get("smoothing", 3))),
                        cb_slot, bool(slot.get("firstLaneMarker", False)),
                    )
                except (ValueError, TypeError, OverflowError) as exc:
                    raise RuntimeErrorResponse("validation_failed", "等宽框测量参数无效", "invalid_box_parameters", {"detail": str(exc)})
            else:
                try:
                    result = detect_uniform_boxes(
                        full_w, full_h, slot.get("pixelsNative", slot["pixels"]), slot["pixels"],
                        roi=crop_roi, polarity=pol,
                        bit_depth=int(slot.get("bitDepth", 8)), max_val=int(slot.get("maxVal", 255)),
                        target_count=options.get("targetCount"),
                        box_w=slot.get("boxW"), box_h=slot.get("boxH"),
                        bg_band_px=slot.get("bgBandPx", 8),
                        bg_method=slot.get("bgMethod", "ring_mean") or "ring_mean",
                        smoothing=int(options.get("smoothing", slot.get("smoothing", 3))),
                        sensitivity=float(options.get("sensitivity", slot.get("sensitivity", 0.65))),
                        min_prominence=float(options.get("minProminence", slot.get("minProminence", 0))),
                        min_peak_distance=int(options.get("minPeakDistance", slot.get("minPeakDistance", 0)) or 0),
                        custom_boxes=cb_slot,
                        first_lane_marker=bool(slot.get("firstLaneMarker", False)),
                    )
                except (ValueError, TypeError, OverflowError) as exc:
                    raise RuntimeErrorResponse("validation_failed", "等宽框测量参数无效", "invalid_box_parameters", {"detail": str(exc)})
                if not result.get("bands"):
                    result["boxW"] = None
                    result["boxH"] = None
                    result["boxes"] = []
                else:
                    result["boxes"] = [b["box"] for b in result["bands"] if b.get("box")]
        else:
            try:
                result = native_profile(full_w, full_h, slot["pixelsNative"], bit_depth=slot["bitDepth"],
                                        roi=crop_roi, projection_cache=slot.setdefault("_projection", {}),
                                        polarity=pol,
                                        axis=options.get("axis", slot.get("axis", "auto")),
                                        smoothing=int(options.get("smoothing", slot.get("smoothing", 3))),
                                        sensitivity=float(options.get("sensitivity", slot.get("sensitivity", 0.65))),
                                        min_prominence=float(options.get("minProminence", slot.get("minProminence", 0))),
                                        min_peak_distance=int(options.get("minPeakDistance", slot.get("minPeakDistance", 0)) or 0),
                                        baseline=options.get("baseline", slot.get("baseline", "local")),
                                        boundaries=bounds,
                                        reference_peak=None,
                                        target_count=options.get("targetCount"),
                                        trim_edges_pct=trim_pct,
                                        keep_empty_segments=bool(options.get("keepEmptySegments") or slot.get("keepEmptySegments")))
            except (ValueError, TypeError, OverflowError) as exc:
                raise RuntimeErrorResponse("validation_failed", "条带波峰参数无效", "invalid_profile_parameters", {"detail": str(exc)})
            slot["manualBounds"] = result["boundaries"] if bounds is not None else None
            result.update({"quantMethod": "profile_peak", "estimatedTiltDeg": 0.0,
                           "suggestedRotationDeg": 0.0, "saturatedBandCount": 0})
        if profile_id is None:
            self.image_profile_sequence += 1
            profile_id = "slot-%s-%d" % (self._session_nonce, self.image_profile_sequence)
        result.update({"profileId": profile_id, "rotationDeg": slot["rotationDeg"],
                       "originalSha256": slot["originalSha256"], "channel": slot["channel"],
                       "imageRel": slot["path"],
                       "sensitivity": float(options.get("sensitivity", slot.get("sensitivity", 0.65))),
                       "minProminence": float(options.get("minProminence", slot.get("minProminence", 0))),
                       "minPeakDistance": int(options.get("minPeakDistance", slot.get("minPeakDistance", 0)) or 0),
                       "manualSplits": bounds is not None if qmethod == "profile_peak" else False})
        slot["profile"] = result
        slot["quantMethod"] = qmethod
        slot["polarity"] = result["polarity"]
        slot["axis"] = result["axis"]
        slot["smoothing"] = result["smoothing"]
        slot["sensitivity"] = result["sensitivity"]
        slot["minProminence"] = result["minProminence"]
        slot["minPeakDistance"] = result["minPeakDistance"]
        slot["baseline"] = result["baseline"]
        slot["roi"] = result["roi"]
        if not skip_preview:
            slot["previewVersion"] = secrets.token_hex(8)
        if skip_preview:
            cw, ch = int(slot.get("_lastPreviewW", full_w)), int(slot.get("_lastPreviewH", full_h))
            return {
                "slotId": slot["slotId"], "path": slot["path"], "imageFile": slot["imageFile"],
                "originalSha256": slot["originalSha256"], "channel": slot["channel"],
                "rotationDeg": slot["rotationDeg"], "padColor": slot["padColor"],
                "previewVersion": slot["previewVersion"], "previewUnchanged": True, "previewWidth": cw, "previewHeight": ch,
                "sourceWidth": full_w, "sourceHeight": full_h,
                "cropRoi": crop_roi, "autoCropped": bool(slot.get("autoCropped")),
                "boxKind": slot.get("boxKind", "already_cropped"),
                "quantMethod": qmethod, "bitDepth": int(slot.get("bitDepth", 8)), "maxVal": int(slot.get("maxVal", 255)),
                "previewRotation": slot["rotationDeg"], "rotationAppliedToPixels": True,
                "previewOutputBitDepth": 8,
                "summary": {"width": cw, "height": ch, "bitDepth": int(slot.get("bitDepth", 8))},
                "profile": result, "inferredProtein": infer_protein_from_filename(slot["path"]),
            }
        if crop_roi:
            ckey = (crop_roi["x"], crop_roi["y"], crop_roi["width"], crop_roi["height"], 2000)
            cached_crop = slot.get("_cropPreviewCache")
            if cached_crop and cached_crop[0] == ckey:
                crop_url, cw, ch = cached_crop[1], cached_crop[2], cached_crop[3]
            else:
                crop_url, cw, ch = self._crop_png_data_url(full_w, full_h, slot["pixels"], crop_roi, max_width=2000)
                slot["_cropPreviewCache"] = (ckey, crop_url, cw, ch)
        else:
            crop_url, cw, ch = slot["previewDataURL"], full_w, full_h
        slot["_lastPreviewW"], slot["_lastPreviewH"] = cw, ch
        full_url = slot.get("fullPreviewDataURL")
        if not full_url:
            if not crop_roi and full_w <= 1200:
                full_url = slot["previewDataURL"]
            else:
                full_url, _, _ = self._crop_png_data_url(full_w, full_h, slot["pixels"], None, max_width=1200)
            slot["fullPreviewDataURL"] = full_url
        return {
            "slotId": slot["slotId"], "path": slot["path"], "imageFile": slot["imageFile"],
            "originalSha256": slot["originalSha256"], "channel": slot["channel"],
            "rotationDeg": slot["rotationDeg"], "padColor": slot["padColor"],
            "previewVersion": slot["previewVersion"], "previewUnchanged": False,
            "previewDataURL": crop_url, "previewWidth": cw, "previewHeight": ch,
            "fullPreviewDataURL": full_url, "sourceWidth": full_w, "sourceHeight": full_h,
            "cropRoi": crop_roi, "autoCropped": bool(slot.get("autoCropped")),
            "boxKind": slot.get("boxKind", "already_cropped"),
            "quantMethod": qmethod, "bitDepth": int(slot.get("bitDepth", 8)), "maxVal": int(slot.get("maxVal", 255)),
            "previewRotation": slot["rotationDeg"], "rotationAppliedToPixels": True,
            "previewOutputBitDepth": 8,
            "summary": {"width": cw, "height": ch, "bitDepth": int(slot.get("bitDepth", 8))},
            "profile": result, "inferredProtein": infer_protein_from_filename(slot["path"]),
        }

    def wb_slot_open(self, params=None):
        self._require_project()
        params = dict(params or {})
        slot_id = str(params.get("slotId") or "").strip()
        rel = str(params.get("path") or "").strip()
        if not slot_id or not rel:
            raise RuntimeErrorResponse("validation_failed", "缺少条带槽位或图片路径", "invalid_wb_slot")
        channel = str(params.get("channel") or "gray")
        if channel not in ("gray", "r", "g", "b"):
            raise RuntimeErrorResponse("validation_failed", "通道必须为 gray/r/g/b", "invalid_channel")
        rotation_deg = float(params.get("rotationDeg") or 0.0)
        pad_color = str(params.get("padColor") or "FFFFFF")
        loaded = self._wb_slot_load_pixels(rel, channel, rotation_deg, pad_color)
        loaded["slotId"] = slot_id
        # Already-wide strips can contain disconnected lanes. Do not crop them
        # to the largest connected patch on import. Manual auto-location remains available.
        loaded["allowAutoCrop"] = params.get("autoCrop", True) and loaded["width"] < 2.6 * loaded["height"]
        opts = dict(params)
        if "cropRoi" not in opts:
            from runtime.user_presets import load_presets
            use_auto = bool(opts["autoCrop"]) if "autoCrop" in opts else bool(load_presets().get("wbAutoCrop", True))
            if use_auto and loaded["allowAutoCrop"]:
                det = detect_wb_crop_roi(loaded["width"], loaded["height"], loaded["pixels"])
                loaded["cropRoi"] = det["cropRoi"]
                loaded["autoCropped"] = bool(det["needsCrop"])
                loaded["boxKind"] = det["boxKind"]
                if "polarity" not in opts:
                    loaded["polarity"] = det["detectedPolarity"]
            else:
                loaded["cropRoi"] = None
                loaded["autoCropped"] = False
                loaded["boxKind"] = "already_cropped"
                if "polarity" not in opts:
                    loaded["polarity"] = infer_roi_polarity(loaded["width"], loaded["height"], loaded["pixels"])
        result = self._wb_slot_analyze(loaded, opts)
        self.wb_slots[slot_id] = loaded
        return result

    def wb_slot_update(self, params=None):
        self._require_project()
        params = dict(params or {})
        slot_id = str(params.get("slotId") or "").strip()
        slot = self.wb_slots.get(slot_id)
        if not slot:
            raise RuntimeErrorResponse("not_found", "该条带尚未载入图片", "wb_slot_not_found")
        slot = slot.copy()
        need_reload = False
        new_ch = str(params.get("channel") or slot["channel"])
        new_rot = float(params["rotationDeg"]) if params.get("rotationDeg") is not None else float(slot["rotationDeg"])
        new_pad = str(params.get("padColor") or slot["padColor"])
        if new_ch != slot["channel"] or not math.isclose(new_rot, float(slot["rotationDeg"]), abs_tol=1e-9) or new_pad != slot["padColor"]:
            need_reload = True
        if need_reload:
            old_w, old_h = int(slot["width"]), int(slot["height"])
            old_rot = float(slot["rotationDeg"])
            reloaded = self._wb_slot_load_pixels(slot["path"], new_ch, new_rot, new_pad, src_cache=slot.get("srcCache"))
            reloaded["slotId"] = slot_id
            for k in ("polarity", "axis", "smoothing", "sensitivity", "minProminence", "minPeakDistance",
                      "baseline", "allowAutoCrop", "manualBounds", "keepEmptySegments", "boxKind", "quantMethod", "boxW", "boxH", "bgBandPx", "bgMethod", "firstLaneMarker"):
                if k in slot:
                    reloaded[k] = slot[k]
            delta_rot = new_rot - old_rot
            old_cb = slot.get("customBoxes")
            if isinstance(old_cb, list) and len(old_cb) == 0:
                reloaded["customBoxes"] = []
                reloaded["boxW"] = None
                reloaded["boxH"] = None
            elif isinstance(old_cb, list) and len(old_cb) > 0:
                if abs(delta_rot) > 1e-9:
                    reloaded["customBoxes"] = [
                        {"cx": ncx, "cy": ncy}
                        for cb in old_cb if isinstance(cb, dict) and "cx" in cb and "cy" in cb
                        for ncx, ncy in [self._rotate_box_center(cb["cx"], cb["cy"], old_w, old_h, reloaded["width"], reloaded["height"], delta_rot)]
                    ]
                else:
                    reloaded["customBoxes"] = list(old_cb)
            elif slot.get("quantMethod", "uniform_box") == "uniform_box" and (slot.get("profile") or {}).get("bands"):
                prev_bands = slot["profile"]["bands"]
                reloaded["customBoxes"] = [
                    {"cx": ncx, "cy": ncy}
                    for b in prev_bands
                    for ncx, ncy in [self._rotate_box_center(b["cx"], b["cy"], old_w, old_h, reloaded["width"], reloaded["height"], delta_rot)]
                ]
            # Re-locate crop after rotation only if auto-crop was enabled/active.
            if "cropRoi" not in params:
                from runtime.user_presets import load_presets
                if slot.get("autoCropped") or (slot.get("allowAutoCrop", True) and not slot.get("cropRoi") and load_presets().get("wbAutoCrop", True)):
                    det = detect_wb_crop_roi(reloaded["width"], reloaded["height"], reloaded["pixels"])
                    reloaded["cropRoi"] = det["cropRoi"] if slot.get("cropRoi") or det["needsCrop"] else None
                    reloaded["autoCropped"] = bool(det["needsCrop"])
                    reloaded["boxKind"] = det["boxKind"]
                else:
                    old_roi = slot.get("cropRoi")
                    if old_roi:
                        rw_n, rh_n = reloaded["width"], reloaded["height"]
                        x, y = old_roi["x"], old_roi["y"]
                        corners = [self._rotate_box_center(px, py, old_w, old_h, rw_n, rh_n, delta_rot)
                                   for px in (x, x + old_roi["width"] - 1)
                                   for py in (y, y + old_roi["height"] - 1)]
                        xs, ys = zip(*corners)
                        x0, y0 = math.floor(min(xs)+1e-9), math.floor(min(ys)+1e-9)
                        reloaded["cropRoi"] = {"x": x0, "y": y0,
                            "width": math.ceil(max(xs)-1e-9)-x0+1,
                            "height": math.ceil(max(ys)-1e-9)-y0+1}
                    else:
                        reloaded["cropRoi"] = None
                    reloaded["autoCropped"] = False
                    reloaded["boxKind"] = slot.get("boxKind", "already_cropped")
            slot = reloaded
        opts = {}
        for k in ("cropRoi", "polarity", "axis", "smoothing", "sensitivity", "minProminence",
                  "minPeakDistance", "baseline", "boundaries", "equalSplitCount", "resetSplits", "autoSplits", "keepEmptySegments",
                  "targetCount", "trimEdgesPct", "quantMethod", "boxW", "boxH", "bgBandPx",
                  "bgMethod", "customBoxes", "resetBoxes", "autoDetectBoxes", "initialEmpty", "firstLaneMarker"):
            if k in params:
                opts[k] = params[k]
        if params.get("autoCrop"):
            det = detect_wb_crop_roi(slot["width"], slot["height"], slot["pixels"])
            opts["cropRoi"] = det["cropRoi"]
            opts["_autoCrop"] = bool(det["needsCrop"])
            slot["autoCropped"] = bool(det["needsCrop"])
            slot["boxKind"] = det["boxKind"]
            opts.setdefault("polarity", det["detectedPolarity"])
        keep_pid = slot["profile"]["profileId"] if (("boundaries" in params or "equalSplitCount" in params) and slot.get("profile")) else None
        matched = params.get("previewVersion", slot.get("previewVersion")) == slot.get("previewVersion")
        out = self._wb_slot_analyze(slot, opts, profile_id=keep_pid, pixels_unchanged=not need_reload and matched)
        self.wb_slots[slot_id] = slot
        return out

    def wb_notebook_save(self, params=None):
        self._require_project()
        raw = params.get("wbNotebook") if isinstance(params, dict) and "wbNotebook" in params else params
        clean = _sanitize_wb_notebook(raw)
        if clean is None:
            raise RuntimeErrorResponse("validation_failed", "WB 实验记录本数据格式无效", "invalid_wb_notebook")
        self.wb_notebook_state = clean
        self._save_workspace_state()
        return {"ok": True, "blotCount": len(clean.get("blots") or [])}

    def export_save_asset(self, params=None):
        self._require_project()
        params = dict(params or {})
        if not self.project_id or params.get("projectId") != self.project_id:
            raise RuntimeErrorResponse("validation_failed", "项目已切换，请重新导出", "project_changed")
        fmt = str(params.get("format") or "png").lower()
        name = str(params.get("name") or "prism-figure")
        dpi = int(params.get("dpi") or 300)
        width_mm = float(params.get("widthMm") or 85.0)
        svg_text = str(params.get("svg") or "")
        data_b64 = str(params.get("dataBase64") or "")
        exports_dir = self._project_child("exports", allow_missing=True)
        if exports_dir.is_symlink():
            raise RuntimeErrorResponse("permission_denied", "导出目录不能是符号链接", "symlink_not_allowed")
        try:
            result = save_export_asset(exports_dir, fmt=fmt, name=name, dpi=dpi,
                                       width_mm=width_mm, svg_text=svg_text, data_base64=data_b64)
        except ValueError as exc:
            raise RuntimeErrorResponse("validation_failed", "导出文件无效：%s" % str(exc), "export_failed")
        except OSError as exc:
            raise RuntimeErrorResponse("internal_error", "写入导出文件失败", "export_write_failed", {"detail": str(exc)[:200]})
        self._scan_files()
        return result

    def wb_slot_sync_blot(self, params=None):
        self._require_project()
        return self._sync_blots([params])

    def _sync_blots(self, batch):
        # Stage all strips against one isolated workbook. state.json is the commit point.
        staged = copy.copy(self)
        staged.grid_sessions = self.grid_sessions.copy()
        if "wb" in self.grid_sessions:
            grid = self.grid_sessions["wb"]
            staged.grid_sessions["wb"] = copy.deepcopy(grid, {
                id(grid.undo_stack): list(grid.undo_stack), id(grid.redo_stack): list(grid.redo_stack)})
        for attr in ("drafts", "draft_paths", "confirmed", "confirmed_paths", "grid_rel_by_role",
                     "file_bytes", "file_fingerprints", "file_errors", "files", "document", "links"):
            setattr(staged, attr, copy.deepcopy(getattr(self, attr)))
        results = [staged._stage_blot(item) for item in batch]
        if any(r["savedStrips"] for r in results) and "wb" in staged.grid_sessions:
            staged._stats_sync(run=True)
            staged._document_publish_current()
            rel = staged.grid_rel_by_role["wb"]
            target = WORKSPACE_DIR + "/drafts/wb-" + secrets.token_hex(12) + ".draft"
            prior = staged.draft_paths.get(rel)
            staged.draft_paths[rel] = target
            staged._mark_grid_draft("wb", save_state=False)
            try:
                for result in results:
                    result.update(wbMeta=summarize_wb_blots(staged._measurement_rows()),
                                  grid=staged.grid_view("wb"), stats=staged.stats_view(),
                                  projectSaveStage=staged.save_stage)
                staged._save_workspace_state()
            except Exception:
                staged._project_child(target, allow_missing=True).unlink(missing_ok=True)
                raise
            self.__dict__.update(staged.__dict__)
            if prior and re.fullmatch(re.escape(WORKSPACE_DIR) + r"/drafts/wb-[a-f0-9]{24}\.draft", prior):
                try:
                    self._project_child(prior, allow_missing=True).unlink(missing_ok=True)
                except (OSError, RuntimeErrorResponse):
                    pass
        return results[-1] if results else None

    def _stage_blot(self, params):
        params = dict(params or {})
        blot_id = str(params.get("blotId") or "膜组 1").strip() or "膜组 1"
        strips = params.get("strips") or []
        saved_strips = []
        total_rows = 0
        for strip in strips:
            if not isinstance(strip, dict):
                raise RuntimeErrorResponse("validation_failed", "条带数据无效", "invalid_strip")
            slot_id = str(strip.get("slotId") or "").strip()
            slot = self.wb_slots.get(slot_id)
            if not slot or not slot.get("profile"):
                raise RuntimeErrorResponse("validation_failed", "条带未就绪，请重新载入", "wb_slot_not_found")
            protein_name = str(strip.get("proteinName") or "").strip() or slot["imageFile"]
            protein_role = str(strip.get("proteinRole") or "target").strip().lower()
            if protein_role not in ("target", "internal"):
                protein_role = "target"
            profile = slot["profile"]
            p_bands = {int(b["number"]): b for b in profile.get("bands", [])}
            if "bands" in strip and not isinstance(strip["bands"], list):
                raise RuntimeErrorResponse("validation_failed", "条带列表无效", "invalid_bands")
            req_bands = strip.get("bands") or []
            req_map = {int(x["number"]): x for x in req_bands if isinstance(x, dict) and x.get("number") is not None}
            if len(req_map) != len(req_bands) or not req_map.keys() <= p_bands.keys():
                raise RuntimeErrorResponse("validation_failed", "条带编号已变化，请重新核对", "invalid_bands")
            chosen = []
            for num, b in p_bands.items():
                if "bands" in strip and num not in req_map:
                    continue
                meta = req_map.get(num) or {}
                if not meta.get("included", True) or meta.get("marker") or meta.get("isMarker"):
                    continue
                lane_idx = int(meta.get("laneIndex") or num)
                grp = str(meta.get("group") or "对照组").strip() or "对照组"
                lbl = str(meta.get("label") or f"{protein_name}-{lane_idx}").strip()
                chosen.append((b, lane_idx, grp, lbl))
            existing = find_existing_blot_protein_rows(self._measurement_rows(), blot_id, protein_name)
            replace = [old["rowId"] for old in existing if old.get("rowId")]
            area_w, area_h = profile["roi"]["width"], profile["roi"]["height"]
            pending = []
            for b, lane_idx, grp, lbl in chosen:
                if profile.get("quantMethod") == "uniform_box" and b.get("box"):
                    bx_d = b["box"]
                    area_px = int(b.get("boxArea") or (bx_d["width"] * bx_d["height"]))
                    roi_type = "wb-uniform-box"
                    bg_mean = float(b.get("bgMean") or 0.0)
                    method_label = f"ImageJ1 等宽框扣上下环带背景 ({bx_d['width']}×{bx_d['height']} px · {profile.get('bitDepth', 8)}-bit)"
                    raw_int_den = float(b.get("rawIntDen", b["totalArea"]))
                else:
                    length = max(1, int(b["right"]) - int(b["left"]))
                    area_px = length * (area_h if profile["axis"] == "x" else area_w)
                    roi_type = "gel-profile-peak"
                    bg_mean = (float(b["baselineStart"]) + float(b["baselineEnd"])) / 2.0
                    method_label = f"ImageJ1 2D Net IntDen ({profile['bitDepth']}-bit)"
                    raw_int_den = b["totalArea"]
                data = {
                    "mode": "wb", "group": grp, "sample": f"{blot_id}-L{lane_idx}",
                    "timepoint": "0h", "channel": slot["channel"],
                    "roiType": roi_type, "areaPx": area_px,
                    "backgroundMean": bg_mean,
                    "netIntDen": b["netArea"], "referenceValue": None, "ratio": None,
                    "included": True, "primaryMetric": "peakAUC", "primaryValue": b["netArea"],
                    "unit": "intensity·px²", "originalSha256": slot["originalSha256"],
                    "method": method_label,
                    "imageFile": slot["imageFile"], "roiId": "%s#%d" % (profile["profileId"], b["number"]),
                    "mean": (b["netArea"] / area_px if area_px else None),
                    "intDen": raw_int_den, "rotationDeg": slot["rotationDeg"],
                    "peakPolarity": profile["polarity"], "peakLeft": b["left"], "peakRight": b["right"],
                    "peakAUC": b["netArea"], "peakTotalArea": raw_int_den, "peakHeight": b["peakHeight"],
                    "peakAreaPct": b["areaPct"], "relativePeakRatio": None,
                    "peakBaselineStart": b["baselineStart"], "peakBaselineEnd": b["baselineEnd"],
                    "profileAxis": profile["axis"], "label": lbl,
                    "laneIndex": lane_idx, "proteinRole": protein_role,
                    "proteinName": protein_name, "blotId": blot_id,
                }
                pending.append(data)
            row_ids = [row["rowId"] for row in self._append_rows(pending, replace)]
            total_rows += len(row_ids)
            saved_strips.append({"slotId": slot_id, "blotId": blot_id, "proteinName": protein_name,
                                 "proteinRole": protein_role, "count": len(row_ids), "rowIds": row_ids})
        return {"ok": True, "blotId": blot_id, "savedCount": total_rows, "savedStrips": saved_strips,
                "wbMeta": summarize_wb_blots(self._measurement_rows()),
                "grid": self.grid_view("wb") if "wb" in self.grid_sessions else None,
                "stats": self.stats_view(), "projectSaveStage": self.save_stage}

    def wb_slot_send_to_prism(self, params=None):
        self._require_project()
        params = dict(params or {})
        if params.get("syncBlots"):
            self._sync_blots(params["syncBlots"])
        norm_mode = str(params.get("normalizationMode") or "fold_change_per_blot")
        control_group = str(params.get("controlGroup") or "").strip()
        blot_ids = [str(b).strip() for b in (params.get("blotIds") or []) if str(b).strip()]
        excluded_keys = [str(k).strip() for k in (params.get("excludedPairKeys") or []) if str(k).strip()]
        targets = params.get("targets") or []
        created = []
        first_table = first_graph = first_analysis = None
        for t_spec in targets:
            if not isinstance(t_spec, dict):
                continue
            t_name = str(t_spec.get("targetProtein") or "").strip()
            i_name = str(t_spec.get("internalProtein") or "").strip()
            if not t_name:
                continue
            if i_name:
                sync_res = self.prism_call("prism.table.import_image", {
                    "mode": "wb",
                    "wbPair": {
                        "targetProtein": t_name, "internalProtein": i_name,
                        "blotIds": blot_ids, "normalizationMode": norm_mode,
                        "controlGroup": control_group, "excludedPairKeys": excluded_keys,
                    },
                })
            else:
                all_rows = self._measurement_rows()
                rids = [r["rowId"] for r in all_rows
                        if r.get("mode") == "wb" and r.get("proteinName") == t_name
                        and r.get("included") not in (False, 0, "false", "0", "否")
                        and f"{r.get('blotId')}::{r.get('laneIndex')}" not in excluded_keys
                        and (not blot_ids or r.get("blotId") in blot_ids)]
                if not rids:
                    continue
                sync_res = self.prism_call("prism.table.import_image", {
                    "mode": "wb", "metric": "peakAUC", "rowIds": rids, "tableKind": "column",
                })
            tbl = sync_res["table"]
            tid = tbl["tableId"]
            analysis_id = None
            group_counts = {}
            for cid, _cname, _gid, gname in tbl["columns"]:
                vals = [c for c in (tbl["layout"]["cells"].get(cid) or {}).values()
                        if not c.get("excluded") and isinstance(c.get("value"), (int, float))]
                if vals:
                    group_counts[gname] = len(vals)
            if len(group_counts) >= 2 and all(n >= 2 for n in group_counts.values()):
                test = "ttest_welch" if len(group_counts) == 2 else "one_way_anova"
                try:
                    a_res = self.prism_call("prism.analysis.run", {"tableId": tid, "test": test})
                    analysis_id = a_res["analysis"]["analysisId"]
                except Exception:
                    analysis_id = None
            g_res = self.prism_call("prism.graph.render", {"tableId": tid, "analysisId": analysis_id})
            gid = g_res["graph"]["graphId"]
            if first_table is None:
                first_table, first_graph, first_analysis = tid, gid, analysis_id
            created.append({"tableId": tid, "tableName": tbl["name"], "analysisId": analysis_id, "graphId": gid})
        ws = self.prism_call("prism.workspace", {"activeGroup": "graph", "activeId": first_graph} if first_graph else {})
        return {"ok": bool(created), "created": created, "firstTableId": first_table,
                "firstGraphId": first_graph, "firstAnalysisId": first_analysis,
                "workspace": ws, "projectSaveStage": self.save_stage}

    def image_measure_batch_undo(self):
        rows = list(self.image_batch_undo_rows)
        if not rows:
            raise RuntimeErrorResponse("not_found", "没有可撤销的波峰批量写入", "batch_undo_unavailable")
        for row_id in reversed(rows):
            self.measurement_delete(row_id)
            self.image_batch_undo_rows = [value for value in self.image_batch_undo_rows if value != row_id]
            self._save_workspace_state()
        self.image_batch_undo_rows = []
        self._save_workspace_state()
        return {"undoneRowIds": rows, "count": len(rows), "grid": self.grid_view("wb"),
                "stats": self.stats_view()}

    def image_roi(self, x=None, y=None, width=None, height=None, kind="rectangle", points=None):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        roi_id = "roi-workstation-" + secrets.token_hex(3)
        if kind in ("polygon",) and isinstance(points, list):
            result = self.image.select_roi(roi_id, kind="polygon",
                                           xpoints=[int(p[0]) for p in points],
                                           ypoints=[int(p[1]) for p in points])
        else:
            result = self.image.select_roi(roi_id, kind=kind, x=int(x), y=int(y),
                                           width=int(width), height=int(height))
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "validation_failed"),
                                       result.get("error", {}).get("message", "ROI 无效"),
                                       details=result.get("error", {}).get("details"))
        return result

    def image_calibration(self, pixel_width, pixel_height=None, unit="um"):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        result = self.image.set_calibration(float(pixel_width), float(pixel_height or pixel_width), unit)
        if not result.get("ok"):
            err = result.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "validation_failed"),
                                       err.get("message", "比例尺标定失败"), err.get("reason"), err.get("details"))
        return result

    def image_threshold(self, low, high):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        result = self.image.threshold(float(low), float(high))
        if not result.get("ok"):
            err = result.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "validation_failed"),
                                       err.get("message", "ImageJ1 阈值计算失败"), err.get("reason"), err.get("details"))
        self.image_threshold_result = result.get("threshold")
        return result

    def _threshold_roi(self, low, high, roi_area_px):
        if not self.image or not self.image_quant_path:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        active = self.image.get_roi()
        if not active.get("ok"):
            raise RuntimeErrorResponse("invalid_request", "请先在画布上选择测量 ROI", "roi_required")
        roi = active.get("roi") or {}
        try:
            cropped = threshold_crop_png(self.image_quant_path, roi, float(low), float(high))
        except ImageConversionError as exc:
            raise RuntimeErrorResponse("unsupported_capability", str(exc), exc.reason, exc.details,
                                       recoverable=True, actions=["reselect"])
        image_id = "threshold-roi-" + secrets.token_hex(5)
        opened = self.image_engine.open_image_bytes(cropped, image_id, display_name="threshold-roi.png")
        if not opened.get("ok"):
            error = opened.get("error") or {}
            raise RuntimeErrorResponse(error.get("code", "internal_error"),
                                       error.get("message", "ImageJ1 无法打开 ROI 阈值图"),
                                       error.get("reason"), error.get("details"))
        try:
            result = self.image_engine.threshold(image_id, float(low), float(high))
            if not result.get("ok"):
                error = result.get("error") or {}
                raise RuntimeErrorResponse(error.get("code", "validation_failed"),
                                           error.get("message", "ROI 阈值计算失败"),
                                           error.get("reason"), error.get("details"))
            threshold = result.get("threshold") or {}
            max_value = 255 if int(self.image.summary().get("bitDepth", 8)) <= 8 else 65535
            roi_count = int(roi_area_px or 0)
            if float(low) <= 0 and float(high) >= max_value:
                inside_count = roi_count
            else:
                inside_count = int(threshold.get("insideCount", 0))
                if inside_count > roi_count:
                    raise RuntimeErrorResponse("validation_failed",
                                               "阈值掩膜包含 ROI 外像素，已拒绝返回阳性占比",
                                               "roi_mask_out_of_bounds",
                                               {"thresholdInsideCount": inside_count,
                                                "imageJRoiAreaPx": roi_count,
                                                "roiKind": roi.get("kind")})
            return {"threshold": {"low": float(low), "high": float(high),
                                  "insideCount": inside_count, "outsideCount": max(0, int(roi_area_px or 0) - inside_count),
                                  "totalPixels": int(roi_area_px or 0),
                                  "insideFraction": (float(inside_count) / float(roi_area_px)
                                                     if roi_area_px else 0.0),
                                  "insideMean": threshold.get("insideMean"),
                                  "outsideMean": threshold.get("outsideMean"),
                                  "rawPixelHash": threshold.get("rawPixelHash"),
                                  "thresholdDomain": "selected-roi", "roiKind": roi.get("kind")}}
        finally:
            try:
                self.image_engine.close_image(image_id)
            except Exception:
                pass

    def image_particle_analysis(self, low, high, min_size=0.0, max_size=None):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        result = self.image.particle_analysis(float(low), float(high), float(min_size),
                                              None if max_size in (None, "") else float(max_size))
        if not result.get("ok"):
            err = result.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "validation_failed"),
                                       err.get("message", "ImageJ1 颗粒分析失败"), err.get("reason"), err.get("details"))
        particles = result.get("particles") or {}
        self.transwell_particles = list(particles.get("particles") or [])
        self.transwell_manual = []
        return {"particles": particles, "automaticCount": len(self.transwell_particles),
                "manual": [], "netCount": len(self.transwell_particles),
                "markers": self._transwell_markers(),
                "rawPixelHash": result.get("rawPixelHash"), "imageVersion": result.get("imageVersion")}

    def measurement_manual_point(self, action, x, y, radius=10):
        if action not in ("add", "delete"):
            raise RuntimeErrorResponse("validation_failed", "手动点操作必须为 add 或 delete", "invalid_point_action")
        x, y = float(x), float(y)
        if action == "add":
            point = {"id": "manual-%04d" % (len(self.transwell_manual) + 1), "x": x, "y": y,
                     "kind": "manual-add", "excluded": False}
            self.transwell_manual.append(point)
        else:
            candidates = []
            for index, point in enumerate(self.transwell_particles):
                if index not in {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}:
                    px, py = float(point.get("X", 0)), float(point.get("Y", 0))
                    candidates.append((math.hypot(px - x, py - y), "auto", index))
            for point in self.transwell_manual:
                if point.get("kind") == "manual-add":
                    candidates.append((math.hypot(point["x"] - x, point["y"] - y), "manual", point["id"]))
            nearest = min(candidates, default=None)
            if nearest is None or nearest[0] > float(radius):
                raise RuntimeErrorResponse("not_found", "误判点附近没有可删除的标记", "point_not_found",
                                           {"x": x, "y": y, "radius": radius}, True, ["reselect"])
            if nearest[1] == "manual":
                self.transwell_manual = [p for p in self.transwell_manual if p.get("id") != nearest[2]]
            else:
                self.transwell_manual.append({"id": "delete-%04d" % (len(self.transwell_manual) + 1),
                                              "particleIndex": nearest[2], "kind": "auto-delete",
                                              "x": x, "y": y})
        deleted_auto = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
        added = [p for p in self.transwell_manual if p.get("kind") == "manual-add"]
        return {"automaticCount": len(self.transwell_particles), "manualAddCount": len(added),
                "manualDeleteCount": len(deleted_auto),
                "netCount": max(0, len(self.transwell_particles) - len(deleted_auto) + len(added)),
                "markers": self._transwell_markers()}

    def _transwell_markers(self):
        deleted = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
        markers = [{"id": "auto-%04d" % i, "x": float(p.get("X", 0)), "y": float(p.get("Y", 0)),
                    "kind": "auto", "excluded": i in deleted}
                   for i, p in enumerate(self.transwell_particles)]
        markers.extend(p for p in self.transwell_manual if p.get("kind") == "manual-add")
        return markers

    def _append_rows(self, rows, replace=()):
        if not rows and not replace:
            return []
        if "wb" not in self.grid_sessions:
            self._create_gray_records()
        grid = self.grid_sessions["wb"]
        cells = grid.snapshot()["sheets"][0]["cells"]
        wanted = set(replace)
        removed = [int(addr[1:]) for addr, rec in cells.items()
                   if re.fullmatch(r"A[0-9]+", addr) and self._record_value(rec) in wanted]
        if (len(removed) != len(wanted) or
                {self._record_value(cells["A%d" % row]) for row in removed} != wanted or
                any(row <= 1 or not self._record_value(cells.get("F%d" % row) or {}) for row in removed)):
            raise RuntimeErrorResponse("validation_failed", "测量编号缺失或重复，请刷新核对", "invalid_measurement_id")
        changes = [(cell, value, "text") for cell, value in MEASUREMENT_HEADERS.items()
                   if grid.cell_value(cell) in (None, "")]
        last = max([1] + [int(re.search(r"[0-9]+$", addr).group()) for addr in cells])
        saved = []
        for row, data in enumerate(rows, last + 1 - len(removed)):
            saved.append(self._collect_measurement(data, row, changes))
        result = grid.set_cells_batch(changes, remove_rows=removed, last_column="AS",
                                      command_id="measurement-rows-" + secrets.token_hex(5))
        if not result.get("ok"):
            raise RuntimeErrorResponse("validation_failed", "测量记录无法追加到工作簿",
                                       "grid_append_failed", result.get("error"))
        return saved

    @staticmethod
    def _collect_measurement(data, row, changes):
        row_id = "measure-" + secrets.token_hex(8)
        cells = {"A": row_id, "B": data.get("imageFile"), "C": data.get("roiId"),
                 "D": data.get("mean"), "E": data.get("intDen")}
        for key, column in MEASUREMENT_FIELDS.items():
            cells[column] = data.get(key)
        text_fields = {"A", "B", "C", "F", "G", "H", "I", "J", "K", "T", "V", "X", "Y", "AB", "AD", "AN", "AO", "AQ", "AR", "AS"}
        for column, value in cells.items():
            if value is None:
                continue
            cell = "%s%d" % (column, row)
            typ = "text" if column in text_fields else ("boolean" if column == "U" else "number")
            changes.append((cell, value, typ))
        return {"row": row, "rowId": row_id}

    def _append_measurement(self, data):
        saved = self._append_rows([data])[0]
        self._mark_grid_draft("wb")
        return dict(saved, grid=self.grid_view("wb"))

    def image_measure(self, params=None):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        auto_select_image_source = isinstance(params, dict) and bool(params)
        params = params if isinstance(params, dict) else {}
        mode = params.get("mode", "wb")
        if mode == "transwell":
            if not self.transwell_particles:
                self.image_particle_analysis(params.get("low", 100), params.get("high", 255),
                                             params.get("minSize", 1), params.get("maxSize"))
            automatic = len(self.transwell_particles)
            deleted = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
            added = [p for p in self.transwell_manual if p.get("kind") == "manual-add"]
            count = max(0, automatic - len(deleted) + len(added))
            row = {"rowId": "", "mean": None, "intDen": None, "areaPx": None,
                   "roiId": "particle-analysis", "roiKind": "full", "values": {}}
            result = {"ok": True, "row": row}
            threshold_range = "%s-%s;area=%s..%s" % (params.get("low", 100), params.get("high", 255),
                                                      params.get("minSize", 1), params.get("maxSize", "∞"))
            data = {"mode": mode, "group": params.get("group", "实验组"),
                    "sample": params.get("sample", "视野1"), "timepoint": params.get("timepoint", ""),
                    "channel": self.image_channel, "roiType": "particle-analysis", "cellCount": count,
                    "unit": "cells/field", "included": True, "primaryMetric": "cellCount",
                    "primaryValue": count, "originalSha256": self.image_source_sha256,
                    "method": "ImageJ1 ParticleAnalyzer", "thresholdRange": threshold_range,
                    "imageFile": Path(self.image_rel).name, "roiId": "particle-analysis"}
            saved = self._append_measurement(data)
            data["rowId"] = saved["rowId"]
            if auto_select_image_source:
                self.stats_source, self.stats_mode, self.stats_metric, self.stats_timepoint = "image", "transwell", "cellCount", None
            self._stats_sync(run=True); self._document_publish_current(); self._save_workspace_state()
            return {"measurement": data, "count": count, "automaticCount": automatic,
                    "manual": self.transwell_manual, "grid": saved["grid"], "stats": self.stats_view(),
                    "saveStage": self.save_stage}

        if params.get("points"):
            self.image_roi(kind="polygon", points=params["points"])
        if all(k in params for k in ("x", "y", "width", "height")):
            roi_kind = params.get("kind", "rectangle")
            if roi_kind in ("ellipse", "oval", "rectangle", "rect"):
                self.image_roi(params["x"], params["y"], params["width"], params["height"],
                               kind=roi_kind)
        threshold = None
        wound_threshold = mode == "wound" and params.get("woundMethod") == "threshold"
        if wound_threshold:
            threshold = self.image_threshold(params.get("thresholdLow", 220), params.get("thresholdHigh", 255))
        if wound_threshold and not params.get("points") and not all(k in params for k in ("x", "y", "width", "height")):
            self.image_roi(0, 0, self.image.width, self.image.height, kind="rectangle")
        measured = self.image.measure(label=Path(self.image_rel).name)
        if not measured.get("ok"):
            raise RuntimeErrorResponse(measured.get("error", {}).get("code", "internal_error"),
                                       measured.get("error", {}).get("message", "ImageJ 测量失败"),
                                       details=measured.get("error", {}).get("details"))
        row = measured["row"]
        values = row.get("values") or {}
        area_px = values.get("areaPx")
        area_um2 = values.get("areaUm2")
        int_den = values.get("intDen")
        if wound_threshold and threshold:
            threshold_stats = threshold.get("threshold") or {}
            area_px = int(threshold_stats.get("insideCount", 0))
            calibration = self.image.calibration
            area_um2 = area_px * float(calibration.get("pixelWidth", 1.0)) * float(calibration.get("pixelHeight", 1.0))
            inside_mean = threshold_stats.get("insideMean")
            if inside_mean is not None:
                int_den = float(inside_mean) * area_px
                values = dict(values, mean=float(inside_mean), areaPx=area_px, areaUm2=area_um2,
                              intDen=int_den, rawIntDen=int_den)
        bg = params.get("backgroundMean")
        bg = float(bg) if bg not in (None, "") else 0.0
        net = float(int_den or 0) - bg * float(area_px or 0)
        reference = params.get("referenceValue")
        reference = float(reference) if reference not in (None, "") else None
        ratio = net / reference if reference not in (None, 0, 0.0) else None
        group = str(params.get("group") or "未分组").strip()
        sample = str(params.get("sample") or Path(self.image_rel).stem).strip()
        timepoint = str(params.get("timepoint") or "").strip()
        mode = mode if mode in ("wb", "wound", "if_ihc") else "wb"
        if mode == "if_ihc" and params.get("thresholdLow") is not None:
            threshold = self._threshold_roi(params["thresholdLow"], params.get("thresholdHigh", 255), area_px)
        threshold_data = (threshold or {}).get("threshold") if threshold else None
        positive_pct = None
        if threshold_data and threshold_data.get("totalPixels"):
            positive_pct = 100.0 * float(threshold_data.get("insideCount", 0)) / float(threshold_data["totalPixels"])
        healing_rate = None
        baseline = None
        baseline_rows = []
        if mode == "wound":
            baseline_rows = [r for r in self._measurement_rows()
                             if r.get("mode") == "wound" and r.get("group") == group and r.get("timepoint") == "0h"
                             and isinstance(r.get("areaPx"), (int, float))]
            sample_baselines = [r for r in baseline_rows if r.get("sample") == sample]
            chosen = sample_baselines or baseline_rows
            if chosen:
                baseline = sum(float(r["areaPx"]) for r in chosen) / len(chosen)
                if baseline != 0 and timepoint != "0h":
                    healing_rate = (baseline - float(area_px or 0)) / baseline * 100.0
        if mode == "wound":
            primary_metric, primary_value, unit = "healingRatePct", healing_rate, "%"
        elif mode == "if_ihc":
            primary_metric, primary_value, unit = "positiveAreaPct", positive_pct, "%"
        else:
            primary_metric, primary_value, unit = "netIntDen", net, "intensity·px²"
        roi = row.get("roi") or {}
        roi_type = "threshold" if wound_threshold else roi.get("kind", "rectangle")
        data = {"mode": mode, "group": group, "sample": sample, "timepoint": timepoint,
                "channel": self.image_channel, "roiType": roi_type,
                "areaPx": area_px, "areaUm2": area_um2, "backgroundMean": bg,
                "netIntDen": net, "referenceValue": reference, "ratio": ratio,
                "positiveAreaPct": positive_pct, "included": True,
                "primaryMetric": primary_metric, "primaryValue": primary_value, "unit": unit,
                "originalSha256": self.image_source_sha256,
                "method": ("ImageJ1.threshold" if wound_threshold else row.get("method", "ImageJ1 measure_roi")),
                "healingRatePct": healing_rate, "baselineAreaPx": baseline,
                "thresholdRange": ("%s-%s" % (params.get("thresholdLow"), params.get("thresholdHigh"))
                                   if threshold_data else ""),
                "imageFile": Path(self.image_rel).name, "roiId": row.get("roiId"),
                "mean": values.get("mean"), "intDen": int_den}
        saved = self._append_measurement(data)
        row.update({"mode": mode, "group": group, "sample": sample, "timepoint": timepoint,
                    "channelName": self.image_channel, "originalSha256": self.image_source_sha256,
                    "method": data["method"], "roiType": roi_type,
                    "areaPx": area_px, "areaUm2": area_um2, "mean": values.get("mean"), "intDen": int_den,
                    "backgroundMean": bg, "netIntDen": net, "referenceValue": reference,
                    "ratio": ratio, "positiveAreaPct": positive_pct,
                    "healingRatePct": healing_rate, "baselineAreaPx": baseline,
                    "baselineCount": len(baseline_rows), "notes": ("未找到同组 0h 基准；愈合率留空" if mode == "wound" and baseline is None else
                                                                      ("0h基准为零；愈合率未定义" if mode == "wound" and baseline == 0 else None)),
                    "primaryMetric": primary_metric, "primaryValue": primary_value, "unit": unit})
        row["rowId"] = saved["rowId"]
        if auto_select_image_source:
            self.stats_source, self.stats_mode, self.stats_metric = "image", mode, primary_metric
            self.stats_timepoint = timepoint or None
        self._stats_sync(run=True)
        self._document_publish_current()
        self._save_workspace_state()
        return {"measurement": row, "grid": saved["grid"], "stats": self.stats_view(),
                "saveStage": self.save_stage, "originalSha256": self.image_source_sha256,
                "channel": self.image_channel, "conversion": self.image_conversion,
                "precisionLimit": self.image_precision_limit}

    def _create_gray_records(self):
        rel = "gray_records.xlsx"
        p = self._project_child(rel, allow_missing=True)
        if p.exists():
            self._load_grid("wb", rel)
            self.grid_rel_by_role["wb"] = rel
            self.gray_rel = rel
            return
        grid = GridSession("gray-records", display_name=rel, sheet_name="灰度记录")
        for cell, value in (("A1", "记录编号"), ("B1", "图像"), ("C1", "ROI"),
                            ("D1", "灰度均值"), ("E1", "积分密度")):
            grid.set_cell_value(cell, value, "text")
        result = export_xlsx(grid.snapshot(), "xlsx")
        if not result.get("ok"):
            raise RuntimeErrorResponse("unsupported_capability", "不能创建灰度记录 XLSX",
                                       "xlsx_export_failed", result.get("error"))
        self._write_new(rel, result["bytes"])
        self._scan_files()
        self._load_grid("wb", rel)
        self.grid_rel_by_role["wb"] = rel
        self.gray_rel = rel

    def document_view(self):
        if not self.document:
            raise RuntimeErrorResponse("not_found", "项目中没有可读 DOCX 文件", "document_not_found")
        dynamic = self.document.field_display(self.document_dynamic_field) if self.document_dynamic_field else None
        frozen = self.document.field_display(self.document_frozen_field) if self.document_frozen_field else None
        return {"path": self.document_rel, "title": self.document.title,
                "blocks": self.document.paragraph_texts(), "dynamic": dynamic, "frozen": frozen,
                "dynamicFieldId": self.document_dynamic_field, "frozenFieldId": self.document_frozen_field,
                "citations": self.citation_port.citations() if self.citation_port else [],
                "bibliography": self.citation_port.bibliography_texts() if self.citation_port else [],
                "style": self.citation_port.style if self.citation_port else None,
                "saveStage": self.save_stage}

    def document_insert_text(self, text):
        if not self.document:
            raise RuntimeErrorResponse("not_found", "DOCX 会话未打开", "document_not_open")
        result = self.document.insert_paragraph(str(text), "Normal")
        if not result.get("ok"):
            raise RuntimeErrorResponse("validation_failed", "正文插入失败", "document_insert_failed", result.get("error"))
        self._mark_document_draft()
        return self.document_view()

    def document_insert_citation(self, entry_id, page=None):
        if not self.citation_port or not self.document_intro:
            raise RuntimeErrorResponse("not_found", "引文或正文锚点不存在", "citation_port_unavailable")
        result = self.citation_port.insert_citation(entry_id, page=page, after_block_id=self.document_intro)
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "validation_failed"),
                                       result.get("error", {}).get("message", "引文插入失败"),
                                       details=result.get("error", {}).get("details"))
        self.citation_port.refresh_citations()
        if not self.document_bibliography_id:
            bib = self.document.insert_bibliography(title="参考文献", style=self.citation_port.style)
            if bib.get("ok"):
                self.document_bibliography_id = bib.get("bibId") or (bib.get("result") or {}).get("bibId")
        self.document.update_fields()
        self._mark_document_draft()
        return self.document_view()

    def document_set_citation_style(self, style):
        if not self.citation_port:
            raise RuntimeErrorResponse("not_found", "引文服务未打开", "citation_port_unavailable")
        if style not in ("numeric", "author-year"):
            raise RuntimeErrorResponse("invalid_request", "引文样式不受支持", "invalid_citation_style")
        self.citation_port.style = style
        result = self.citation_port.refresh_citations()
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "validation_failed"),
                                       result.get("error", {}).get("message", "引文刷新失败"))
        self.document.update_fields()
        self._mark_document_draft()
        return self.document_view()

    def document_open(self, rel):
        if Path(str(rel or "")).suffix.lower() != ".docx":
            raise RuntimeErrorResponse("unsupported_capability", "论文工作区当前只接受 DOCX",
                                       "unsupported_document_format", {"path": rel})
        self._project_child(rel)
        raw = self._read(rel)
        parsed = read_docx(raw, Path(rel).name)
        # Parse before switching the active session so a rejected format leaves it intact.
        new_document = DocumentSession.from_snapshot(parsed["snapshot"],
                                                     session_id="mac-doc-" + self._session_nonce)
        self.document = None
        self.document_rel = rel
        self.document = new_document
        self.document_parts = parsed.get("preservedParts") or {}
        self.document_source_hash = _sha(raw)
        self.document_draft_hash = None
        self.document_dynamic_field = next((fid for fid, f in self.document.fields.items()
                                            if f.get("dynamic") and f.get("fieldName") == "pValue"), None)
        self.document_frozen_field = next((fid for fid, f in self.document.fields.items()
                                           if f.get("frozen") and f.get("fieldName") == "pValue"), None)
        self.document_intro = next((b.get("id") for b in self.document.blocks
                                    if b.get("type") == "paragraph"), None)
        if not self.document_dynamic_field and self.document_intro and self.paper_result():
            created = self.document.insert_field(self._analysis_binding(), field_name="pValue", label="P",
                                                  in_paragraph_id=self.document_intro)
            if created.get("ok"):
                self.document_dynamic_field = created.get("fieldId") or (created.get("result") or {}).get("fieldId")
        if self.references:
            self.citation_port = CitationPort(self.references, self.document,
                                              session_id="mac-cite-" + self._session_nonce)
        self.document_bibliography_id = None
        self._document_publish_current()
        return self.document_view()

    def references_open(self, rel):
        suffix = Path(str(rel or "")).suffix.lower()
        if suffix not in (".ris", ".bib"):
            raise RuntimeErrorResponse("unsupported_capability", "文献库仅支持 RIS/BibTeX 明确子集",
                                       "unsupported_reference_format", {"path": rel})
        self._project_child(rel)
        raw = self._read(rel)
        text = raw.decode("utf-8-sig", "strict")
        session = ReferenceSession("mac-refs-" + self._session_nonce)
        result = (session.import_ris(text, source_name=Path(rel).name, on_duplicate="import")
                  if suffix == ".ris" else session.import_bibtex(text, source_name=Path(rel).name,
                                                                  on_duplicate="import"))
        if not result.get("ok"):
            raise RuntimeErrorResponse("unsupported_capability", "文献库解析失败，原件保持不变",
                                       "reference_import_failed", result.get("error"))
        self.references = session
        self.references_rel = rel
        self.references_dirty = False
        self.reference_version_path = None
        if self.references:
            self._attach_reference_files()
        self.citation_port = CitationPort(self.references, self.document,
                                          session_id="mac-cite-" + self._session_nonce) if self.document else None
        return self.references_view()

    def document_upgrade_frozen(self):
        if not self.document or not self.paper_result():
            raise RuntimeErrorResponse("not_found", "动态统计结果尚不可用", "analysis_unavailable")
        payload = self._analysis_binding()
        if self.links:
            state = self.links.node_state(self.link_frozen_id)
            if state.get("ok"):
                upgraded = self.links.upgrade_frozen(self.link_frozen_id, "user", "显式升级论文冻结快照")
                if not upgraded.get("ok"):
                    raise RuntimeErrorResponse(upgraded.get("error", {}).get("code", "validation_failed"),
                                               upgraded.get("error", {}).get("message", "冻结引用升级失败"))
        if self.document_dynamic_field:
            created = self.document.insert_field(payload, frozen=True, field_name="pValue", label="P",
                                                 after_block_id=self.document.blocks[-1].get("id") if self.document.blocks else None)
            if created.get("ok"):
                self.document_frozen_field = (created.get("result") or {}).get("fieldId")
        self._mark_document_draft()
        self._save_workspace_state()
        return self.document_view()

    def _mark_document_draft(self):
        if not self.document or not self.document_rel:
            return
        result = export_docx(self.document.export_snapshot(), "docx", self.document_parts)
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "unsupported_capability"),
                                       result.get("error", {}).get("message", "DOCX 导出失败"),
                                       details=result.get("error", {}).get("details"))
        self.drafts[self.document_rel] = result["bytes"]
        self.confirmed.pop(self.document_rel, None)
        self.confirmed_paths.pop(self.document_rel, None)
        self.save_stage = "draft"

    def references_view(self):
        if not self.references:
            raise RuntimeErrorResponse("not_found", "项目中没有 RIS/BibTeX 文献库", "references_not_found")
        entries = self.references.search_entries("")
        exists = []
        for entry in entries:
            attachments = self.references.attachments_for(entry.get("entryId"))
            for att in attachments:
                if att.get("kind") == "sandbox-ref":
                    p = self._project_child(att.get("sandboxRef", ""), allow_missing=True)
                    exists.append({"attachmentId": att.get("attachmentId"), "path": att.get("sandboxRef"),
                                   "exists": p.is_file() and not p.is_symlink()})
        dups = self.references.find_duplicates()
        return {"path": self.references_rel, "entries": entries,
                "duplicates": dups.get("groups", []), "attachmentChecks": exists,
                "undo": len(self.references.undo_stack), "redo": len(self.references.redo_stack)}

    def references_merge(self, primary, duplicate):
        result = self.references.merge_entries(primary, duplicate)
        if not result.get("ok"):
            raise RuntimeErrorResponse(result.get("error", {}).get("code", "validation_failed"),
                                       result.get("error", {}).get("message", "文献合并失败"),
                                       details=result.get("error", {}).get("details"))
        if self.citation_port:
            self.citation_port.refresh_citations()
        self.references_dirty = True
        self.save_stage = "draft"
        return self.references_view()

    def history(self, undo, role=None):
        if role in ("prism", "data"):
            return self.prism_call("undo" if undo else "redo", {})
        role = role or ("wb" if self.image else self.active_grid_role if self.active_grid_role else
                        "refs" if self.references else "experiment")
        if role in ("experiment", "control", "wb"):
            session = self.grid_sessions.get(role)
            if not session:
                return {"noChange": True, "role": role}
            result = session.undo() if undo else session.redo()
            if result.get("ok"):
                self._mark_grid_draft(role)
                self._stats_sync(run=True)
                self._document_publish_current()
            return {"result": result, "grid": self.grid_view(role), "stats": self.stats_view()}
        if role == "refs" and self.references:
            result = self.references.undo() if undo else self.references.redo()
            if self.citation_port:
                self.citation_port.refresh_citations()
            self.references_dirty = True
            self.save_stage = "draft"
            return {"result": result, "references": self.references_view()}
        if role == "paper" and self.document:
            result = self.document.undo() if undo else self.document.redo()
            self._mark_document_draft()
            return {"result": result, "document": self.document_view()}
        return {"noChange": True, "role": role}

    def save_draft(self):
        self._require_project()
        if not self.drafts and not self.references_dirty:
            raise RuntimeErrorResponse("invalid_request", "没有待保存草稿", "no_draft")
        out = []
        for rel, data in sorted(self.drafts.items()):
            target = WORKSPACE_DIR + "/drafts/" + _sha(rel.encode("utf-8")) + ".draft"
            self._write_private(target, data)
            self.draft_paths[rel] = target
            out.append({"source": rel, "draft": target, "sha256": _sha(data), "bytes": len(data)})
        if self.references_dirty and self.references:
            payload = {"schema": "mac-reference-library.draft.v1", "source": self.references_rel,
                       "snapshot": self.references.to_snapshot(), "citationPort": self._citation_snapshot()}
            raw = json.dumps(_json_safe(payload), ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
            target = WORKSPACE_DIR + "/drafts/references-" + _sha((self.references_rel or "").encode("utf-8")) + ".draft.json"
            self._write_private(target, raw)
            out.append({"source": self.references_rel, "kind": "reference-library", "draft": target,
                        "sha256": _sha(raw), "bytes": len(raw)})
        self.save_stage = "draft"
        self._save_workspace_state()
        return {"stage": self.save_stage, "files": out, "originalsUnchanged": True}

    def confirm_version(self):
        self._require_project()
        if not self.drafts and not self.references_dirty:
            raise RuntimeErrorResponse("invalid_request", "没有待确认草稿", "no_draft")
        version = time.strftime("v%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
        out = []
        for rel, data in sorted(self.drafts.items()):
            target = WORKSPACE_DIR + "/versions/" + version + "/" + rel.replace("/", "__")
            self._write_private(target, data)
            self.confirmed_paths[rel] = target
            self.confirmed[rel] = data
            out.append({"source": rel, "version": target, "sha256": _sha(data), "bytes": len(data)})
        if self.references_dirty and self.references:
            payload = {"schema": "mac-reference-library.version.v1", "source": self.references_rel,
                       "snapshot": self.references.to_snapshot(), "citationPort": self._citation_snapshot()}
            raw = json.dumps(_json_safe(payload), ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
            target = WORKSPACE_DIR + "/versions/" + version + "/references.workspace.json"
            self._write_private(target, raw)
            self.reference_version_path = target
            out.append({"source": self.references_rel, "kind": "reference-library", "version": target,
                        "sha256": _sha(raw), "bytes": len(raw)})
        self.save_stage = "confirmed"
        if self.document:
            self.document_source_hash = _sha(self.file_bytes.get(self.document_rel, b""))
            self.document_draft_hash = _sha(self.drafts[self.document_rel]) if self.document_rel in self.drafts else None
        self._save_workspace_state()
        return {"stage": self.save_stage, "versionId": version, "files": out,
                "originalsUnchanged": True}

    def commit_originals(self):
        self._require_project()
        if self.save_stage != "confirmed":
            raise RuntimeErrorResponse("invalid_request", "请先保存草稿并确认项目版本", "confirmation_required")
        if not self.drafts:
            if self.references_dirty and self.reference_version_path:
                self.references_dirty = False
                self.save_stage = "clean"
                self._save_workspace_state()
                return {"stage": self.save_stage, "committed": [], "backupCreated": False,
                        "originalsUnchanged": True, "workspaceVersion": self.reference_version_path,
                        "reason": "reference-library-version-is-internal-workspace-state"}
            raise RuntimeErrorResponse("invalid_request", "没有待写入草稿", "no_draft")
        items = []
        for rel, data in sorted(self.drafts.items()):
            expected = self.file_fingerprints.get(rel)
            if not expected:
                raise RuntimeErrorResponse("fingerprint_mismatch", "缺少原件基线指纹，已阻止覆盖",
                                           "missing_original_fingerprint", {"path": rel}, True,
                                           ["compare", "reload", "saveAs"])
            items.append({"path": rel, "data": data, "expected_fingerprint": expected})
        payload_key = "mac-batch-" + _sha("".join(
            item["path"] + ":" + _sha(item["data"]) for item in items).encode("utf-8"))
        response = self.fileio.commit_batch(items, idempotency_key=payload_key)
        if not response.get("ok"):
            err = response.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "internal_error"),
                                       err.get("message", "原件事务提交失败"),
                                       err.get("reason"), err.get("details"),
                                       err.get("recoverable", False), err.get("actions", ["none"]))
        results = []
        receipts = response.get("items") or []
        for index, (rel, data) in enumerate(sorted(self.drafts.items())):
            receipt = receipts[index] if index < len(receipts) else {}
            results.append({"path": rel, "backup": receipt.get("backupPath"),
                            "sha256": _sha(data), "receipt": receipt})
            self.file_bytes[rel] = data
            self.file_fingerprints[rel] = "sha256:" + _sha(data)
            if rel == self.document_rel:
                self.document_source_hash = _sha(data)
                self.document_draft_hash = _sha(data)
            self._record_project_asset(rel, data)
        self.drafts = {}
        self.draft_paths = {}
        self.confirmed = {}
        self.confirmed_paths = {}
        self.references_dirty = False
        self.save_stage = "clean"
        self._scan_files()
        self._save_workspace_state()
        return {"stage": self.save_stage, "committed": results, "backupCreated": True,
                "transaction": response}

    def save_as(self, rel, dest_name=None):
        self._require_project()
        if rel not in self.drafts:
            raise RuntimeErrorResponse("not_found", "草稿路径不存在", "draft_not_found", {"path": rel})
        source = Path(rel)
        base = Path(dest_name or (source.stem + "_安全副本" + source.suffix)).name
        if not base or base in (".", ".."):
            raise RuntimeErrorResponse("invalid_request", "另存名称无效", "invalid_filename")
        candidate = source.with_name(base).as_posix()
        p = self._project_child(candidate, allow_missing=True)
        if p.exists():
            candidate = source.with_name(source.stem + "_安全副本-" + secrets.token_hex(3) + source.suffix).as_posix()
        self._write_new(candidate, self.drafts[rel])
        self._scan_files()
        return {"path": candidate, "sha256": _sha(self.drafts[rel]), "originalsUnchanged": True}

    def reload_original(self, rel):
        self._require_project()
        if rel not in self.drafts:
            raise RuntimeErrorResponse("not_found", "没有对应草稿", "draft_not_found", {"path": rel})
        self.drafts.pop(rel, None)
        self.confirmed.pop(rel, None)
        self.draft_paths.pop(rel, None)
        self.confirmed_paths.pop(rel, None)
        self.save_stage = "draft" if self.drafts else "clean"
        if rel in self.grid_rel_by_role.values():
            role = next(k for k, v in self.grid_rel_by_role.items() if v == rel)
            self._load_grid(role, rel)
            self._stats_sync(run=True)
            self._document_publish_current()
        elif rel == self.document_rel:
            self._close_document()
            parsed = read_docx(self._read(rel), Path(rel).name)
            self._new_document(parsed, rel, _sha(self.file_bytes[rel]))
        self.file_fingerprints[rel] = "sha256:" + _sha(self._read(rel))
        return {"path": rel, "reloaded": True, "sha256": _sha(self.file_bytes[rel]),
                "saveStage": self.save_stage}

    def _close_document(self):
        self.document = None
        self.citation_port = None
        self.document_parts = {}

    def _presets_call(self, kind, params):
        from runtime.user_presets import (
            load_presets, upsert_wb_group, delete_wb_group, rename_wb_group,
            save_custom_palette, delete_custom_palette, set_wb_auto_crop,
        )
        params = dict(params or {})
        try:
            if kind == "get":
                return load_presets()
            if kind == "wb_group":
                action = params.get("action", "upsert")
                if action in ("upsert", "touch"):
                    return upsert_wb_group(params.get("name"), params.get("color"))
                if action == "delete":
                    return delete_wb_group(params.get("name"))
                if action == "rename":
                    return rename_wb_group(params.get("oldName"), params.get("newName"))
                raise ValueError("未知的分组预设操作")
            if kind == "palette":
                action = params.get("action", "save")
                if action == "save":
                    saved, pid = save_custom_palette(params.get("id"), params.get("label"), params.get("colors"))
                    return {"presets": saved, "paletteId": pid}
                if action == "delete":
                    saved = delete_custom_palette(params.get("id"))
                    return {"presets": saved}
                raise ValueError("未知的配色预设操作")
            if kind == "settings":
                if "wbAutoCrop" in params:
                    return set_wb_auto_crop(bool(params.get("wbAutoCrop")))
                return load_presets()
            raise ValueError("未知的预设类型")
        except ValueError as exc:
            raise RuntimeErrorResponse("validation_failed", str(exc), "invalid_preset")

    def close(self):
        self._close_sessions()
        return {"closed": True}

    def prism_call(self, method, params):
        self._require_project()
        try:
            result = self.workbench.call(method, params, self._measurement_rows())
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError, OSError) as exc:
            raise RuntimeErrorResponse("validation_failed", str(exc), getattr(exc, "reason", None) or str(exc).split(" · ")[0], recoverable=True)
        if result.pop("publish", False):
            self._document_publish_current()
            self._save_workspace_state()
        result["projectSaveStage"] = self.save_stage
        if method=="prism.analysis.select_for_paper":
            result.update(documentDynamicUpdated=bool(self.document and self.document_dynamic_field), frozenUnchanged=True)
        return result

    def paper_result(self):
        if getattr(self, "workbench", None) and self.workbench.state["paperBinding"].get("analysisId"):
            return self.workbench.paper()
        return self.analysis_result

    def dispatch(self, method, params):
        params = params if isinstance(params, dict) else {}
        routes = {
            "ping": lambda: {"ready": True, "pid": os.getpid(), "projectPath": self.project_path},
            "project.open": lambda: self.project_open(params.get("path")),
            "project.create_demo": lambda: self.project_create_demo(params.get("parent")),
            "project.import_images": lambda: self.project_import_images(params.get("paths")),
            "project.summary": self.project_summary,
            "project.files": self.project_files,
            "grid.open": lambda: self.grid_open(params.get("role", "experiment"), params.get("path")),
            "grid.view": lambda: self.grid_view(params.get("role")),
            "grid.edit": lambda: self.grid_edit(params.get("role", "experiment"), params.get("cell"),
                                                   params.get("value", ""), params.get("valueType")),
            "prism.workspace": lambda: self.prism_call(method, params),
            "prism.table.create": lambda: self.prism_call(method, params),
            "prism.table.import_image": lambda: self.prism_call(method, params),
            "prism.table.paste": lambda: self.prism_call(method, params),
            "prism.table.edit": lambda: self.prism_call(method, params),
            "prism.table.exclude": lambda: self.prism_call(method, params),
            "prism.table.structure": lambda: self.prism_call(method, params),
            "prism.analysis.run": lambda: self.prism_call(method, params),
            "prism.analysis.select_for_paper": lambda: self.prism_call(method, params),
            "prism.graph.render": lambda: self.prism_call(method, params),
            "prism.graph.update_style": lambda: self.prism_call(method, params),
            "prism.graph.export_svg": lambda: self.prism_call(method, params),
            "prism.figure.create": lambda: self.prism_call(method, params),
            "prism.figure.update": lambda: self.prism_call(method, params),
            "prism.figure.export_svg": lambda: self.prism_call(method, params),
            "stats.view": self.stats_view,
            "stats.set_welch": lambda: self.stats_set_welch(params.get("welch", False), params.get("legacyOnly", False)),
            "stats.configure": lambda: self.stats_configure(params.get("source"), params.get("mode"),
                                                              params.get("metric"), params.get("timepoint"),
                                                              params.get("channel"), params.get("keepBinding", False)),
            "presets.get": lambda: self._presets_call("get", params),
            "presets.wb_group": lambda: self._presets_call("wb_group", params),
            "presets.palette": lambda: self._presets_call("palette", params),
            "presets.settings": lambda: self._presets_call("settings", params),
            "image.open": lambda: self.image_open(params.get("path"), params.get("channel", "gray"),
                                                    params.get("profile"), params.get("rotationDeg"),
                                                    params.get("padColor")),
            "image.set_display": lambda: self.image_set_display(params),
            "image.profile": lambda: self.image_profile_compute(params),
            "image.profile_recompute": lambda: self.image_profile_recompute(params),
            "image.measure_batch": lambda: self.image_measure_batch(params),
            "image.measure_batch_undo": self.image_measure_batch_undo,
            "image.wb_pair_preview": lambda: self.image_wb_pair_preview(params),
            "wb_slot.open": lambda: self.wb_slot_open(params),
            "wb_slot.update": lambda: self.wb_slot_update(params),
            "wb_slot.sync_blot": lambda: self.wb_slot_sync_blot(params),
            "wb_slot.send_to_prism": lambda: self.wb_slot_send_to_prism(params),
            "wb_notebook.save": lambda: self.wb_notebook_save(params),
            "export.save_asset": lambda: self.export_save_asset(params),
            "image.roi": lambda: self.image_roi(params.get("x"), params.get("y"),
                                                params.get("width"), params.get("height"),
                                                params.get("kind", "rectangle"), params.get("points")),
            "image.measure": lambda: self.image_measure(params),
            "image.threshold": lambda: self.image_threshold(params.get("low"), params.get("high")),
            "image.particles": lambda: self.image_particle_analysis(params.get("low"), params.get("high"),
                                                                      params.get("minSize", 0), params.get("maxSize")),
            "image.calibration": lambda: self.image_calibration(params.get("pixelWidth"),
                                                                  params.get("pixelHeight"), params.get("unit", "um")),
            "measurement.point": lambda: self.measurement_manual_point(params.get("action"),
                                                                         params.get("x"), params.get("y"),
                                                                         params.get("radius", 10)),
            "measurement.delete": lambda: self.measurement_delete(params.get("rowId"), params.get("projectId")),
            "document.view": self.document_view,
            "document.open": lambda: self.document_open(params.get("path")),
            "document.insert_text": lambda: self.document_insert_text(params.get("text", "")),
            "document.insert_citation": lambda: self.document_insert_citation(params.get("entryId"), params.get("page")),
            "document.citation_style": lambda: self.document_set_citation_style(params.get("style")),
            "document.upgrade_frozen": self.document_upgrade_frozen,
            "references.view": self.references_view,
            "references.open": lambda: self.references_open(params.get("path")),
            "references.merge": lambda: self.references_merge(params.get("primaryId"), params.get("duplicateId")),
            "history.undo": lambda: self.history(True, params.get("role")),
            "history.redo": lambda: self.history(False, params.get("role")),
            "files.save_draft": self.save_draft,
            "files.confirm": self.confirm_version,
            "files.commit": self.commit_originals,
            "files.save_as": lambda: self.save_as(params.get("path"), params.get("name")),
            "files.reload": lambda: self.reload_original(params.get("path")),
            "runtime.close": self.close,
        }
        if method not in routes:
            raise RuntimeErrorResponse("not_found", "未注册的本地 RPC 方法", "unknown_method",
                                       {"method": method})
        value = routes[method]()
        return _json_safe(value)


def _sanitize_wb_notebook(raw):
    if not isinstance(raw, dict):
        return None
    blots_out = []
    for b in list(raw.get("blots") or [])[:32]:
        if not isinstance(b, dict):
            continue
        lanes_out = []
        for l in list(b.get("lanes") or [])[:64]:
            if not isinstance(l, dict):
                continue
            lanes_out.append({
                "laneIndex": int(l.get("laneIndex") or 1),
                "group": str(l.get("group") or "对照组")[:64],
                "included": l.get("included") is not False,
            })
        strips_out = []
        for s in list(b.get("strips") or [])[:32]:
            if not isinstance(s, dict):
                continue
            roi = s.get("cropRoi")
            clean_roi = None
            if isinstance(roi, dict) and all(k in roi for k in ("x", "y", "width", "height")):
                clean_roi = {k: int(roi[k]) for k in ("x", "y", "width", "height")}
            bounds = s.get("boundaries")
            clean_bounds = [int(v) for v in bounds[:64]] if isinstance(bounds, list) else None
            clean_cb = None
            if isinstance(s.get("customBoxes"), list):
                clean_cb = []
                for cb in s["customBoxes"][:32]:
                    if isinstance(cb, dict) and "cx" in cb and "cy" in cb:
                        clean_cb.append({"cx": round(float(cb["cx"]), 1), "cy": round(float(cb["cy"]), 1)})
            q_method = s.get("quantMethod")
            if q_method not in ("uniform_box", "profile_peak"):
                q_method = "uniform_box"
            bg_m = s.get("bgMethod")
            if bg_m not in ("ring_mean", "ring_median"):
                bg_m = "ring_mean"
            strips_out.append({
                "slotId": str(s.get("slotId") or "")[:80],
                "role": "internal" if s.get("role") == "internal" else "target",
                "proteinName": str(s.get("proteinName") or "")[:80],
                "denominatorSlotId": s.get("denominatorSlotId"),
                "path": str(s.get("path") or "")[:400],
                "imageFile": str(s.get("imageFile") or "")[:160],
                "channel": str(s.get("channel") or "gray")[:16],
                "rotationDeg": float(s.get("rotationDeg") or 0.0),
                "padColor": str(s.get("padColor") or "FFFFFF")[:12],
                "laneOffset": int(s.get("laneOffset") or 0),
                "polarity": str(s.get("polarity") or "dark_bands")[:20],
                "baseline": str(s.get("baseline") or "local")[:20],
                "smoothing": int(s.get("smoothing") or 3),
                "sensitivity": float(s.get("sensitivity") if s.get("sensitivity") is not None else 0.65),
                "cropRoi": clean_roi,
                "autoCropped": bool(s.get("autoCropped")),
                "boxKind": str(s.get("boxKind") or "already_cropped")[:40],
                "quantMethod": q_method,
                "boxW": (int(s["boxW"]) if s.get("boxW") else None),
                "boxH": (int(s["boxH"]) if s.get("boxH") else None),
                "bgBandPx": max(1, min(64, int(s.get("bgBandPx") or 8))),
                "bgMethod": bg_m,
                "customBoxes": clean_cb,
                "firstLaneMarker": bool(s.get("firstLaneMarker")),
                "visualBrightness": max(0.5, min(2.5, float(s.get("visualBrightness") if s.get("visualBrightness") is not None else 1.0))),
                "visualContrast": max(0.5, min(3.0, float(s.get("visualContrast") if s.get("visualContrast") is not None else 1.0))),
                "boundaries": clean_bounds,
                "manualSplits": bool(s.get("manualSplits")),
                "keepEmptySegments": bool(s.get("keepEmptySegments")),
                "markerBandNumbers": sorted({int(v) for v in (s.get("markerBandNumbers") or []) if int(v) >= 1})[:16],
            })
        blots_out.append({
            "id": str(b.get("id") or "")[:64],
            "name": str(b.get("name") or "")[:80],
            "lanes": lanes_out,
            "strips": strips_out,
        })
    return {
        "version": 1,
        "activeBlotId": str(raw.get("activeBlotId") or "")[:64],
        "activeBrushGroup": str(raw.get("activeBrushGroup") or "对照组")[:64],
        "normMode": str(raw.get("normMode") or "fold_change_per_blot")[:40],
        "controlGroup": str(raw.get("controlGroup") or "")[:64],
        "mergeBlotIds": [str(x)[:64] for x in list(raw.get("mergeBlotIds") or [])[:32]],
        "activeTargetKey": str(raw.get("activeTargetKey") or "")[:80],
        "blots": blots_out,
    }


def _error_for(exc):
    if isinstance(exc, RuntimeErrorResponse):
        return exc.payload
    return {"code": "internal_error",
            "message": "处理请求时遇到内部错误，已记录详情，请重试或重启工作站。",
            "reason": type(exc).__name__,
            "details": {"detail": str(exc)[:300]},
            "recoverable": True, "actions": ["retry"]}


def run_rpc():
    runtime = MacRuntime()
    for line_no, line in enumerate(sys.stdin, 1):
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or "id" not in request or not isinstance(request.get("method"), str):
                raise RuntimeErrorResponse("invalid_request", "RPC 请求需包含 id 和 method", "invalid_rpc")
            request_id = request["id"]
            try:
                result = runtime.dispatch(request["method"], request.get("params") or {})
                response = {"id": request_id, "ok": True, "result": result, "error": None}
            except Exception as exc:
                if not isinstance(exc, RuntimeErrorResponse):
                    print("mac_bridge error: " + traceback.format_exc(), file=sys.stderr, flush=True)
                response = {"id": request_id, "ok": False, "result": None, "error": _error_for(exc)}
            sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
            if request.get("method") == "runtime.close":
                break
        except Exception as exc:
            print("mac_bridge malformed request line %d: %s" % (line_no, exc), file=sys.stderr, flush=True)
            response = {"id": None, "ok": False, "result": None, "error": _error_for(exc)}
            sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
    runtime.close()


if __name__ == "__main__":
    run_rpc()
