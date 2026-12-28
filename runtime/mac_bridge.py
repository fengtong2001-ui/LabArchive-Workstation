#!/usr/bin/env python3
"""Offline JSON Lines RPC composition root for the macOS workbench.

The process owns one project/session graph.  It receives no shell commands from the
web view, never evaluates project files, and confines project file access to the
directory explicitly selected by the native host.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import errno
import os
import re
import secrets
import sys
import math
import shutil
import tempfile
import time
import threading
import traceback
import uuid
from collections import OrderedDict
from pathlib import Path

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
from runtime import authoritative_stats as auth
from runtime.prism_workspace import digest
from editors.references.citation_port import CitationPort
from editors.references.session import ReferenceSession
from hosts.fileio import FileTransactionManager
from runtime.imagej_v2 import client as ij
from runtime.image_channels import ImageConversionError, dispose_prepared, prepare_image, _png_gray
from runtime.gel_profile import (analyze_pixels, detect_wb_crop_roi, equal_lane_boundaries,
                                 infer_roi_polarity, safe_relative_ratio)
from runtime.wb_box_quant import (decode_gray_native, detect_uniform_boxes, native_profile,
                                  measure_centers, _estimate_tilt_deg, _band_components,
                                  _vertical_track_and_fwhm,
                                  rotate_native_bilinear,
                                  write_native_gray_png)
from runtime.wb_pairing import (find_existing_blot_protein_rows, infer_protein_from_filename,
                                next_blot_id, pair_normalize_wb, summarize_wb_blots)


ALLOWED_SUFFIXES = {".xlsx", ".xlsm", ".csv", ".tsv", ".txt", ".docx", ".png", ".tif", ".tiff", ".jpg", ".jpeg",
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
    "AT1": "阳性平均强度(MFI)", "AU1": "阳性积分光密度(IOD)", "AV1": "平均光密度(AOD)",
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
                           "laneIndex": "AP", "proteinRole": "AQ", "proteinName": "AR", "blotId": "AS",
                           "positiveInsideMean": "AT", "positiveIod": "AU", "aod": "AV"})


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


class _PendingCommit:
    """Suspend the original call just before publication. Only one owner at a time."""
    def __init__(self):
        self.ticket = secrets.token_hex(16)
        self.ready = threading.Event()
        self.decision = threading.Event()
        self.commit = False
        self.reached = False
        self.error = self.value = None

    def checkpoint(self):
        if self.reached:
            return
        self.reached = True
        self.ready.set()
        if not self.decision.wait(45) or not self.commit:
            raise RuntimeErrorResponse("run_cancelled", "已取消，未写入项目", "user_cancelled")


class MacRuntime:
    def __init__(self):
        self._pending_commit = None
        self.project_root = None
        self.project_id = None
        self.project_session_id = None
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
        self.image_float_range = None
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
        self._thumb_cache = OrderedDict()
        self._rgb_preview_cache = OrderedDict()
        self.workspace_warnings = []
        self.image_batch_undo_rows = []
        self.image_threshold_result = None
        self.transwell_particles = []
        self.transwell_manual = []
        self._point_undo, self._point_redo = [], []
        self._transwell_manual_seq = 0
        self._transwell_delete_seq = 0
        self._transwell_last_params_sig = None
        self.transwell_meta = {}
        self.transwell_stain_result = None
        self._cck8_corrupt_warning = None
        self._cck8_corrupt_backup = None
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
        self.confirm_intent_id = None
        self.confirm_intent_seq = 0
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
                 "confirmIntentId": self.confirm_intent_id,
                 "confirmIntentSeq": self.confirm_intent_seq,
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
        ij.close()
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
        self._thumb_cache = OrderedDict()
        self._rgb_preview_cache = OrderedDict()
        self.image_batch_undo_rows = []
        self.image_source_sha256 = None
        self.image_conversion = None
        self.image_precision_limit = None
        self.image_float_range = None
        self.image_threshold_result = None
        self.transwell_particles = []
        self.transwell_manual = []
        self._point_undo, self._point_redo = [], []
        self._transwell_manual_seq = 0
        self._transwell_delete_seq = 0
        self._transwell_last_params_sig = None
        self.transwell_meta = {}
        self.transwell_stain_result = None
        self._cck8_corrupt_warning = None
        self._cck8_corrupt_backup = None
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
        if self.workbench is not None:
            try:
                self.workbench.flush_disk()
            except Exception:
                pass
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

    def project_reload_current(self):
        """Reload the currently open project from disk without accepting any caller-supplied path."""
        self._require_project()
        if not self.project_path:
            raise RuntimeErrorResponse("project_not_open", "尚未打开项目", "project_not_open")
        return self.project_open(self.project_path)

    def project_open(self, path):
        p = Path(str(path or "")).expanduser()
        if not p.is_absolute():
            raise RuntimeErrorResponse("invalid_request", "项目路径必须由系统文件面板提供",
                                       "absolute_project_path_required")
        if p.is_symlink() or not p.is_dir():
            raise RuntimeErrorResponse("invalid_request", "项目路径必须是本地目录",
                                       "project_directory_required", {"path": str(p)})
        p = p.resolve()
        # Validate the prospective workspace before releasing the previous project.
        from runtime.prism_workspace import Workspace
        try:
            candidate = Workspace(p)
        except (ValueError, OSError, KeyError) as exc:
            raise RuntimeErrorResponse("validation_failed", "无法读取 Prism 工作区", str(exc))
        self._close_sessions()
        self.project_session_id = secrets.token_hex(16)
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
        self.confirm_intent_id = None
        self.confirm_intent_seq = 0
        self.save_stage = "clean"
        self.references_dirty = False
        self.reference_version_path = None
        try:
            rec = self.fileio.recover_pending()
            if isinstance(rec, dict) and rec.get("ok"):
                if rec.get("recovered") or rec.get("conflicts"):
                    self.workspace_warnings.append(
                        f"打开项目时已自动核验未完成原件事务（已恢复 {len(rec.get('recovered') or [])} 项，冲突 {len(rec.get('conflicts') or [])} 项）。"
                    )
        except Exception:
            pass
        self._scan_files()
        state = self._load_workspace_state()
        if state and state.get("projectId") == self.project_id:
            self.welch = bool(state.get("welch", False))
            self.references_dirty = bool(state.get("referencesDirty", False))
            self.reference_version_path = state.get("referenceVersionPath")
            self.confirm_intent_id = state.get("confirmIntentId")
            self.confirm_intent_seq = int(state.get("confirmIntentSeq", 0) or 0)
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
        self.workbench = candidate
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
        return ImageJEngine(java_path=java, jar_path=jar, helper_classes=classes,
                            heap_mb=ij.get_max_heap_mb())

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
                           "proteinName": cells.get("AR"), "blotId": cells.get("AS"),
                           "positiveInsideMean": cells.get("AT"),
                           "positiveIod": cells.get("AU"), "aod": cells.get("AV")})
        return result

    @staticmethod
    def _sample_sd(values):
        if len(values) < 2:
            return None
        return auth.summary(values)["sd"]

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
        means = [float(auth.np.mean(g["values"])) for g in groups]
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
        try:
            key = digest([groups, self.welch])
            if len(groups) == 2:
                values = auth.ttest(*(g["values"] for g in groups), equal=not self.welch)
                self.analysis_result = dict(ok=True, method="ttest_independent_two_sample",
                    methodLabel="Welch t" if self.welch else "Student t", values=values,
                    groups=[dict(g, **auth.summary(g["values"])) for g in groups],
                    parameters=dict(equal_variance=not self.welch, alternative="two-sided", alpha=.05),
                    engineProvenance=auth.provenance("scipy.stats.ttest_ind", equal_var=not self.welch, alpha=.05))
            else:
                record, comparisons = auth.one_way(groups, "holm")
                entries = [dict(groupA=next(g for g in groups if g["groupId"]==a),
                                groupB=next(g for g in groups if g["groupId"]==b),
                                meanDifference=d,t=t,df=df,rawPValue=raw,adjustedPValue=adj,reject=adj<.05)
                           for a,b,d,t,df,raw,adj in comparisons]
                self.analysis_result = dict(ok=True,method="one_way_anova_fixed_samples",methodLabel="One-way ANOVA",
                    values=dict(fValue=record["F"],pValue=record["pValue"],df1=record["dfBetween"],
                                df2=record["dfWithin"],etaSquared=record["etaSquared"]),
                    groups=[dict(g, **auth.summary(g["values"])) for g in groups],anova=record,
                    multipleComparisons=dict(correctionMethod="holm", comparisons=entries),comparisonError=None,
                    engineProvenance=auth.provenance("scipy.stats.f_oneway", correction="holm",alpha=.05))
            self.analysis_result.update(inputDigest=key,resultVersion="r"+key[:16])
            if self.stats_source == "image":
                self.analysis_result["source"] = dict(kind="image_measurements",mode=self.stats_mode,
                    metric=self.stats_metric,timepoint=self.stats_timepoint,unit=samples[0].get("unit") if samples else None,
                    rowIds=[r.get("rowId") for r in samples])
        except ValueError as exc:
            self.stats_error = dict(reason=str(exc), message="样本方差不足，无法统计")
            return None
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

    def _hub_stats(self):
        """Lightweight project-level counts for the Experiment Hub cards."""
        if not self.project_root:
            return {}
        nb = self.wb_notebook_state if isinstance(self.wb_notebook_state, dict) else {}
        wb_blots = len(nb.get("blots") or [])
        wb_strips = sum(
            1
            for b in (nb.get("blots") or []) if isinstance(b, dict)
            for s in (b.get("strips") or [])
            if isinstance(s, dict) and str(s.get("imagePath") or s.get("path") or "").strip()
        )
        mode_counts = {"wb": 0, "wound": 0, "transwell": 0, "if_ihc": 0}
        for r in self._measurement_rows():
            m = str(r.get("mode") or "").strip().lower()
            if m in mode_counts:
                mode_counts[m] += 1
        img_count = sum(1 for f in self.files if str(f.get("extension") or "").lower() in (".png", ".tif", ".tiff", ".jpg", ".jpeg"))
        data_file_count = sum(1 for f in self.files if str(f.get("extension") or "").lower() in (".xlsx", ".xlsm", ".csv", ".tsv", ".txt"))
        cck8_sources = 0
        try:
            cck8_sess = self._load_cck8_session(create_if_missing=False)
            if isinstance(cck8_sess, dict):
                cck8_sources = len(cck8_sess.get("sources") or [])
        except Exception:
            pass
        ws_state = self.workbench.state if getattr(self, "workbench", None) else {}
        return {
            "images": img_count,
            "dataFiles": data_file_count,
            "wbBlots": wb_blots,
            "wbStrips": wb_strips,
            "wbRecords": mode_counts["wb"],
            "woundRecords": mode_counts["wound"],
            "transwellRecords": mode_counts["transwell"],
            "ifIhcRecords": mode_counts["if_ihc"],
            "cck8Sources": cck8_sources,
            "prismTables": len(ws_state.get("tables") or []),
            "prismAnalyses": len(ws_state.get("analyses") or []),
            "prismGraphs": len(ws_state.get("graphs") or []),
            "prismFigures": len(ws_state.get("figures") or []),
        }

    def project_summary(self):
        store_status = self.project_store.recovery_report() if self.project_store else None
        return {"projectId": self.project_id, "projectSessionId": self.project_session_id, "projectPath": self.project_path,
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
                "hubStats": self._hub_stats(),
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

    def project_import_image_bytes(self, data_base64, filename_hint=None):
        """Decode clipboard/pasted image bytes via PIL and save lossless PNG into images/."""
        self._require_project()
        if not isinstance(data_base64, str) or not data_base64.strip():
            raise RuntimeErrorResponse("invalid_request", "剪贴板图片数据为空", "empty_image_bytes")
        raw_b64 = data_base64.strip()
        if raw_b64.startswith("data:") and "," in raw_b64:
            raw_b64 = raw_b64.split(",", 1)[1]
        if len(raw_b64) > 96 * 1024 * 1024:
            raise RuntimeErrorResponse("validation_failed", "粘贴图片体积超过上限（64 MB）", "image_too_large")
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise RuntimeErrorResponse("validation_failed", "剪贴板图片 Base64 数据无效", "invalid_base64") from exc
        if not raw or len(raw) > 64 * 1024 * 1024:
            raise RuntimeErrorResponse("validation_failed", "剪贴板图片字节大小无效", "invalid_image_size")
        try:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as img:
                fmt = (img.format or "").upper()
                if fmt and fmt not in ("PNG", "JPEG", "TIFF", "BMP", "WEBP"):
                    raise RuntimeErrorResponse("unsupported_capability", "仅支持 PNG/JPEG/TIFF/BMP/WebP 剪贴板图片",
                                               "unsupported_image_format", {"format": fmt})
                img.load()
                if img.mode not in ("L", "I;16", "I;16B", "I;16L", "RGB", "RGBA"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="PNG", compress_level=6)
                png_bytes = buf.getvalue()
        except RuntimeErrorResponse:
            raise
        except Exception as exc:
            raise RuntimeErrorResponse("validation_failed", "剪贴板数据不是有效的图片格式", "invalid_image_data",
                                       {"detail": str(exc)[:200]}) from exc
        images_dir = self._project_child("images", allow_missing=True)
        if images_dir.exists() and not images_dir.is_dir():
            raise RuntimeErrorResponse("permission_denied", "项目 images 路径不是目录", "not_a_directory",
                                       {"path": "images"})
        images_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
        stem = "pasted-" + stamp
        if isinstance(filename_hint, str) and filename_hint.strip():
            safe_hint = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+", "-", Path(filename_hint).stem).strip("-")[:32]
            if safe_hint and not safe_hint.lower().startswith("pasted-"):
                stem = f"pasted-{stamp}-{safe_hint}"
        name = stem + ".png"
        ordinal = 2
        while (images_dir / name).exists():
            name = f"{stem}-{ordinal}.png"
            ordinal += 1
        relative = "images/" + name
        self._write_new(relative, png_bytes)
        imported = [{"path": relative, "bytes": len(png_bytes), "sha256": _sha(png_bytes)}]
        self._scan_files()
        self._record_project_asset(relative, png_bytes)
        self.image_rel = relative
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
        if role == "wb":
            self._recompute_wound_healing_rates()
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
                            "mean": float(auth.np.mean(g["values"])) if g["values"] else None,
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
            if not (session.select_range(f"A{first+1}:AV{last+1}", sheet["name"]).get("ok")
                    and session.copy_selection(sheet["name"]).get("ok")
                    and session.paste_clipboard(f"A{first}", sheet["name"],
                                                command_id="measurement-delete-" + secrets.token_hex(5)).get("ok")):
                raise RuntimeErrorResponse("validation_failed", "测量记录无法移动", "measurement_shift_failed")
        finally:
            session.selection, session.clipboard = selection, clipboard

        if staged:
            return
        self._recompute_wound_healing_rates()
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
        """Rebuild the selected native channel from the read-only source at one total angle."""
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
            prepared_path, prepared = prepare_image(source, channel)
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
                depth = prepared["convertedBitDepth"]
                w,h,pixels = rotate_native_bilinear(prepared["convertedWidth"],prepared["convertedHeight"],
                                                    prepared["pixelsNative"],depth,normalized,pad)
                write_native_gray_png(rotated,w,h,pixels,depth)
                profile_source = dict(width=w,height=h,pixels=pixels,depth=depth)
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
            self._before_commit()
            if self.image is not None:
                self.image.close_image()
                self.image = None
            if self.image_conversion_temp:
                shutil.rmtree(self.image_conversion_temp, ignore_errors=True)
            if self.image_rotation_temp:
                shutil.rmtree(self.image_rotation_temp, ignore_errors=True)
            self.image = opened
            self.image_version = secrets.token_hex(12)
            self.image_profile = profile
            self.image_channel = channel
            self.image_source_sha256 = prepared.get("originalSha256")
            self.image_conversion = prepared.get("conversion")
            self.image_precision_limit = prepared.get("precisionLimit")
            self.image_float_range = (
                {"float32Converted": True, "floatMin": prepared.get("floatMin"), "floatMax": prepared.get("floatMax")}
                if prepared.get("float32Converted") else None
            )
            self.image_quant_path = Path(derived_path)
            if base and not reuse:
                dispose_prepared(base[2])
                self._rotation_base = None
            if "pixels8" in prepared:
                self._rotation_base = (key, prepared_path, prepared)
                if not normalized:
                    profile_source = dict(width=prepared["convertedWidth"], height=prepared["convertedHeight"],
                                          pixels=prepared["pixelsNative"], depth=prepared["convertedBitDepth"])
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
            self._point_undo, self._point_redo = [], []
            self._transwell_manual_seq = 0
            self._transwell_delete_seq = 0
            self._transwell_last_params_sig = None
            self.transwell_meta = {}
            self.transwell_stain_result = None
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
        except RuntimeErrorResponse:
            self.image_rel = previous_rel
            raise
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
                "imageVersion": self.image_version,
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
                "float32Converted": bool((self.image_float_range or {}).get("float32Converted", False)),
                "floatMin": (self.image_float_range or {}).get("floatMin"),
                "floatMax": (self.image_float_range or {}).get("floatMax"),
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
        plane = decode_gray_native(path)
        return plane["width"],plane["height"],plane["pixelsNative"]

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
            result = native_profile(source["width"], source["height"], source["pixels"], bit_depth=source.get("depth", 16 if getattr(source["pixels"],"itemsize",1)==2 else 8),
                                    rolling_radius=options.get("rollingBallRadius",0),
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
                   ("roi", "polarity", "axis", "smoothing", "sensitivity", "minProminence", "rollingBallRadius",
                    "minPeakDistance", "baseline", "referencePeak", "bandMetadata") if key in params}
        result = self._analyze_current_profile(options)
        return result

    def image_profile_recompute(self, params=None):
        params = dict(params or {})
        current = self.image_profile_result or {}
        if not current or params.get("profileId") != current.get("profileId"):
            raise RuntimeErrorResponse("conflict", "图像或波峰结果已变化，请重新扫描", "stale_profile")
        options = {key: current.get(key) for key in
                   ("roi", "polarity", "axis", "smoothing", "sensitivity", "minProminence", "rollingBallRadius",
                    "minPeakDistance", "baseline", "referencePeak")}
        # Keep user-facing source options alongside the result arrays.
        options.update({key: current.get(key) for key in ("smoothing", "polarity", "axis", "baseline")})
        for key in ("boundaries", "bandMetadata", "baseline", "referencePeak", "rollingBallRadius"):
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
        # Raw rectangle statistics stay separate from baseline-corrected peak integrals.
        boxes = []
        for band in chosen:
            box = dict(profile["roi"])
            start = int(band["left"])
            length = max(1, int(band["right"]) - start)
            if profile["axis"] == "x":
                box.update(x=start, width=length)
            else:
                box.update(y=start, height=length)
            boxes.append(box)
        raw_stats = ij.file_call("measure", self.image_quant_path, boxes=boxes)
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
        self._before_commit()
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
                "imageJStatistics": raw_stats, "engineProvenance": profile.get("engineProvenance"),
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
        try:
            data, _, _ = ij.file_call("display", target, mw=max_width)
            return "data:image/png;base64," + data
        except (ValueError,OSError):
            return None

    def image_thumbnail(self, params=None):
        """Fast project-confined thumbnail preview (<=240x160 default) with LRU cache."""
        self._require_project()
        params = dict(params or {})
        rel = str(params.get("path") or "").strip()
        if not rel:
            raise RuntimeErrorResponse("invalid_request", "缺少图片路径", "invalid_path")
        max_w = max(32, min(480, int(params.get("maxW") or 240)))
        max_h = max(32, min(320, int(params.get("maxH") or 160)))
        target = self._project_child(rel)
        if target.suffix.lower() not in (".png", ".tif", ".tiff", ".jpg", ".jpeg"):
            raise RuntimeErrorResponse("validation_failed", "不支持的图片格式", "unsupported_image")
        st = target.stat()
        key = (str(target), st.st_mtime_ns, st.st_size, max_w, max_h)
        cached = self._thumb_cache.get(key)
        if cached is not None:
            self._thumb_cache.move_to_end(key)
            return cached
        data,tw,th = ij.file_call("display",target,mw=max_w,mh=max_h)
        orig_w,orig_h,_ = ij.file_call("size",target)
        data_url = "data:image/png;base64,"+data
        result = {
            "dataURL": data_url, "width": tw, "height": th,
            "origWidth": orig_w, "origHeight": orig_h,
        }
        self._thumb_cache[key] = result
        self._thumb_cache.move_to_end(key)
        while len(self._thumb_cache) > 128:
            self._thumb_cache.popitem(last=False)
        return result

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
        return _png_gray(w,h,pixels8)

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
        src_sha = _sha(source.read_bytes())
        cache = dict(path=rel,channel=channel,srcSha=src_sha)
        if not src_cache or src_cache.get("srcSha") != src_sha:
            cache["depth"] = ij.file_call("size",source,channel)[2]
        else:
            cache["depth"] = src_cache["depth"]
        plane = decode_gray_native(source,channel,angle=normalized,
                                   pad=round(self._pad_lum8(pad)*(257 if cache["depth"]==16 else 1)))
        preview = _png_gray(plane["width"],plane["height"],plane["pixels8"])
        return dict(path=rel,imageFile=Path(rel).name,originalSha256=src_sha,
                    channel=channel,rotationDeg=angle,padColor=pad,srcCache=cache,
                    pixels=plane.pop("pixels8"),previewDataURL="data:image/png;base64,"+
                    base64.b64encode(preview).decode(),**plane)

    @classmethod
    def _crop_png_data_url(cls,width,height,pixels,roi=None,max_width=1200):
        return ij.display(width,height,pixels,roi,max_width)

    @staticmethod
    def _measure_custom_boxes_fast(w, h, pixels_native, roi, polarity, bit_depth, max_val,
                                   box_w, box_h, bg_band_px, bg_method, smoothing,
                                   custom_boxes, first_lane_marker=False, rolling_radius=0):
        """Batch all manual boxes without redetecting lanes."""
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
        rb = max(0.0, min(500.0, float(rolling_radius or 0.0)))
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
        measures = measure_centers(w,h,pixels_native,raw_centers,uni_w,uni_h,polarity,bg_px,bg_m,max_val,rolling_radius=rb)
        for idx, ((cx_v, cy_v), m) in enumerate(zip(raw_centers, measures), 1):
            bx, by = m["box"]["x"], m["box"]["y"]
            total_net += m["netIntDen"]
            norm_cx = (cx_v - rx) / float(max(1, rw))
            bands.append({
                "number": idx, "left": bx, "right": bx + uni_w - 1,
                "cx": bx + uni_w/2, "cy": by + uni_h/2, "normCx": round(norm_cx, 4),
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
        prov_method = ("ImageJ1.BackgroundSubtracter.rollingBallBackground/ImageJ1.ImageStatistics/scipy.stats.linregress"
                       if rb > 0 else "ImageJ1.ImageStatistics/scipy.stats.linregress")
        return {
            "engineProvenance": auth.provenance(prov_method, imageJ=ij.call("version"),
                                                bgMethod=("rolling_ball" if rb > 0 else bg_m),
                                                rollingBallRadius=rb),
            "width": w, "height": h, "axis": "x", "polarity": polarity,
            "baseline": "local", "smoothing": int(smoothing or 3),
            "positions": [], "raw": [], "smoothed": [],
            "quantMethod": "uniform_box", "bitDepth": int(bit_depth), "maxVal": int(max_val),
            "boxW": uni_w if bands else None, "boxH": uni_h if bands else None,
            "boxes": [b["box"] for b in bands if b.get("box")],
            "bgBandPx": bg_px, "bgMethod": bg_m, "rollingBallRadius": rb,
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
        if "rollingBallRadius" in options:
            try:
                slot["rollingBallRadius"] = max(0.0, min(500.0, float(options.get("rollingBallRadius") or 0.0)))
            except (TypeError, ValueError):
                slot["rollingBallRadius"] = 0.0
        rb_radius = max(0.0, min(500.0, float(slot.get("rollingBallRadius") or 0.0)))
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
                    "bgBandPx": bg_px, "bgMethod": bg_method, "rollingBallRadius": rb_radius,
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
                        None if slot.get("autoCropped") else crop_roi, pol,
                        int(slot.get("bitDepth", 8)), int(slot.get("maxVal", 255)),
                        slot.get("boxW"), slot.get("boxH"),
                        slot.get("bgBandPx", 8), slot.get("bgMethod", "ring_mean") or "ring_mean",
                        int(options.get("smoothing", slot.get("smoothing", 3))),
                        cb_slot, bool(slot.get("firstLaneMarker", False)),
                        rolling_radius=rb_radius,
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
                        rolling_radius=rb_radius,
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
                                        rolling_radius=options.get("rollingBallRadius",slot.get("rollingBallRadius",0)),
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
            slot["rollingBallRadius"] = result["rollingBallRadius"]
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
        if qmethod == "uniform_box" and slot.get("autoCropped"):
            result["roi"] = dict(use_roi)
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
        if opts.get("_autoCrop") and opts.get("boxKind") in ("darkbox_bright_membrane", "darkfield_glow", "brightfield_white_bg"):
            loaded["boxKind"] = opts["boxKind"]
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
        self._before_commit()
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
        alignment = None
        if params.get("autoStraighten", params.get("autoDetectBoxes", False)):
            roi = slot["profile"]["roi"]
            found = _band_components(slot["width"], slot["height"], slot["pixelsNative"],
                                     slot["bitDepth"], roi, slot["polarity"], slot.get("firstLaneMarker"))
            alignment = found[1] if found else dict(reason="insufficient_consensus", correctionDeg=0.)
            delta = alignment["correctionDeg"]
            if delta:
                angle = round(slot["rotationDeg"] + delta, 2)
                params["rotationDeg"] = angle if abs(angle) <= 360 else angle % 360
                if slot.get("boxKind") in ("darkbox_bright_membrane", "darkfield_glow"):
                    params.setdefault("padColor", "000000")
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
                      "baseline", "allowAutoCrop", "manualBounds", "keepEmptySegments", "boxKind", "quantMethod", "boxW", "boxH", "bgBandPx", "bgMethod", "rollingBallRadius", "firstLaneMarker"):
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
                # Preserve the actual detected size, even when the user never typed it.
                reloaded["boxW"] = slot["profile"]["boxW"]
                reloaded["boxH"] = slot["profile"]["boxH"]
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
        for k in ("cropRoi", "_autoCrop", "polarity", "axis", "smoothing", "sensitivity", "minProminence",
                  "minPeakDistance", "baseline", "boundaries", "equalSplitCount", "resetSplits", "autoSplits", "keepEmptySegments",
                  "targetCount", "trimEdgesPct", "quantMethod", "boxW", "boxH", "bgBandPx",
                  "bgMethod", "rollingBallRadius", "customBoxes", "resetBoxes", "autoDetectBoxes", "initialEmpty", "firstLaneMarker"):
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
        # Do not publish a tentative rotation when a fresh detection loses the
        # fitted row. Re-run on the original slot, retaining its preview/coordinates.
        if alignment and alignment["correctionDeg"] and opts.get("autoDetectBoxes"):
            verified = out["profile"].get("detection") or {}
            if (not verified.get("accepted") or verified["accepted"] != alignment["accepted"]
                    or abs(verified["tiltDeg"]) >= max(.3, abs(alignment["tiltDeg"]))):
                alignment = dict(alignment, attemptedDeg=alignment["correctionDeg"],
                                 correctionDeg=0., reason="inconsistent_redetection")
                slot = self.wb_slots[slot_id].copy()
                new_rot = slot["rotationDeg"]
                out = self._wb_slot_analyze(slot, opts, pixels_unchanged=matched)
        if alignment is not None:
            slot["alignment"] = auth.provenance(
                "scipy.ndimage.gaussian_filter/label/find_objects/center_of_mass/scipy.signal.peak_widths/"
                "scipy.stats.median_abs_deviation/theilslopes", imageJ=ij.call("version"),
                rotation="ImageProcessor.rotate" if alignment["correctionDeg"] or alignment.get("attemptedDeg") else None,
                angle=new_rot, roi=roi, polarity=slot["polarity"], **alignment)
        if slot.get("alignment"):
            out["profile"]["alignment"] = slot["alignment"]
            if out["profile"].get("engineProvenance"):
                out["profile"]["engineProvenance"]["parameters"]["alignment"] = slot["alignment"]
        self.wb_slots[slot_id] = slot
        return out

    def wb_slot_close(self, params=None):
        params = dict(params or {})
        closed = []
        if params.get("all"):
            closed = list(self.wb_slots.keys())
            self.wb_slots.clear()
        else:
            ids = []
            if params.get("slotId"):
                ids.append(str(params["slotId"]).strip())
            if isinstance(params.get("slotIds"), list):
                ids.extend(str(x).strip() for x in params["slotIds"] if str(x).strip())
            for sid in ids:
                if sid in self.wb_slots:
                    self.wb_slots.pop(sid, None)
                    closed.append(sid)
        return {"ok": True, "closed": closed, "remaining": len(self.wb_slots)}

    def wb_notebook_save(self, params=None):
        self._require_project()
        raw = params.get("wbNotebook") if isinstance(params, dict) and "wbNotebook" in params else params
        clean = _sanitize_wb_notebook(raw)
        if clean is None:
            raise RuntimeErrorResponse("validation_failed", "WB 实验记录本数据格式无效", "invalid_wb_notebook")
        self.wb_notebook_state = clean
        self._save_workspace_state()
        return {"ok": True, "blotCount": len(clean.get("blots") or [])}

    @staticmethod
    def _export_error(exc):
        reason = {
            errno.EACCES: "没有写入权限，请检查项目目录权限",
            errno.EPERM: "系统不允许写入，请检查项目目录权限",
            errno.ENOSPC: "磁盘空间不足，请清理空间后重试",
            errno.EROFS: "项目所在磁盘为只读，请移至可写位置",
            errno.ENAMETOOLONG: "文件名或路径过长，请缩短标题或项目路径",
            errno.ELOOP: "导出路径含符号链接，已拒绝写入",
            errno.ENOTDIR: "exports 已存在但不是目录，请移走同名文件后重试",
            errno.EEXIST: "同名导出文件过多，请修改标题后重试",
        }.get(exc.errno, "无法写入项目的 exports 目录，请检查磁盘和目录权限")
        code = errno.errorcode.get(exc.errno, "UNKNOWN")
        print("export_write_failed errno=" + code, file=sys.stderr)
        return RuntimeErrorResponse("internal_error", "写入导出文件失败：" + reason,
                                    "export_write_failed", {"detail": reason, "errno": code})

    def _exports_dir(self):
        directory = self._project_child("exports", allow_missing=True)
        if directory.exists() and not directory.is_dir():
            raise NotADirectoryError(errno.ENOTDIR, "exports")
        return directory

    def export_save_asset(self, params=None, *, rpc=False):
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
        legacy = False
        if fmt == "pdf":
            data_b64 = params.get("pdfBase64",params.get("dataBase64")) or ""
            # Legacy direct helper calls explicitly request the offline SVG renderer.
            legacy = not rpc and "pdfBase64" not in params and params.get("dataBase64") == ""
            if not legacy and (not isinstance(data_b64, str) or not data_b64.strip()):
                raise RuntimeErrorResponse("validation_failed", "PDF 导出失败，缺少有效的原生 PDF 数据", "pdf_export_failed")
        try:
            exports_dir = self._exports_dir()
            result = save_export_asset(exports_dir, fmt=fmt, name=name, dpi=dpi,
                                       width_mm=width_mm, svg_text=svg_text, data_base64=data_b64,
                                       allow_offline_pdf=legacy)
        except ValueError as exc:
            if fmt == "pdf":
                raise RuntimeErrorResponse("validation_failed", "PDF 导出失败，文件数据无效或不完整", "pdf_export_failed") from None
            raise RuntimeErrorResponse("validation_failed", "导出文件无效：%s" % str(exc), "export_failed")
        except OSError as exc:
            raise self._export_error(exc) from None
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
        prune_orphans = bool(params.get("pruneOrphans", True)) and len(strips) > 0
        active_proteins = set()
        for strip in strips:
            if not isinstance(strip, dict):
                raise RuntimeErrorResponse("validation_failed", "条带数据无效", "invalid_strip")
            sid_pre = str(strip.get("slotId") or "").strip()
            slot_pre = self.wb_slots.get(sid_pre)
            if not slot_pre or not slot_pre.get("profile"):
                raise RuntimeErrorResponse("validation_failed", "条带未就绪，请重新载入", "wb_slot_not_found")
            active_proteins.add(str(strip.get("proteinName") or "").strip() or slot_pre["imageFile"])
        orphan_ids = []
        if prune_orphans:
            for existing_row in self._measurement_rows():
                if (existing_row.get("mode") == "wb" and existing_row.get("blotId") == blot_id
                        and existing_row.get("proteinName") not in active_proteins and existing_row.get("rowId")):
                    orphan_ids.append(existing_row["rowId"])
        for strip_idx, strip in enumerate(strips):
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
            if orphan_ids and strip_idx == len(strips) - 1:
                replace = list(dict.fromkeys(replace + orphan_ids))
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
        save_as_new = bool(params.get("saveAsNew", False))
        targets = params.get("targets") or []
        # Only slots resolved by the current sync transaction can authorize a method change.
        slots = {}
        for blot in params.get("syncBlots") or []:
            for strip in blot.get("strips", []):
                key = (blot.get("blotId"), strip.get("proteinName"))
                slots.setdefault(key, []).append(strip.get("slotId"))
        created = []
        targets_map = {}
        reused_count = 0
        created_count = 0
        first_table = first_graph = first_analysis = None
        for t_spec in targets:
            if not isinstance(t_spec, dict):
                continue
            t_name = str(t_spec.get("targetProtein") or "").strip()
            i_name = str(t_spec.get("internalProtein") or "").strip()
            hint_table_id = str(t_spec.get("targetTableId") or "").strip() or None
            spec_blot_ids = [str(b).strip() for b in (t_spec.get("blotIds") or []) if str(b).strip()] or blot_ids
            spec_channel = str(t_spec.get("channel") or "").strip() or None
            spec_method = str(t_spec.get("quantMethod") or "").strip() or None
            if not t_name:
                continue
            if i_name:
                wb_pair_spec = {
                    "targetProtein": t_name, "internalProtein": i_name,
                    "blotIds": spec_blot_ids, "normalizationMode": norm_mode,
                    "controlGroup": control_group, "excludedPairKeys": excluded_keys,
                }
                if spec_channel:
                    wb_pair_spec["channel"] = spec_channel
                if spec_method:
                    wb_pair_spec["quantMethod"] = spec_method
                imp_params = {
                    "mode": "wb",
                    "replaceExisting": not save_as_new,
                    "wbPair": wb_pair_spec,
                }
                if not save_as_new and hint_table_id:
                    if any(v["tableId"] == hint_table_id for v in self.workbench.state["tables"]):
                        imp_params["targetTableId"] = hint_table_id
            else:
                from runtime.wb_pairing import row_quant_method
                all_rows = self._measurement_rows()
                sel_rows = [r for r in all_rows
                            if r.get("mode") == "wb" and r.get("proteinName") == t_name
                            and r.get("included") not in (False, 0, "false", "0", "否")
                            and f"{r.get('blotId')}::{r.get('laneIndex')}" not in excluded_keys
                            and (not spec_blot_ids or r.get("blotId") in spec_blot_ids)
                            and (not spec_channel or str(r.get("channel") or "") == spec_channel)
                            and (not spec_method or not row_quant_method(r) or row_quant_method(r) == spec_method)]
                rids = [r["rowId"] for r in sel_rows]
                if not rids:
                    continue
                sel_blots = sorted({str(r.get("blotId") or "").strip() for r in sel_rows if str(r.get("blotId") or "").strip()})
                sel_methods = sorted({row_quant_method(r) for r in sel_rows if row_quant_method(r)})
                imp_params = {
                    "mode": "wb", "metric": "peakAUC", "rowIds": rids, "tableKind": "column",
                    "replaceExisting": not save_as_new,
                    "targetProtein": t_name,
                    "blotIds": spec_blot_ids or sel_blots,
                    "quantMethod": spec_method or (sel_methods[0] if len(sel_methods) == 1 else (",".join(sel_methods) if sel_methods else None)),
                }
                if spec_channel:
                    imp_params["channel"] = spec_channel
                if not save_as_new and hint_table_id:
                    if any(v["tableId"] == hint_table_id for v in self.workbench.state["tables"]):
                        imp_params["targetTableId"] = hint_table_id
            members = [slots.get((bid, name), []) for bid in sorted(set(spec_blot_ids))
                       for name in (t_name, i_name) if name]
            if members and all(len(ids) == 1 and ids[0] for ids in members):
                imp_params["wbSlots"] = [ids[0] for ids in members]
            sync_res = self.prism_call("prism.table.import_image", imp_params)
            tbl = sync_res["table"]
            tid = tbl["tableId"]
            analysis_id = None
            reused_a = False
            group_counts = {}
            for cid, _cname, _gid, gname in tbl["columns"]:
                vals = [c for c in (tbl["layout"]["cells"].get(cid) or {}).values()
                        if not c.get("excluded") and isinstance(c.get("value"), (int, float))]
                if vals:
                    group_counts[gname] = len(vals)
            if len(group_counts) >= 2 and all(n >= 2 for n in group_counts.values()):
                test = "ttest_welch" if len(group_counts) == 2 else "one_way_anova"
                a_params = {"tableId": tid, "test": test, "autoManaged": True}
                if not save_as_new:
                    existing_analyses = [a for a in self.workbench.state["analyses"] if a.get("tableId") == tid]
                    # Protect ANY analysis whose autoManaged is NOT explicitly True (False OR legacy/missing None)!
                    custom_a = next((a for a in reversed(existing_analyses) if a.get("autoManaged") is not True), None)
                    auto_a = next((a for a in reversed(existing_analyses) if a.get("autoManaged") is True and a.get("test") == test), None)
                    if auto_a is None:
                        auto_a = next((a for a in reversed(existing_analyses) if a.get("autoManaged") is True), None)
                    match_a = custom_a or auto_a
                    if match_a is not None:
                        reused_a = True
                        if match_a.get("autoManaged") is not True:
                            a_params = {
                                "analysisId": match_a["analysisId"],
                                "tableId": tid,
                                "test": match_a["test"],
                                "name": match_a.get("name"),
                                "params": dict(match_a.get("params") or {}),
                                "preserveAutoManaged": True,
                            }
                        else:
                            a_params["analysisId"] = match_a["analysisId"]
                try:
                    a_res = self.prism_call("prism.analysis.run", a_params)
                    analysis_id = a_res["analysis"]["analysisId"]
                except Exception:
                    analysis_id = None
            t_source_key = f"wb:{t_name}::{i_name}"
            existing_g = None
            if not save_as_new:
                tbl_graphs = [g for g in self.workbench.state["graphs"] if g.get("tableId") == tid]
                existing_g = next(
                    (g for g in reversed(tbl_graphs) if g.get("autoManaged") is True and g.get("sourceKey") == t_source_key),
                    None,
                )
                if existing_g is None:
                    existing_g = next((g for g in reversed(tbl_graphs) if g.get("autoManaged") is True), None)
                if existing_g is None:
                    # Legacy graph without autoManaged: reuse ONLY if already bound to the same analysis (never hijack/rebind manual graphs!)
                    existing_g = next(
                        (g for g in reversed(tbl_graphs) if g.get("analysisId") == analysis_id),
                        None,
                    )
            if existing_g is not None:
                gid = existing_g["graphId"]
                if existing_g.get("autoManaged") is True and analysis_id is not None and existing_g.get("analysisId") != analysis_id:
                    self.prism_call("prism.graph.update_style", {"graphId": gid, "analysisId": analysis_id})
                reused_g = True
            else:
                g_res = self.prism_call("prism.graph.render", {
                    "tableId": tid, "analysisId": analysis_id,
                    "autoManaged": True, "sourceKey": t_source_key,
                    "style": {"yLabel": (tbl.get("source") or {}).get("unit") or "净灰度"},
                })
                gid = g_res["graph"]["graphId"]
                reused_g = False
            is_reused = bool(reused_g or (reused_a and existing_g is not None))
            if is_reused:
                reused_count += 1
            else:
                created_count += 1
            if first_table is None:
                first_table, first_graph, first_analysis = tid, gid, analysis_id
            t_src = tbl.get("source") or {}
            t_wp = t_src.get("wbPair") or {}
            eff_blots = sorted({str(b).strip() for b in (t_wp.get("blotIds") or t_src.get("blotIds") or spec_blot_ids or []) if str(b).strip()})
            eff_ch = str(t_wp.get("channel") or t_src.get("channel") or "").strip()
            eff_qm = str(t_wp.get("quantMethod") or t_src.get("quantMethod") or "").strip()
            t_key = f"{t_name}::{i_name}::{','.join(eff_blots)}::{eff_ch}::{eff_qm}"
            entry = {"tableId": tid, "tableName": tbl["name"], "analysisId": analysis_id,
                     "graphId": gid, "reused": is_reused}
            created.append(entry)
            targets_map[t_key] = {"tableId": tid, "analysisId": analysis_id, "graphId": gid}
        ws = self.prism_call("prism.workspace", {"activeGroup": "graph", "activeId": first_graph} if first_graph else {})
        return {"ok": bool(created), "created": created, "reusedCount": reused_count,
                "createdCount": created_count, "targetsMap": targets_map,
                "firstTableId": first_table, "firstGraphId": first_graph, "firstAnalysisId": first_analysis,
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

    def _physical_area_um2(self, area_px):
        if area_px is None or self.image is None:
            return None
        cal = dict(self.image.calibration or {})
        unit = str(cal.get("unit") or "").lower()
        pw = float(cal.get("pixelWidth") or 1.0)
        ph = float(cal.get("pixelHeight") or pw)
        if unit in ("um", "μm", "µm", "micron", "microns"):
            return float(area_px) * pw * ph
        if unit == "mm":
            return float(area_px) * pw * ph * 1e6
        return None

    def image_calibration(self, pixel_width, pixel_height=None, unit="um", clear=False):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        unit_str = str(unit or "um").strip()
        is_clear = bool(clear) or unit_str.lower() in ("pixel", "px", "pixels")
        if is_clear:
            result = self.image.set_calibration(1.0, 1.0, "pixel")
        else:
            if pixel_width is None:
                raise RuntimeErrorResponse("validation_failed", "缺少比例尺数值", "invalid_calibration")
            pw = float(pixel_width)
            ph = float(pixel_height if pixel_height is not None else pw)
            if unit_str.lower() == "mm":
                pw *= 1000.0
                ph *= 1000.0
                unit_str = "um"
            result = self.image.set_calibration(pw, ph, unit_str)
        if not result.get("ok"):
            err = result.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "validation_failed"),
                                       err.get("message", "比例尺标定失败"), err.get("reason"), err.get("details"))
        out = dict(result)
        out["calibrated"] = not is_clear
        if self.transwell_particles:
            deleted = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
            added = [p for p in self.transwell_manual if p.get("kind") == "manual-add"]
            net_count = max(0, len(self.transwell_particles) - len(deleted) + len(added))
            detected_area_px = float(auth.np.sum([p.get("Area") or 0.0 for i,p in enumerate(self.transwell_particles) if i not in deleted], dtype=float))
            roi_area_px = int((self.transwell_meta or {}).get("roiAreaPx") or (self.image.width * self.image.height))
            density_mm2, density_10k = self._transwell_density(net_count, roi_area_px)
            out.update({
                "densityPerMm2": density_mm2,
                "densityPer10kPx": density_10k,
                "detectedAreaUm2": self._physical_area_um2(detected_area_px),
                "roiAreaUm2": self._physical_area_um2(roi_area_px),
            })
        return out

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
            threshold = ij.file_call("limit",self.image_quant_path,roi=roi,low=low,high=high)
        except ValueError as exc:
            raise RuntimeErrorResponse("validation_failed","ImageJ1 ROI 阈值计算失败","invalid_threshold") from exc
        count = threshold["insideCount"]
        total = int(roi_area_px or 0)
        if count > total:
            raise RuntimeErrorResponse("validation_failed","阈值掩膜超出 ROI","roi_mask_out_of_bounds")
        threshold.update(totalPixels=total,outsideCount=total-count,insideFraction=count/total if total else 0,
                         thresholdDomain="selected-roi",roiKind=roi.get("kind"))
        return {"threshold":threshold}

    def _resolve_effective_roi(self, params=None):
        params = params if isinstance(params, dict) else {}
        if params.get("fullImage") is True:
            return None
        if isinstance(params.get("roi"), dict):
            return params["roi"]
        if params.get("points"):
            return {"kind": "polygon", "points": params["points"]}
        if all(params.get(k) is not None for k in ("x", "y", "width", "height")):
            return {"kind": params.get("kind", "rectangle"), "x": params["x"], "y": params["y"],
                    "width": params["width"], "height": params["height"]}
        if self.image is not None:
            active = self.image.get_roi()
            if active.get("ok") and isinstance(active.get("roi"), dict):
                return active["roi"]
        return None

    def _transwell_density(self, count, roi_area_px):
        roi_area_px = float(roi_area_px or 0)
        density_10k = (float(count) / (roi_area_px / 10000.0)) if roi_area_px > 0 else None
        density_mm2 = None
        cal = dict(self.image.calibration) if self.image is not None else {}
        pw = float(cal.get("pixelWidth") or 1.0)
        ph = float(cal.get("pixelHeight") or pw)
        unit = str(cal.get("unit") or "").lower()
        if roi_area_px > 0 and unit in ("um", "μm", "µm", "micron", "microns"):
            area_mm2 = (roi_area_px * pw * ph) / 1e6
            if area_mm2 > 0:
                density_mm2 = float(count) / area_mm2
        elif roi_area_px > 0 and unit == "mm":
            area_mm2 = roi_area_px * pw * ph
            if area_mm2 > 0:
                density_mm2 = float(count) / area_mm2
        return density_mm2, density_10k

    def _recompute_wound_healing_rates(self, allow_group_baseline_fallback=False, pending=None, batch=None):
        session = self.grid_sessions.get("wb")
        if not session:
            return 0
        rows = self._measurement_rows()
        if pending is not None:
            rows.append(pending)
        wound_rows = [r for r in rows if r.get("mode") == "wound"]
        if not wound_rows:
            return 0
        by_gs = {}
        by_g = {}
        for r in wound_rows:
            if str(r.get("included", "true")).strip().lower() in ("false", "0", "no", "否", "excluded"):
                continue
            if str(r.get("timepoint") or "").strip() != "0h":
                continue
            area = r.get("areaPx")
            if not isinstance(area, (int, float)) or isinstance(area, bool) or not math.isfinite(float(area)):
                continue
            grp = str(r.get("group") or "").strip()
            smp = str(r.get("sample") or "").strip()
            by_gs.setdefault((grp, smp), []).append(float(area))
            by_g.setdefault(grp, []).append(float(area))
        changes = []
        updated_rows = 0
        def _differs(old_v, new_v):
            if old_v is None and new_v is None:
                return False
            if (old_v is None) != (new_v is None):
                return True
            if isinstance(old_v, (int, float)) and isinstance(new_v, (int, float)) and not isinstance(old_v, bool):
                return abs(float(old_v) - float(new_v)) > 1e-9
            return old_v != new_v
        for r in wound_rows:
            rnum = int(r["row"])
            grp = str(r.get("group") or "").strip()
            smp = str(r.get("sample") or "").strip()
            tp = str(r.get("timepoint") or "").strip()
            area = r.get("areaPx")
            same_sample = by_gs.get((grp, smp)) or []
            if same_sample:
                chosen = same_sample
            elif allow_group_baseline_fallback:
                chosen = by_g.get(grp) or []
            else:
                chosen = []
            baseline = auth.summary(chosen)["mean"] if chosen else None
            healing = None
            if tp != "0h" and baseline is not None and baseline != 0 and isinstance(area, (int, float)) and not isinstance(area, bool):
                healing = (baseline - float(area)) / baseline * 100.0
            row_changed = False
            if r is pending:
                r.update(healingRatePct=healing, baselineAreaPx=baseline, primaryValue=healing)
                continue
            if _differs(r.get("healingRatePct"), healing):
                changes.append((f"Z{rnum}", healing, "number" if healing is not None else "null"))
                row_changed = True
            if _differs(r.get("baselineAreaPx"), baseline):
                changes.append((f"AA{rnum}", baseline, "number" if baseline is not None else "null"))
                row_changed = True
            if r.get("primaryMetric") == "healingRatePct" and _differs(r.get("primaryValue"), healing):
                changes.append((f"W{rnum}", healing, "number" if healing is not None else "null"))
                row_changed = True
            if row_changed:
                updated_rows += 1
        if batch is not None:
            batch.extend(changes)
        elif changes:
            res = session.set_cells_batch(changes, command_id="wound-recompute-" + secrets.token_hex(5))
            if not res.get("ok"):
                raise RuntimeErrorResponse("validation_failed", "划痕愈合率回算失败", "wound_recompute_failed", res.get("error"))
        return updated_rows

    def image_threshold_mask(self, params=None):
        if not self.image or not self.image_quant_path:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        params = dict(params or {})
        roi = self._resolve_effective_roi(params)
        auto_otsu = bool(params.get("autoOtsu", False))
        mode = str(params.get("mode") or "").strip().lower()
        default_color = "#10B981" if mode == "if_ihc" else ("#06B6D4" if mode == "transwell" else "#F59E0B")
        ij_params = {
            "autoOtsu": auto_otsu,
            "color": str(params.get("color") or default_color),
            "alpha": int(params.get("alpha", 112)),
            "maxWidth": int(params.get("maxWidth", 1200)),
        }
        if not auto_otsu:
            max_val = (1 << int(self.image.summary().get("bitDepth", 8))) - 1
            if params.get("low") is not None:
                ij_params["low"] = float(params["low"])
            if params.get("high") is not None:
                ij_params["high"] = float(params["high"])
            else:
                ij_params["high"] = float(max_val)
        if params.get("darkObjects") is not None:
            ij_params["darkObjects"] = params["darkObjects"]
        elif mode == "transwell":
            ij_params["darkObjects"] = True
        if roi is not None:
            ij_params["roi"] = roi
        try:
            res = ij.threshold_mask(self.image_quant_path, **ij_params)
        except (ValueError, RuntimeError) as exc:
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 阈值掩膜计算失败", "invalid_threshold",
                                       {"detail": str(exc)}) from exc
        if params.get("includeOriginalRgb") and self.image_rel:
            cache_key = (self.image_source_sha256, float(self.image_rotation_normalized_deg))
            rgb_url = self._rgb_preview_cache.get(cache_key)
            if not rgb_url:
                try:
                    pad_val = 0.0 if self.image_pad_color == "000000" else 255.0
                    rgb_url, _rw, _rh = ij.display_rgb(
                        self._project_child(self.image_rel),
                        angle=float(self.image_rotation_normalized_deg),
                        pad=pad_val,
                        max_width=1200,
                    )
                    self._rgb_preview_cache[cache_key] = rgb_url
                    while len(self._rgb_preview_cache) > 8:
                        self._rgb_preview_cache.popitem(last=False)
                except Exception:
                    rgb_url = None
            res["originalRgbDataURL"] = rgb_url
        return res

    def _transwell_params_signature(self, ij_params):
        sig_obj = {
            "sha": self.image_source_sha256,
            "channel": self.image_channel,
            "autoOtsu": bool(ij_params.get("autoOtsu", False)),
            "low": None if ij_params.get("autoOtsu") else (float(ij_params["low"]) if ij_params.get("low") is not None else None),
            "high": None if ij_params.get("autoOtsu") else (float(ij_params["high"]) if ij_params.get("high") is not None else None),
            "minArea": float(ij_params.get("minArea", 0.0) or 0.0),
            "maxArea": float(ij_params["maxArea"]) if ij_params.get("maxArea") not in (None, "") else None,
            "watershed": bool(ij_params.get("watershed", True)),
            "minCircularity": float(ij_params.get("minCircularity", 0.0) or 0.0),
            "maxCircularity": float(ij_params.get("maxCircularity", 1.0) if ij_params.get("maxCircularity") not in (None, "") else 1.0),
            "excludeEdges": bool(ij_params.get("excludeEdges", False)),
            "darkObjects": ij_params.get("darkObjects"),
            "roi": ij_params.get("roi"),
        }
        return json.dumps(sig_obj, sort_keys=True, separators=(",", ":"))

    def _next_transwell_point_id(self, prefix="manual"):
        max_existing = 0
        pat = re.compile(r"^" + re.escape(prefix) + r"-(\d+)$")
        for p in self.transwell_manual:
            m = pat.match(str(p.get("id") or ""))
            if m:
                max_existing = max(max_existing, int(m.group(1)))
        if prefix == "delete":
            self._transwell_delete_seq = max(self._transwell_delete_seq, max_existing) + 1
            return f"{prefix}-{self._transwell_delete_seq:04d}"
        self._transwell_manual_seq = max(self._transwell_manual_seq, max_existing) + 1
        return f"{prefix}-{self._transwell_manual_seq:04d}"

    def image_particle_analysis(self, low=None, high=None, min_size=0.0, max_size=None,
                                roi=None, watershed=True, min_circularity=0.0, max_circularity=1.0,
                                exclude_edges=False, auto_otsu=False, dark_objects=None,
                                include_mask=False, full_image=False, x=None, y=None,
                                width=None, height=None, kind=None, points=None):
        if not self.image or not self.image_quant_path:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        roi_spec = {"roi": roi, "fullImage": full_image, "x": x, "y": y,
                    "width": width, "height": height, "kind": kind, "points": points}
        effective_roi = self._resolve_effective_roi(roi_spec)
        max_val = (1 << int(self.image.summary().get("bitDepth", 8))) - 1
        ij_params = {
            "watershed": bool(watershed),
            "minArea": float(min_size or 0.0),
            "minCircularity": float(min_circularity or 0.0),
            "maxCircularity": float(1.0 if max_circularity in (None, "") else max_circularity),
            "excludeEdges": bool(exclude_edges),
            "autoOtsu": bool(auto_otsu) or (low in (None, "")),
            "includeMask": bool(include_mask),
        }
        if not ij_params["autoOtsu"]:
            ij_params["low"] = float(low)
            ij_params["high"] = float(max_val if high in (None, "") else high)
        elif dark_objects is not None:
            ij_params["darkObjects"] = dark_objects
        else:
            ij_params["darkObjects"] = True
        if max_size not in (None, ""):
            ij_params["maxArea"] = float(max_size)
        if effective_roi is not None:
            ij_params["roi"] = effective_roi
        try:
            particles = ij.particles_v2(self.image_quant_path, **ij_params)
        except (ValueError, RuntimeError) as exc:
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 颗粒分析失败", "invalid_particles",
                                       {"detail": str(exc)}) from exc
        if isinstance(particles, dict) and particles.get("ok") is False:
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 颗粒分析未成功完成（ok=false），已拒绝保存 0 计数",
                                       "particle_analysis_failed", {"imagejResult": particles})
        self.transwell_particles = list(particles.get("particles") or [])
        self.transwell_manual = []
        self._point_undo, self._point_redo = [], []
        self._transwell_last_params_sig = self._transwell_params_signature(ij_params)
        roi_area_px = int(particles.get("roiAreaPx") or (self.image.width * self.image.height))
        total_area_px = float(particles.get("totalAreaPx") or 0.0)
        density_mm2, density_10k = self._transwell_density(len(self.transwell_particles), roi_area_px)
        self.transwell_meta = {
            "totalAreaPx": total_area_px,
            "roiAreaPx": roi_area_px,
            "roiApplied": bool(particles.get("roiApplied")),
            "watershed": bool(particles.get("watershed", True)),
            "excludeEdges": bool(particles.get("excludeEdges", False)),
            "minCircularity": float(particles.get("minCircularity", 0.0)),
            "maxCircularity": float(particles.get("maxCircularity", 1.0)),
            "autoOtsu": bool(particles.get("autoOtsu", False)),
            "low": particles.get("low"),
            "high": particles.get("high"),
            "minArea": particles.get("minArea"),
            "maxArea": particles.get("maxArea"),
        }
        return {"particles": particles, "automaticCount": len(self.transwell_particles),
                "manual": [], "netCount": len(self.transwell_particles),
                "markers": self._transwell_markers(),
                "totalAreaPx": total_area_px, "detectedAreaPx": total_area_px,
                "detectedAreaUm2": self._physical_area_um2(total_area_px),
                "roiAreaPx": roi_area_px, "roiAreaUm2": self._physical_area_um2(roi_area_px),
                "roiApplied": bool(particles.get("roiApplied")),
                "watershed": bool(particles.get("watershed", True)),
                "excludeEdges": bool(particles.get("excludeEdges", False)),
                "minCircularity": float(particles.get("minCircularity", 0.0)),
                "maxCircularity": float(particles.get("maxCircularity", 1.0)),
                "autoOtsu": bool(particles.get("autoOtsu", False)),
                "low": particles.get("low"), "high": particles.get("high"),
                "densityPerMm2": density_mm2, "densityPer10kPx": density_10k,
                "calibration": dict(self.image.calibration or {}),
                "maskDataURL": particles.get("maskDataURL"),
                "rawPixelHash": self.image.raw_pixel_hash(),
                "imageVersion": particles.get("imagejVersion") or self.image.measurement_engine_info.get("imagejVersion")}

    def image_transwell_stain_area(self, params=None):
        """Authoritative NIH ImageJ1 1.54p RGB->HSB Color Threshold + RankFilters.MEDIAN + ParticleAnalyzer."""
        if not self.image or not self.image_rel:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        params = dict(params or {})
        roi = self._resolve_effective_roi(params)
        hue_min = int(params.get("hueMin", 170))
        hue_max = int(params.get("hueMax", 225))
        sat_min = int(params.get("satMin", 100))
        sat_max = int(params.get("satMax", 255))
        bri_min = int(params.get("briMin", 0))
        bri_max = int(params.get("briMax", 200))
        median_radius = float(params.get("medianRadius", 8.0))
        min_area = float(params.get("minArea", 1800.0))
        include_mask = bool(params.get("includeMask", True))
        pad_val = 0.0 if self.image_pad_color == "000000" else 255.0
        ij_params = {
            "angle": float(self.image_rotation_normalized_deg),
            "pad": pad_val,
            "hueMin": max(0, min(255, hue_min)),
            "hueMax": max(0, min(255, hue_max)),
            "satMin": max(0, min(255, sat_min)),
            "satMax": max(0, min(255, sat_max)),
            "briMin": max(0, min(255, bri_min)),
            "briMax": max(0, min(255, bri_max)),
            "medianRadius": max(0.0, median_radius),
            "minArea": max(0.0, min_area),
            "includeMask": include_mask,
            "color": str(params.get("color") or "#8B5CF6"),
            "alpha": int(params.get("alpha", 116)),
            "maxWidth": int(params.get("maxWidth", 1200)),
        }
        if roi is not None:
            ij_params["roi"] = roi
        src_path = self._project_child(self.image_rel)
        if self.image_source_sha256:
            disk_sha = _sha(src_path.read_bytes())
            if disk_sha != self.image_source_sha256:
                raise RuntimeErrorResponse(
                    "conflict",
                    "磁盘上的原图在打开后已被外部修改，已阻止 HSB 测量，请重新打开图像",
                    "source_changed",
                    {"expectedSha256": self.image_source_sha256, "actualSha256": disk_sha},
                    True,
                    ["reopen"],
                )
        try:
            res = ij.hsb_area(src_path, **ij_params)
        except (ValueError, RuntimeError) as exc:
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 结晶紫 HSB 面积计算失败", "invalid_hsb_area",
                                       {"detail": str(exc)}) from exc
        if isinstance(res, dict) and res.get("ok") is False:
            raise RuntimeErrorResponse("validation_failed", "ImageJ1 结晶紫 HSB 分析未成功完成（ok=false），已拒绝保存 0 面积",
                                       "hsb_analysis_failed", {"imagejResult": res})
        rgb_url = None
        if params.get("includeOriginalRgb", True):
            cache_key = (self.image_source_sha256, float(self.image_rotation_normalized_deg))
            rgb_url = self._rgb_preview_cache.get(cache_key)
            if not rgb_url:
                try:
                    rgb_url, _rw, _rh = ij.display_rgb(
                        src_path,
                        angle=float(self.image_rotation_normalized_deg),
                        pad=pad_val,
                        max_width=1200,
                    )
                    self._rgb_preview_cache[cache_key] = rgb_url
                    while len(self._rgb_preview_cache) > 8:
                        self._rgb_preview_cache.popitem(last=False)
                except Exception:
                    rgb_url = None
        stain_px = float(res.get("stainAreaPx") or 0.0)
        roi_px = int(res.get("roiAreaPx") or (self.image.width * self.image.height))
        out = dict(res)
        out.update({
            "stainAreaUm2": self._physical_area_um2(stain_px),
            "roiAreaUm2": self._physical_area_um2(roi_px),
            "originalRgbDataURL": rgb_url,
            "rawPixelHash": self.image.raw_pixel_hash(),
            "calibration": dict(self.image.calibration or {}),
        })
        self.transwell_stain_result = out
        return out

    def measurement_manual_point(self, action, x=None, y=None, radius=10, point_id=None, roi=None):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        prior = copy.deepcopy(self.transwell_manual)
        if action in ("undo", "redo"):
            src, dst = (self._point_undo, self._point_redo) if action=="undo" else (self._point_redo, self._point_undo)
            if not src:
                raise RuntimeErrorResponse("validation_failed", "当前图像没有可恢复的点位", "no_point_history")
            dst.append(prior)
            self.transwell_manual = src.pop()
        elif action in ("add", "delete", "move"):
            x, y = float(x), float(y)
            if not (0 <= x < self.image.width and 0 <= y < self.image.height):
                raise RuntimeErrorResponse("validation_failed", "点位超出图像", "point_out_of_bounds")
        elif action != "refresh":
            raise RuntimeErrorResponse("validation_failed", "未知点位操作", "invalid_point_action")
        if action == "move":
            point = next((m for m in self.transwell_manual if m["id"] == point_id and m["kind"] == "manual-add"), None)
            if not point:
                raise RuntimeErrorResponse("not_found", "手动点位已改变", "point_not_found")
            point.update(x=x, y=y)
        elif action == "add":
            point = {"id": self._next_transwell_point_id("manual"), "x": x, "y": y,
                     "kind": "manual-add", "excluded": False}
            self.transwell_manual.append(point)
        elif action == "delete":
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
                self.transwell_manual.append({"id": self._next_transwell_point_id("delete"),
                                              "particleIndex": nearest[2], "kind": "auto-delete",
                                              "x": x, "y": y})
        if action in ("move","add","delete") and prior != self.transwell_manual:
            self._point_undo = (self._point_undo + [prior])[-20:]
            self._point_redo = []
        if self._transwell_last_params_sig is None:
            area = int(roi["width"])*int(roi["height"]) if roi else self.image.width*self.image.height
            self.transwell_meta = dict(roiAreaPx=area, roiApplied=bool(roi))
        deleted_auto = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
        added = [p for p in self.transwell_manual if p.get("kind") == "manual-add"]
        net_count = max(0, len(self.transwell_particles) - len(deleted_auto) + len(added))
        detected_area = float(auth.np.sum([p.get("Area") or 0.0 for i,p in enumerate(self.transwell_particles) if i not in deleted_auto], dtype=float))
        roi_area = int((self.transwell_meta or {}).get("roiAreaPx") or (self.image.width * self.image.height if self.image else 0))
        density_mm2, density_10k = self._transwell_density(net_count, roi_area)
        return {"canUndo": bool(self._point_undo), "canRedo": bool(self._point_redo),
                "automaticCount": len(self.transwell_particles), "manualAddCount": len(added),
                "manualDeleteCount": len(deleted_auto),
                "netCount": net_count,
                "detectedAreaPx": detected_area,
                "detectedAreaUm2": self._physical_area_um2(detected_area),
                "roiAreaPx": roi_area,
                "roiAreaUm2": self._physical_area_um2(roi_area),
                "densityPerMm2": density_mm2, "densityPer10kPx": density_10k,
                "markers": self._transwell_markers()}

    def _transwell_markers(self):
        deleted = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
        markers = [{"id": "auto-%04d" % i, "x": float(p.get("X", 0)), "y": float(p.get("Y", 0)),
                    "kind": "auto", "excluded": i in deleted}
                   for i, p in enumerate(self.transwell_particles)]
        markers.extend(p for p in self.transwell_manual if p.get("kind") == "manual-add")
        return markers

    def _append_rows(self, rows, replace=(), *, wound_fallback=None):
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
            if wound_fallback is not None:
                data["row"] = row
                data["recomputed"] = self._recompute_wound_healing_rates(wound_fallback, data, changes)
            saved.append(self._collect_measurement(data, row, changes))
        result = grid.set_cells_batch(changes, remove_rows=removed, last_column="AV",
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

    def _append_measurement(self, data, **options):
        self._before_commit()
        saved = self._append_rows([data], **options)[0]
        self._mark_grid_draft("wb")
        return dict(saved, grid=self.grid_view("wb"))

    def _check_geometry(self, params):
        geometry = params.get("imageGeometry")
        if geometry is not None and geometry != dict(version=getattr(self,"image_version",None),
                sha=self.image_source_sha256, channel=self.image_channel, angle=self.image_rotation_deg):
            raise RuntimeErrorResponse("validation_failed", "图像或旋转版本已改变，请重新预览", "stale_geometry")

    def image_measure(self, params=None):
        if not self.image:
            raise RuntimeErrorResponse("not_found", "请先打开图像", "image_not_open")
        auto_select_image_source = isinstance(params, dict) and bool(params)
        params = params if isinstance(params, dict) else {}
        self._check_geometry(params)
        mode = params.get("mode", "wb")
        if mode in ("wound", "if_ihc", "transwell"):
            rect = ("x", "y", "width", "height")
            nested = params.get("roi")
            if nested is not None:
                if not isinstance(nested,dict) or any(k in params for k in (*rect,"points","kind","fullImage")):
                    raise RuntimeErrorResponse("validation_failed", "一次只能指定一个 ROI", "ambiguous_roi")
                params = dict(params, **{k:v for k,v in nested.items() if k in (*rect,"points","kind","polygonClosed")})
            has_rect = any(k in params for k in rect)
            polygon = "points" in params or params.get("kind")=="polygon" or params.get("woundMethod")=="polygon"
            if mode=="transwell" and not polygon and not has_rect and nested is None:
                params = dict(params, fullImage=True)
            if polygon:
                pts = params.get("points")
                if (params.get("kind","polygon")!="polygon" or has_rect or params.get("fullImage")
                    or params.get("polygonClosed") is not True or not isinstance(pts,list)
                    or any(not isinstance(pt,list) or len(pt)!=2 or not all(type(x) is int for x in pt) for pt in pts)
                    or len({tuple(pt) for pt in pts})<3):
                    raise RuntimeErrorResponse("validation_failed", "请仅提交一个已闭合的多边形 ROI", "invalid_polygon")
            elif has_rect:
                if (params.get("fullImage") or params.get("kind","rectangle") not in ("ellipse","oval","rectangle","rect")
                    or not all(type(params.get(k)) in (float,int) for k in rect)
                    or params["width"]<=0 or params["height"]<=0):
                    raise RuntimeErrorResponse("validation_failed", "矩形或椭圆 ROI 无效", "invalid_roi")
            elif (mode=="wound" and params.get("woundMethod")!="threshold") or nested is not None or "kind" in params:
                raise RuntimeErrorResponse("validation_failed", "请明确选择 ROI", "roi_required")
            elif mode=="if_ihc":
                params = dict(params, x=0, y=0, width=self.image.width, height=self.image.height,kind="rectangle")
        if mode == "transwell" and (params.get("transwellMethod") == "stain_area_pct" or params.get("metric") == "stain_area_pct"):
            hsb_res = self.image_transwell_stain_area(params)
            stain_pct = float(hsb_res.get("stainAreaPct") or 0.0)
            stain_px = float(hsb_res.get("stainAreaPx") or 0.0)
            roi_px = int(hsb_res.get("roiAreaPx") or (self.image.width * self.image.height))
            region_cnt = int(hsb_res.get("regionCount") or 0)
            stain_um2 = self._physical_area_um2(stain_px)
            roi_um2 = self._physical_area_um2(roi_px)
            hr = hsb_res.get("hueRange") or [170, 225]
            sr = hsb_res.get("satRange") or [100, 255]
            br = hsb_res.get("briRange") or [0, 200]
            thr_str = f"H={hr[0]}-{hr[1]};S={sr[0]}-{sr[1]};B={br[0]}-{br[1]};med={hsb_res.get('medianRadius')};minArea={hsb_res.get('minArea')}"
            roi_type = "hsb-roi" if hsb_res.get("roiApplied") else "hsb-full"
            data = {
                "mode": "transwell",
                "group": params.get("group", "实验组"),
                "sample": params.get("sample", "视野1"),
                "timepoint": params.get("timepoint", ""),
                "channel": "rgb-hsb",
                "roiType": roi_type,
                "areaPx": stain_px,
                "areaUm2": stain_um2,
                "positiveAreaPct": stain_pct,
                "cellCount": region_cnt,
                "unit": "%",
                "included": True,
                "primaryMetric": "stain_area_pct",
                "primaryValue": stain_pct,
                "originalSha256": self.image_source_sha256,
                "method": "ImageJ1 ColorProcessor.getHSBStack + RankFilters.MEDIAN + ParticleAnalyzer",
                "thresholdRange": thr_str,
                "imageFile": Path(self.image_rel).name,
                "roiId": roi_type,
            }
            saved = self._append_measurement(data)
            data["rowId"] = saved["rowId"]
            data.update({
                "stainAreaPct": stain_pct,
                "stainAreaPx": stain_px,
                "stainAreaUm2": stain_um2,
                "roiAreaPx": roi_px,
                "roiAreaUm2": roi_um2,
                "regionCount": region_cnt,
                "hueRange": hr, "satRange": sr, "briRange": br,
                "medianRadius": hsb_res.get("medianRadius"),
                "minArea": hsb_res.get("minArea"),
                "roiApplied": bool(hsb_res.get("roiApplied")),
                "rawPixelHash": hsb_res.get("rawPixelHash"),
            })
            if auto_select_image_source:
                self.stats_source, self.stats_mode, self.stats_metric, self.stats_timepoint = "image", "transwell", "stain_area_pct", None
            self._stats_sync(run=True); self._document_publish_current(); self._save_workspace_state()
            return {
                "measurement": data,
                "stainAreaPct": stain_pct,
                "stainAreaPx": stain_px,
                "stainAreaUm2": stain_um2,
                "roiAreaPx": roi_px,
                "roiAreaUm2": roi_um2,
                "regionCount": region_cnt,
                "maskDataURL": hsb_res.get("maskDataURL"),
                "originalRgbDataURL": hsb_res.get("originalRgbDataURL"),
                "grid": saved["grid"],
                "stats": self.stats_view(),
                "saveStage": self.save_stage,
            }
        if mode == "transwell":
            param_keys = ("low", "thresholdLow", "high", "thresholdHigh", "minSize", "maxSize",
                          "watershed", "minCircularity", "maxCircularity", "excludeEdges",
                          "autoOtsu", "darkObjects", "roi", "fullImage", "x", "y", "width", "height", "kind", "points")
            has_explicit_params = any(k in params for k in param_keys)
            stale_params = False
            if has_explicit_params and self._transwell_last_params_sig is not None:
                max_val = (1 << int(self.image.summary().get("bitDepth", 8))) - 1
                roi_spec = {"roi": params.get("roi"), "fullImage": bool(params.get("fullImage", False)),
                            "x": params.get("x"), "y": params.get("y"), "width": params.get("width"),
                            "height": params.get("height"), "kind": params.get("kind"), "points": params.get("points")}
                eff_roi = self._resolve_effective_roi(roi_spec)
                meta_cur = dict(self.transwell_meta or {})
                lo_val = params.get("low", params.get("thresholdLow", meta_cur.get("low", 100)))
                hi_val = params.get("high", params.get("thresholdHigh", meta_cur.get("high", max_val)))
                auto_o = bool(params.get("autoOtsu", meta_cur.get("autoOtsu", False))) or (lo_val in (None, ""))
                cand_ij = {
                    "watershed": bool(params.get("watershed", meta_cur.get("watershed", True))),
                    "minArea": float(params.get("minSize", meta_cur.get("minArea", 1)) or 0.0),
                    "minCircularity": float(params.get("minCircularity", meta_cur.get("minCircularity", 0.0)) or 0.0),
                    "maxCircularity": float(params.get("maxCircularity", meta_cur.get("maxCircularity", 1.0)) if params.get("maxCircularity", meta_cur.get("maxCircularity", 1.0)) not in (None, "") else 1.0),
                    "excludeEdges": bool(params.get("excludeEdges", meta_cur.get("excludeEdges", False))),
                    "autoOtsu": auto_o,
                }
                if not auto_o:
                    cand_ij["low"] = float(lo_val)
                    cand_ij["high"] = float(max_val if hi_val in (None, "") else hi_val)
                elif params.get("darkObjects") is not None:
                    cand_ij["darkObjects"] = params.get("darkObjects")
                else:
                    cand_ij["darkObjects"] = True
                ms = params.get("maxSize", meta_cur.get("maxArea"))
                if ms not in (None, ""):
                    cand_ij["maxArea"] = float(ms)
                if eff_roi is not None:
                    cand_ij["roi"] = eff_roi
                stale_params = self._transwell_params_signature(cand_ij) != self._transwell_last_params_sig
            never_counted = (self._transwell_last_params_sig is None and not self.transwell_particles and not self.transwell_manual)
            if never_counted or params.get("recount") or stale_params:
                self.image_particle_analysis(
                    low=params.get("low", params.get("thresholdLow", 100)),
                    high=params.get("high", params.get("thresholdHigh", 255)),
                    min_size=params.get("minSize", 1),
                    max_size=params.get("maxSize"),
                    roi=params.get("roi"),
                    watershed=params.get("watershed", True),
                    min_circularity=params.get("minCircularity", 0.0),
                    max_circularity=params.get("maxCircularity", 1.0),
                    exclude_edges=params.get("excludeEdges", False),
                    auto_otsu=params.get("autoOtsu", False),
                    dark_objects=params.get("darkObjects"),
                    full_image=bool(params.get("fullImage", False)),
                    x=params.get("x"), y=params.get("y"),
                    width=params.get("width"), height=params.get("height"),
                    kind=params.get("kind"), points=params.get("points"),
                )
            automatic = len(self.transwell_particles)
            deleted = {p.get("particleIndex") for p in self.transwell_manual if p.get("kind") == "auto-delete"}
            added = [p for p in self.transwell_manual if p.get("kind") == "manual-add"]
            count = max(0, automatic - len(deleted) + len(added))
            meta = dict(self.transwell_meta or {})
            detected_area_px = sum(float(p.get("Area") or 0.0) for i, p in enumerate(self.transwell_particles) if i not in deleted)
            roi_area_px = int(meta.get("roiAreaPx") or (self.image.width * self.image.height))
            area_um2 = self._physical_area_um2(detected_area_px)
            roi_area_um2 = self._physical_area_um2(roi_area_px)
            density_mm2, density_10k = self._transwell_density(count, roi_area_px)
            lo_used = meta.get("low", params.get("low", params.get("thresholdLow", 100)))
            hi_used = meta.get("high", params.get("high", params.get("thresholdHigh", 255)))
            threshold_range = "%s-%s;area=%s..%s" % (lo_used, hi_used,
                                                      params.get("minSize", 1), params.get("maxSize", "∞"))
            method_name = ("ImageJ1 ParticleAnalyzer (Watershed)"
                           if meta.get("watershed", True) else "ImageJ1 ParticleAnalyzer")
            roi_type = "particle-roi" if meta.get("roiApplied") else "particle-analysis"
            data = {"mode": mode, "group": params.get("group", "实验组"),
                    "sample": params.get("sample", "视野1"), "timepoint": params.get("timepoint", ""),
                    "channel": self.image_channel, "roiType": roi_type,
                    "areaPx": detected_area_px, "areaUm2": area_um2,
                    "cellCount": count, "unit": "cells/field", "included": True,
                    "primaryMetric": "cellCount", "primaryValue": count,
                    "originalSha256": self.image_source_sha256,
                    "method": method_name, "thresholdRange": threshold_range,
                    "imageFile": Path(self.image_rel).name, "roiId": roi_type}
            saved = self._append_measurement(data)
            data["rowId"] = saved["rowId"]
            data.update({"automaticCount": automatic, "manualAddCount": len(added),
                         "manualDeleteCount": len(deleted), "detectedAreaPx": detected_area_px,
                         "detectedAreaUm2": area_um2, "roiAreaPx": roi_area_px,
                         "roiAreaUm2": roi_area_um2, "densityPerMm2": density_mm2,
                         "densityPer10kPx": density_10k, "watershed": bool(meta.get("watershed", True)),
                         "excludeEdges": bool(meta.get("excludeEdges", False)),
                         "minCircularity": float(meta.get("minCircularity", 0.0)),
                         "roiApplied": bool(meta.get("roiApplied", False))})
            if auto_select_image_source:
                self.stats_source, self.stats_mode, self.stats_metric, self.stats_timepoint = "image", "transwell", "cellCount", None
            self._stats_sync(run=True); self._document_publish_current(); self._save_workspace_state()
            return {"measurement": data, "count": count, "automaticCount": automatic,
                    "hasCount": self._transwell_last_params_sig is not None,
                    "canUndo": bool(self._point_undo), "canRedo": bool(self._point_redo),
                    "manualAddCount": len(added), "manualDeleteCount": len(deleted),
                    "detectedAreaPx": detected_area_px, "detectedAreaUm2": area_um2,
                    "areaUm2": area_um2, "roiAreaPx": roi_area_px, "roiAreaUm2": roi_area_um2,
                    "densityPerMm2": density_mm2, "densityPer10kPx": density_10k,
                    "manual": self.transwell_manual, "markers": self._transwell_markers(),
                    "grid": saved["grid"], "stats": self.stats_view(),
                    "saveStage": self.save_stage}

        if params.get("points"):
            current_roi = self.image.get_roi().get("roi") or {}
            if (current_roi.get("kind")!="polygon" or current_roi.get("points")!=params["points"] or
                    current_roi.get("roiId")!=params.get("roiId")):
                self.image_roi(kind="polygon", points=params["points"])
        elif all(k in params for k in ("x", "y", "width", "height")):
            roi_kind = params.get("kind", "rectangle")
            if roi_kind in ("ellipse", "oval", "rectangle", "rect"):
                self.image_roi(params["x"], params["y"], params["width"], params["height"],
                               kind=roi_kind)
        threshold = None
        wound_threshold = mode == "wound" and params.get("woundMethod") == "threshold"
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
        area_um2 = self._physical_area_um2(area_px)
        int_den = values.get("intDen")
        if wound_threshold:
            threshold = self._threshold_roi(None if (params.get("autoThreshold") or params.get("autoOtsu")) else params.get("thresholdLow", 220), params.get("thresholdHigh", (1 << self.image.summary()["bitDepth"])-1), area_px)
            threshold_stats = threshold.get("threshold") or {}
            area_px = int(threshold_stats.get("insideCount", 0))
            area_um2 = self._physical_area_um2(area_px)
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
        if mode == "if_ihc" and (params.get("autoThreshold") or params.get("autoOtsu") or params.get("thresholdLow") is not None):
            threshold = self._threshold_roi(None if (params.get("autoThreshold") or params.get("autoOtsu")) else params["thresholdLow"], params.get("thresholdHigh", (1 << self.image.summary()["bitDepth"])-1), area_px)
        threshold_data = (threshold or {}).get("threshold") if threshold else None
        positive_pct = None
        positive_inside_mean = None
        positive_iod = None
        aod = None
        positive_count = None
        if threshold_data and threshold_data.get("totalPixels"):
            positive_count = int(threshold_data.get("insideCount", 0))
            total_px_val = float(threshold_data["totalPixels"])
            positive_pct = 100.0 * float(positive_count) / total_px_val
            raw_im = threshold_data.get("insideMean")
            positive_inside_mean = float(raw_im) if (positive_count > 0 and raw_im is not None) else 0.0
            positive_iod = positive_inside_mean * float(positive_count)
            aod = positive_iod / total_px_val if total_px_val > 0 else 0.0
        healing_rate = None
        baseline = None
        baseline_source = None
        baseline_rows = []
        allow_group_fallback = bool(params.get("allowGroupBaselineFallback", False))
        if mode == "wound":
            baseline_rows = [r for r in self._measurement_rows()
                             if r.get("mode") == "wound" and r.get("group") == group and r.get("timepoint") == "0h"
                             and str(r.get("included", "true")).strip().lower() not in ("false", "0", "no", "否", "excluded")
                             and isinstance(r.get("areaPx"), (int, float)) and not isinstance(r.get("areaPx"), bool)]
            sample_baselines = [r for r in baseline_rows if r.get("sample") == sample]
            if sample_baselines:
                chosen = sample_baselines
                baseline_source = "same_sample"
            elif allow_group_fallback and baseline_rows:
                chosen = baseline_rows
                baseline_source = "group_mean"
            else:
                chosen = []
                baseline_source = None
            if chosen:
                baseline = auth.summary([r["areaPx"] for r in chosen])["mean"]
                if baseline != 0 and timepoint != "0h":
                    healing_rate = (baseline - float(area_px or 0)) / baseline * 100.0
        if mode == "wound":
            primary_metric, primary_value, unit = "healingRatePct", healing_rate, "%"
        elif mode == "if_ihc":
            req_metric = str(params.get("primaryMetric") or "positiveAreaPct").strip()
            if req_metric == "positiveInsideMean":
                primary_metric, primary_value, unit = "positiveInsideMean", positive_inside_mean, "MFI"
            elif req_metric == "aod":
                primary_metric, primary_value, unit = "aod", aod, "AOD"
            else:
                primary_metric, primary_value, unit = "positiveAreaPct", positive_pct, "%"
        else:
            primary_metric, primary_value, unit = "netIntDen", net, "intensity·px²"
        roi = row.get("roi") or {}
        roi_type = "threshold" if wound_threshold else roi.get("kind", "rectangle")
        data = {"mode": mode, "group": group, "sample": sample, "timepoint": timepoint,
                "channel": self.image_channel, "roiType": roi_type,
                "areaPx": area_px, "areaUm2": area_um2, "backgroundMean": bg,
                "netIntDen": net, "referenceValue": reference, "ratio": ratio,
                "positiveAreaPct": positive_pct,
                "positiveInsideMean": positive_inside_mean,
                "positiveIod": positive_iod, "aod": aod,
                "included": True,
                "primaryMetric": primary_metric, "primaryValue": primary_value, "unit": unit,
                "originalSha256": self.image_source_sha256,
                "method": ("ImageJ1.threshold" if wound_threshold else row.get("method", "ImageJ1 measure_roi")),
                "healingRatePct": healing_rate, "baselineAreaPx": baseline,
                "thresholdRange": ("%s-%s" % (threshold_data["low"], threshold_data["high"])
                                   if threshold_data else ""),
                "imageFile": Path(self.image_rel).name, "roiId": row.get("roiId"),
                "mean": values.get("mean"), "intDen": int_den}
        data["rotationDeg"] = self.image_rotation_deg
        saved = self._append_measurement(data, wound_fallback=allow_group_fallback if mode=="wound" else None)
        recomputed_wound = data.get("recomputed", 0)
        if mode == "wound":
            if timepoint == "0h":
                baseline = float(area_px) if isinstance(area_px, (int, float)) else baseline
                baseline_source = "same_sample"
        row.update({"mode": mode, "group": group, "sample": sample, "timepoint": timepoint,
                    "channelName": self.image_channel, "originalSha256": self.image_source_sha256,
                    "method": data["method"], "roiType": roi_type,
                    "areaPx": area_px, "areaUm2": area_um2, "mean": values.get("mean"), "intDen": int_den,
                    "backgroundMean": bg, "netIntDen": net, "referenceValue": reference,
                    "ratio": ratio, "positiveAreaPct": positive_pct,
                    "positiveCount": positive_count, "positiveInsideMean": positive_inside_mean,
                    "positiveIod": positive_iod, "aod": aod,
                    "healingRatePct": healing_rate, "baselineAreaPx": baseline,
                    "baselineSource": baseline_source,
                    "baselineCount": len(baseline_rows), "recomputedWoundRows": recomputed_wound,
                    "notes": ("未找到同样本 0h 基准；愈合率留空（不跨样本借用基线）" if mode == "wound" and timepoint != "0h" and baseline is None else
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
                "precisionLimit": self.image_precision_limit,
                "recomputedWoundRows": recomputed_wound}

    def image_send_to_prism(self, params=None):
        self._require_project()
        params = dict(params or {})
        mode = str(params.get("mode") or "wound").strip().lower()
        if mode not in ("wound", "transwell", "if_ihc"):
            raise RuntimeErrorResponse("validation_failed", "仅支持划痕、Transwell 或 IF-IHC 一键送入 Prism", "invalid_quant_mode")
        if mode == "wound":
            if self._recompute_wound_healing_rates():
                self._mark_grid_draft("wb")
        default_metric = {"wound": "healingRatePct", "transwell": "cellCount", "if_ihc": "positiveAreaPct"}[mode]
        metric = str(params.get("metric") or default_metric).strip()
        save_as_new = bool(params.get("saveAsNew", False)) or params.get("replaceExisting") is False
        imp_params = {
            "mode": mode,
            "metric": metric,
            "replaceExisting": not save_as_new,
        }
        if params.get("timepoint"):
            imp_params["timepoint"] = str(params["timepoint"]).strip()
        if params.get("channel"):
            imp_params["channel"] = str(params["channel"]).strip()
        if params.get("tableKind"):
            imp_params["tableKind"] = str(params["tableKind"]).strip()
        for key in ("independentFields", "rowIds", "targetTableId", "parameters", "expectedWorkspaceVersion"):
            if key in params:
                imp_params[key] = params[key]
        sync_res = self.prism_call("prism.table.import_image", imp_params)
        tbl = sync_res["table"]
        tid = tbl["tableId"]
        analysis_id = None
        if tbl.get("kind") == "column":
            group_counts = {}
            for cid, _cname, _gid, gname in tbl["columns"]:
                vals = [c for c in (tbl["layout"]["cells"].get(cid) or {}).values()
                        if not c.get("excluded") and isinstance(c.get("value"), (int, float))]
                if vals:
                    group_counts[gname] = len(vals)
            if len(group_counts) >= 2 and all(n >= 2 for n in group_counts.values()):
                test = "ttest_welch" if len(group_counts) == 2 else "one_way_anova"
                a_params = {"tableId": tid, "test": test, "autoManaged": True}
                if not save_as_new:
                    existing_a = [a for a in self.workbench.state["analyses"] if a.get("tableId") == tid]
                    custom_a = next((a for a in reversed(existing_a) if a.get("autoManaged") is not True), None)
                    auto_a = next((a for a in reversed(existing_a) if a.get("autoManaged") is True and a.get("test") == test), None)
                    if auto_a is None:
                        auto_a = next((a for a in reversed(existing_a) if a.get("autoManaged") is True), None)
                    match_a = custom_a or auto_a
                    if match_a is not None:
                        if match_a.get("autoManaged") is not True:
                            a_params = {
                                "analysisId": match_a["analysisId"],
                                "tableId": tid,
                                "test": match_a["test"],
                                "name": match_a.get("name"),
                                "params": dict(match_a.get("params") or {}),
                                "preserveAutoManaged": True,
                            }
                        else:
                            a_params["analysisId"] = match_a["analysisId"]
                try:
                    a_res = self.prism_call("prism.analysis.run", a_params)
                    analysis_id = a_res["analysis"]["analysisId"]
                except Exception:
                    analysis_id = None
        img_source_key = f"image:{mode}:{metric}"
        existing_g = None
        if not save_as_new:
            tbl_graphs = [g for g in self.workbench.state["graphs"] if g.get("tableId") == tid]
            existing_g = next(
                (g for g in reversed(tbl_graphs) if g.get("autoManaged") is True and g.get("sourceKey") == img_source_key),
                None,
            )
            if existing_g is None:
                existing_g = next((g for g in reversed(tbl_graphs) if g.get("autoManaged") is True), None)
            if existing_g is None:
                existing_g = next((g for g in reversed(tbl_graphs) if g.get("analysisId") == analysis_id), None)
        if existing_g is not None:
            gid = existing_g["graphId"]
            if existing_g.get("autoManaged") is True and analysis_id is not None and existing_g.get("analysisId") != analysis_id:
                self.prism_call("prism.graph.update_style", {"graphId": gid, "analysisId": analysis_id})
            reused = True
        else:
            g_res = self.prism_call("prism.graph.render", {
                "tableId": tid, "analysisId": analysis_id,
                "autoManaged": True, "sourceKey": img_source_key,
            })
            gid = g_res["graph"]["graphId"]
            reused = False
        if tbl["kind"]=="grouped" and existing_g:
            analysis_id=existing_g.get("analysisId")
        ws = self.prism_call("prism.workspace", {"activeGroup": "graph", "activeId": gid})
        return {"ok": True, "migration":sync_res.get("migration"), "mode": mode, "metric": metric, "tableId": tid, "tableName": tbl["name"],
                "analysisId": analysis_id, "graphId": gid, "reused": reused,
                "syncedRowCount": sync_res.get("syncedRowCount", 0),
                "workspace": ws, "projectSaveStage": self.save_stage}

    def _check_project_id(self, params=None):
        if "projectSessionId" in (params or {}) and params["projectSessionId"] != self.project_session_id:
            raise RuntimeErrorResponse("validation_failed","请求来自旧会话，已拒绝写入","stale_project_session")
        req_pid = (params or {}).get("projectId")
        if req_pid is not None and str(req_pid).strip() != "" and str(req_pid).strip() != str(self.project_id or ""):
            raise RuntimeErrorResponse(
                "conflict",
                "请求所属项目与当前已打开项目不一致，已拒绝操作",
                "project_id_mismatch",
                {"expectedProjectId": self.project_id, "receivedProjectId": str(req_pid)},
            )

    def _cck8_session_path(self):
        self._require_project()
        return self._project_child(WORKSPACE_DIR + "/cck8_session.json", allow_missing=True)

    def _load_cck8_session(self, create_if_missing=True):
        from runtime.cck8_multisource import CCK8_SESSION_SCHEMA_VERSION, default_cck8_session
        self._cck8_session_corrupt = False
        self._cck8_corrupt_warning = None
        self._cck8_corrupt_backup = None
        self._cck8_corrupt_backup_failed = False
        if not self.project_root:
            return default_cck8_session() if create_if_missing else None
        p = self._cck8_session_path()
        if p.is_file():
            try:
                raw_text = p.read_text(encoding="utf-8")
                loaded = json.loads(raw_text)
                if not isinstance(loaded, dict):
                    raise ValueError("cck8_session root is not a JSON object")
                ver = loaded.get("version", 1)
                if isinstance(ver, bool) or not isinstance(ver, int) or ver < 1 or ver > CCK8_SESSION_SCHEMA_VERSION:
                    raise ValueError(f"unsupported_cck8_schema_version:{ver}")
                if "sources" in loaded and (not isinstance(loaded["sources"], list) or not all(isinstance(s, dict) for s in loaded["sources"])):
                    raise ValueError("invalid_cck8_sources_schema")
                if "groups" in loaded and not isinstance(loaded["groups"], list):
                    raise ValueError("invalid_cck8_groups_schema")
                if "sharedWells" in loaded and not isinstance(loaded["sharedWells"], dict):
                    raise ValueError("invalid_cck8_sharedWells_schema")
                if "perSourceWells" in loaded and not isinstance(loaded["perSourceWells"], dict):
                    raise ValueError("invalid_cck8_perSourceWells_schema")
                if not all(isinstance(g,dict) and g.get("id") and g.get("name") for g in loaded.get("groups",[])):
                    raise ValueError("invalid_cck8_group")
                if not all(isinstance(src.get("sheets"),list) and src.get("sourceId")
                           and all(isinstance(sh,dict) and sh.get("name") for sh in src["sheets"])
                           for src in loaded.get("sources",[])):
                    raise ValueError("invalid_cck8_source")
                for key in ("wellSamples","perSourceWells"):
                    if not isinstance(loaded.get(key,{}),dict) or not all(isinstance(m,dict) for m in loaded.get(key,{}).values()):
                        raise ValueError("invalid_cck8_mapping")
                base = default_cck8_session()
                base.update(loaded)
                if not base["groups"]:
                    base["groups"] = default_cck8_session()["groups"]
                return base
            except Exception as exc:
                # NEVER silently overwrite corrupted or schema-invalid cck8_session.json! Back it up immediately.
                self._cck8_session_corrupt = True
                ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
                backup = p.with_name(f"cck8_session.corrupt.{ts}-{secrets.token_hex(3)}.json")
                tmp_bak = None
                try:
                    raw_bytes = p.read_bytes()
                    fd, tmp_bak = tempfile.mkstemp(prefix=".cck8_corrupt.", suffix=".tmp", dir=str(p.parent))
                    try:
                        if os.write(fd, raw_bytes) != len(raw_bytes):
                            raise OSError("孔板备份未写完整")
                        os.fsync(fd)
                    finally:
                        os.close(fd)
                    os.chmod(tmp_bak, 0o600)
                    os.replace(tmp_bak, str(backup))
                    self._cck8_corrupt_backup = str(backup)
                    self._cck8_corrupt_backup_failed = False
                    self._cck8_corrupt_warning = (
                        f"cck8_session_corrupt · 检测到损坏或版本不兼容的 CCK-8 会话文件（{exc}），"
                        f"已备份至 {backup.name}，未静默覆盖原数据"
                    )
                except OSError as bak_exc:
                    if tmp_bak:
                        try:
                            Path(tmp_bak).unlink(missing_ok=True)
                        except OSError:
                            pass
                    self._cck8_corrupt_backup = None
                    self._cck8_corrupt_backup_failed = True
                    self._cck8_corrupt_warning = (
                        f"cck8_session_corrupt · 检测到损坏或版本不兼容的 CCK-8 会话文件（{exc}），"
                        f"备份创建失败（{bak_exc}），未静默覆盖原数据"
                    )
        return default_cck8_session() if create_if_missing else None

    def _save_cck8_session(self, session):
        self._require_project()
        if not isinstance(session, dict):
            raise RuntimeErrorResponse("validation_failed", "CCK-8 会话格式无效", "invalid_cck8_session")
        serialized = (json.dumps(session, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        p = self._cck8_session_path()
        p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".cck8_session.", suffix=".tmp", dir=str(p.parent))
        try:
            try:
                if os.write(fd, serialized) != len(serialized):
                    raise OSError("孔板会话未写完整")
                os.fsync(fd)
            finally:
                os.close(fd)
            try:
                os.chmod(tmp_name, 0o600)
            except OSError:
                pass
            os.replace(tmp_name, str(p))
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return session

    def _import_data_files_internal(self, paths=None, files=None, expand_sheets=True):
        """Keep candidate files private until all selected sheets have parsed."""
        if self._pending_commit:
            with tempfile.TemporaryDirectory(prefix="prism-stage-") as temp:
                return self._parse_imports(paths, files, expand_sheets, Path(temp))
        return self._parse_imports(paths, files, expand_sheets, None)

    def _parse_imports(self, paths, files, expand_sheets, staging):
        from runtime.cck8_multisource import (
            SUPPORTED_DATA_EXTS,
            expand_multisheet_sources,
            parse_spreadsheet_file,
        )
        self._require_project()
        raw_paths = list(paths or [])
        raw_files = list(files or [])
        if not raw_paths and not raw_files:
            raise RuntimeErrorResponse("run_cancelled", "未选择要导入的 Excel 或 CSV 文件", "user_cancelled",
                                       recoverable=True, actions=["retry"])
        if len(raw_paths) + len(raw_files) > 64:
            raise RuntimeErrorResponse("validation_failed", "一次最多导入 64 份表格文件", "too_many_data_files")

        imports_dir = self._project_child("data/imports", allow_missing=True)
        if imports_dir.exists() and not imports_dir.is_dir():
            raise RuntimeErrorResponse("permission_denied", "项目 data/imports 路径不是目录", "not_a_directory")
        staged = {}
        if staging is None:
            imports_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

        imported_meta = []
        per_file_results = []
        parsed_sources = []
        reserved = set()

        def _stage_bytes(orig_name, payload_bytes):
            safe_base = Path(str(orig_name or "data.xlsx")).name
            suffix = Path(safe_base).suffix.lower()
            if suffix not in SUPPORTED_DATA_EXTS:
                raise RuntimeErrorResponse("unsupported_capability",
                                           f"不支持的文件格式 {suffix}（请使用 .xlsx / .xlsm / .csv / .tsv）",
                                           "unsupported_data_format", {"extension": suffix})
            if len(payload_bytes) > 50 * 1024 * 1024:
                raise RuntimeErrorResponse("validation_failed", "单个表格文件超过 50 MB 上限", "file_too_large")
            stem = Path(safe_base).stem or "spreadsheet"
            stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", stem).strip("._-") or "spreadsheet"
            name = stem + suffix
            fingerprint = _sha(payload_bytes)
            identical = next((f for f in (imports_dir.iterdir() if imports_dir.exists() else []) if f.suffix.lower()==suffix
                              and not f.is_symlink() and f.is_file() and f.stat().st_size==len(payload_bytes)
                              and _sha(f.read_bytes())==fingerprint), None)
            key = (suffix, fingerprint)
            if key in staged:
                name = staged[key].name
            elif identical:
                name = identical.name
            else:
                ordinal = 2
                while name in reserved or (imports_dir / name).exists():
                    name = f"{stem}-{ordinal}{suffix}"
                    ordinal += 1
            reserved.add(name)
            rel = "data/imports/" + name
            if staging is not None and not identical:
                if key not in staged:
                    candidate = staging / name
                    candidate.write_bytes(payload_bytes)
                    staged[key] = candidate
                dest_path = staged[key]
            else:
                dest_path = self._project_child(rel) if identical else self._write_new(rel, payload_bytes)
            try:
                parsed = parse_spreadsheet_file(dest_path, rel_path=rel, filename=safe_base)
            except Exception as exc:
                if not identical and staging is None:
                    dest_path.unlink(missing_ok=True)
                per_file_results.append({
                    "filename": safe_base, "path": rel, "ok": False, "error": str(exc),
                })
                raise RuntimeErrorResponse("validation_failed", f"解析表格 {safe_base} 失败：{exc}",
                                           "spreadsheet_parse_failed", {"perFileResults": per_file_results})
            imported_meta.append({"path": rel, "filename": safe_base, "bytes": len(payload_bytes), "sha256": _sha(payload_bytes)})
            expanded = expand_multisheet_sources(parsed) if expand_sheets else [parsed]
            per_file_results.append({
                "filename": safe_base,
                "path": rel,
                "ok": True,
                "error": None,
                "sheetCount": len(parsed.get("sheets") or []),
                "expandedCount": len(expanded),
                "truncated": bool(parsed.get("truncated", False)),
                "warnings": list(parsed.get("warnings") or []),
            })
            parsed_sources.extend(expanded)

        for raw_path in raw_paths:
            if not isinstance(raw_path, str) or not raw_path:
                raise RuntimeErrorResponse("invalid_request", "表格文件路径为空", "invalid_data_path")
            src_path = Path(raw_path).expanduser()
            if not src_path.is_absolute() or src_path.is_symlink() or not src_path.is_file():
                raise RuntimeErrorResponse("permission_denied", "只接受本地普通表格文件", "invalid_selected_file")
            if src_path.stat().st_size > 50 * 1024 * 1024:
                raise RuntimeErrorResponse("validation_failed", "单个表格文件超过 50 MB 上限", "file_too_large")
            _stage_bytes(src_path.name, src_path.read_bytes())

        for item in raw_files:
            if not isinstance(item, dict):
                continue
            fname = str(item.get("name") or item.get("filename") or "table.csv")
            if item.get("contentBase64"):
                try:
                    raw_b = base64.b64decode(str(item["contentBase64"]), validate=False)
                except Exception as exc:
                    raise RuntimeErrorResponse("validation_failed", f"Base64 解码失败：{exc}", "invalid_base64")
            elif item.get("text") is not None:
                raw_b = str(item["text"]).encode("utf-8")
            else:
                raise RuntimeErrorResponse("invalid_request", f"缺少文件 {fname} 的内容", "missing_file_payload")
            _stage_bytes(fname, raw_b)

        if staging is not None:
            self._before_commit()
            for candidate in staged.values():
                self._write_new("data/imports/" + candidate.name, candidate.read_bytes())
        self._scan_files()
        for item in imported_meta:
            try:
                self._record_project_asset(item["path"], self._project_child(item["path"]).read_bytes())
            except Exception:
                pass
        return parsed_sources, imported_meta, per_file_results

    def data_import_files(self, params=None):
        from runtime.cck8_multisource import (
            _sheet_summary,
            compact_computed_for_ipc,
            compact_source_for_ipc,
            compute_cck8,
            timepoint_sort_key,
        )
        self._require_project()
        params = dict(params or {})
        self._check_project_id(params)
        expand = bool(params.get("expandSheets", True))
        preloaded_sources = [s for s in (params.get("sources") or []) if isinstance(s, dict)]
        has_raw = bool(params.get("paths") or params.get("files"))
        sources = list(preloaded_sources)
        imported_meta = [
            {
                "path": s.get("relPath") or s.get("filename") or "",
                "filename": s.get("filename") or "",
                "bytes": int(s.get("bytes") or 0),
                "sha256": s.get("sha256") or "",
            }
            for s in preloaded_sources
        ]
        per_file_results = [
            {"filename": s.get("filename") or "", "path": s.get("relPath") or "", "ok": True, "error": None,
             "truncated": bool(s.get("truncated", False)), "warnings": list(s.get("warnings") or [])}
            for s in preloaded_sources
        ]
        if not has_raw and not sources:
            raise RuntimeErrorResponse("invalid_request", "请先选择至少 1 个 Excel / CSV 文件", "no_data_files")
        add_to_cck8 = bool(params.get("addToCck8", False))
        sess = None
        if add_to_cck8:
            sess = self._load_cck8_session()
            if self._cck8_session_corrupt or self._cck8_corrupt_warning:
                raise RuntimeErrorResponse(
                    "conflict",
                    (self._cck8_corrupt_warning or "检测到损坏或版本不兼容的 CCK-8 会话文件")
                    + "；已阻止导入写入以免覆盖原会话文件，请先处理或显式重置 CCK-8 会话",
                    "cck8_session_corrupt",
                    {
                        "warningCode": "cck8_session_corrupt",
                        "warning": self._cck8_corrupt_warning,
                        "backupFailed": bool(self._cck8_corrupt_backup_failed),
                        "corruptBackupPath": self._cck8_corrupt_backup,
                    },
                )
        if has_raw:
            new_sources, new_meta, new_per_file = self._import_data_files_internal(
                paths=params.get("paths"), files=params.get("files"), expand_sheets=expand
            )
            sources.extend(new_sources)
            imported_meta.extend(new_meta)
            per_file_results.extend(new_per_file)
        if len(sources) > 1 and any(s.get("timepoint") for s in sources):
            sources = [s for _i, s in sorted(
                enumerate(sources),
                key=lambda pair: timepoint_sort_key(pair[1].get("timepoint") or "", pair[0]),
            )]
        from runtime.cck8_multisource import unique_sources
        sources, skipped = unique_sources(sources,params)
        cck8_payload = None
        if add_to_cck8:
            combined_full, repeated = unique_sources(sources,previous=sess.get("sources") or [])
            skipped += repeated
            sess["duplicatesSkipped"] = int(sess.get("duplicatesSkipped") or 0)+skipped
            if len(combined_full) > 1 and any(s.get("timepoint") for s in combined_full):
                combined_full = [s for _i, s in sorted(
                    enumerate(combined_full),
                    key=lambda pair: timepoint_sort_key(pair[1].get("timepoint") or "", pair[0]),
                )]
            sess["sources"] = [compact_source_for_ipc(s, preview_rows=40) for s in combined_full]
            if not sess.get("activeSourceId") and sess["sources"]:
                sess["activeSourceId"] = sess["sources"][0]["sourceId"]
            sess["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            try:
                computed = compute_cck8(dict(sess, sources=combined_full), project_root=self.project_root, fresh=new_sources if has_raw else ())
            except ValueError as exc:
                if str(exc).startswith("source_reload_failed"):
                    raise RuntimeErrorResponse("validation_failed", str(exc), "source_reload_failed")
                raise
            self._save_cck8_session(sess)
            cck8_payload = {"session": sess, "computed": compact_computed_for_ipc(computed)}
            # Avoid duplicating giant raw 2D tabular matrices across top-level `sources` AND `cck8.session.sources`
            # (keep tiny active-sheet plate96 wells <= 96 floats for callers inspecting `imp["sources"]`).
            top_sources = []
            for s in sources:
                act_name = s.get("activeSheet")
                lite_sheets = []
                for sh in (s.get("sheets") or []):
                    sm = _sheet_summary(sh)
                    if sh.get("name") == act_name and sh.get("plate96") is not None:
                        sm["plate96"] = sh["plate96"]
                    lite_sheets.append(sm)
                top_sources.append({
                    "sourceId": s.get("sourceId"), "batchId":s.get("batchId"),
                    "filename": s.get("filename"),
                    "relPath": s.get("relPath"),
                    "sha256": s.get("sha256"),
                    "bytes": s.get("bytes"),
                    "format": s.get("format"),
                    "parser": s.get("parser"),
                    "activeSheet": act_name,
                    "detectedKind": s.get("detectedKind"),
                    "timepoint": s.get("timepoint"),
                    "replicateLabel": s.get("replicateLabel"),
                    "truncated": bool(s.get("truncated", False)),
                    "warnings": list(s.get("warnings") or []),
                    "sheetCount": len(s.get("sheets") or []),
                    "sheets": lite_sheets,
                })
        else:
            top_sources = [compact_source_for_ipc(s, preview_rows=40) for s in sources]
        return {
            "ok": True,
            "sources": top_sources, "duplicatesSkipped":skipped,
            "importedFiles": imported_meta,
            "perFileResults": per_file_results,
            "cck8": cck8_payload,
            "project": self.project_summary(),
        }

    def cck8_state(self, params=None):
        from runtime.cck8_multisource import compact_computed_for_ipc, compact_source_for_ipc, compute_cck8
        self._require_project()
        params = dict(params or {})
        self._check_project_id(params)
        sess = self._load_cck8_session()
        try:
            computed = compute_cck8(sess, project_root=self.project_root)
        except ValueError as exc:
            if not str(exc).startswith("source_reload_failed"):
                raise
            # Keep the saved digest intact. An on-disk repair can then revalidate the source.
            computed = dict(ok=False,ready=False,groups=[],matrix={},stats=None,ic50Fit=None,
                            warnings=[str(exc)],blockingWarnings=[str(exc)],plateSummaries=[])
        ipc_sess = dict(sess, sources=[compact_source_for_ipc(s, preview_rows=40) for s in (sess.get("sources") or [])])
        out = {"ok": True, "session": ipc_sess, "computed": compact_computed_for_ipc(computed)}
        if self._cck8_corrupt_warning:
            out["warning"] = self._cck8_corrupt_warning
            out["warningCode"] = "cck8_session_corrupt"
            out["corruptBackupPath"] = self._cck8_corrupt_backup
            out["backupFailed"] = bool(self._cck8_corrupt_backup_failed)
        return out

    def cck8_update(self, params=None):
        from runtime.cck8_multisource import (
            compact_computed_for_ipc,
            compact_source_for_ipc,
            compute_cck8,
            default_cck8_session,
            hydrate_source_sheet,
            infer_timepoint,
        )
        self._require_project()
        params = dict(params or {})
        self._check_project_id(params)
        sess = self._load_cck8_session()
        corrupt_warn = self._cck8_corrupt_warning
        corrupt_bak = self._cck8_corrupt_backup
        corrupt_bak_failed = bool(self._cck8_corrupt_backup_failed)
        if corrupt_warn:
            if not params.get("resetAll") or corrupt_bak_failed or not corrupt_bak:
                return dict(ok=False, saved=False, warning=corrupt_warn, warningCode="cck8_session_corrupt",
                            session=sess, computed=compute_cck8(sess), corruptBackupPath=corrupt_bak,
                            backupFailed=corrupt_bak_failed)
            if Path(corrupt_bak).read_bytes() != self._cck8_session_path().read_bytes():
                raise RuntimeErrorResponse("validation_failed", "原文件已更改，请重新载入后重试")
            params = {"resetAll": True}
        if params.get("resetAll"):
            sess = default_cck8_session()
        if "independentWells" in params:
            sess["independentWells"] = params["independentWells"] is True
        if isinstance(params.get("wellSamples"), dict):
            sess["wellSamples"] = params["wellSamples"]
        if params.get("mode") in ("viability", "proliferation", "ic50"):
            sess["mode"] = params["mode"]
        if params.get("metric") in ("net_od", "viability_pct", "fold_0h"):
            sess["metric"] = params["metric"]
        if params.get("chartStyle") in ("line", "bar"):
            sess["chartStyle"] = params["chartStyle"]
        if "ic50Timepoint" in params:
            val_tp = params["ic50Timepoint"]
            sess["ic50Timepoint"] = str(val_tp).strip() if val_tp is not None and str(val_tp).strip() else None
        if "shareLayout" in params:
            sess["shareLayout"] = bool(params["shareLayout"])
        if "activeSourceId" in params:
            sess["activeSourceId"] = params["activeSourceId"]
        if isinstance(params.get("groups"), list) and params["groups"]:
            sess["groups"] = params["groups"]
        if isinstance(params.get("sharedWells"), dict):
            sess["sharedWells"] = {str(k): str(v) for k, v in params["sharedWells"].items() if v}
        if isinstance(params.get("perSourceWells"), dict):
            sess["perSourceWells"] = params["perSourceWells"]
        if isinstance(params.get("tableMapping"), dict):
            tm = dict(sess.get("tableMapping") or {})
            tm.update(params["tableMapping"])
            sess["tableMapping"] = tm
        if params.get("resetWells"):
            if sess.get("shareLayout", True):
                sess["sharedWells"] = {}
            elif sess.get("activeSourceId"):
                psw = dict(sess.get("perSourceWells") or {})
                psw[sess["activeSourceId"]] = {}
                sess["perSourceWells"] = psw
        if isinstance(params.get("addSources"), list) and params["addSources"]:
            added = [compact_source_for_ipc(s, preview_rows=40) for s in params["addSources"] if isinstance(s, dict)]
            from runtime.cck8_multisource import unique_sources
            sess["sources"], skipped = unique_sources(added,params,sess.get("sources") or [])
            sess["duplicatesSkipped"] = int(sess.get("duplicatesSkipped") or 0)+skipped
            if not sess.get("activeSourceId") and sess["sources"]:
                sess["activeSourceId"] = sess["sources"][0]["sourceId"]
        if params.get("removeSourceId"):
            rid = str(params["removeSourceId"])
            sess["sources"] = [s for s in (sess.get("sources") or []) if s.get("sourceId") != rid]
            if sess.get("activeSourceId") == rid:
                sess["activeSourceId"] = sess["sources"][0]["sourceId"] if sess["sources"] else None
        if isinstance(params.get("updateSource"), dict):
            upd = params["updateSource"]
            sid = str(upd.get("sourceId") or "")
            new_sources = []
            for s in sess.get("sources") or []:
                if s.get("sourceId") == sid:
                    s = dict(s)
                    if "timepoint" in upd:
                        s["timepoint"] = str(upd["timepoint"] or "").strip()
                        s["timepointLocked"] = bool(upd.get("timepointLocked", True))
                    elif "timepointLocked" in upd:
                        s["timepointLocked"] = bool(upd["timepointLocked"])
                    if "replicateLabel" in upd:
                        s["replicateLabel"] = str(upd["replicateLabel"] or "").strip()
                    if "activeSheet" in upd:
                        sh_name = str(upd["activeSheet"] or "")
                        match_sh = next((sh for sh in (s.get("sheets") or []) if sh.get("name") == sh_name), None)
                        if match_sh:
                            s["activeSheet"] = sh_name
                            try:
                                s = hydrate_source_sheet(s, self.project_root, sheet_name=sh_name)
                            except ValueError as exc:
                                if str(exc).startswith("source_reload_failed"):
                                    raise RuntimeErrorResponse("validation_failed", str(exc), "source_reload_failed")
                                raise
                            active_sh = next((sh for sh in (s.get("sheets") or []) if sh.get("name") == sh_name), match_sh)
                            s["detectedKind"] = active_sh.get("detectedKind", s.get("detectedKind"))
                            if not s.get("timepointLocked"):
                                refreshed_tp = active_sh.get("inferredTimepoint") or infer_timepoint(s.get("filename") or "", sh_name)
                                s["timepoint"] = refreshed_tp
                            s = compact_source_for_ipc(s, preview_rows=40)
                new_sources.append(s)
            from runtime.cck8_multisource import unique_sources
            if unique_sources(new_sources)[1]:
                raise RuntimeErrorResponse("validation_failed","同批次已有该工作表，请切换到已有来源","duplicate_sheet")
            sess["sources"] = new_sources
        if sess.get("sources") and not any(s.get("sourceId") == sess.get("activeSourceId") for s in sess["sources"]):
            sess["activeSourceId"] = sess["sources"][0]["sourceId"]
        sess["sources"] = [compact_source_for_ipc(s, preview_rows=40) for s in (sess.get("sources") or [])]
        sess["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        # Compute & validate BEFORE atomic save (P1-12)
        try:
            computed = compute_cck8(sess, project_root=self.project_root)
        except ValueError as exc:
            if str(exc).startswith("source_reload_failed"):
                raise RuntimeErrorResponse("validation_failed", str(exc), "source_reload_failed")
            raise
        self._save_cck8_session(sess)
        return dict(ok=True, saved=True, session=sess, computed=compact_computed_for_ipc(computed),
                    recovered=bool(corrupt_warn))

    def cck8_compute(self, params=None):
        from runtime.cck8_multisource import compute_cck8
        self._require_project()
        params = dict(params or {})
        self._check_project_id(params)
        sess = params.get("session") if isinstance(params.get("session"), dict) else self._load_cck8_session()
        try:
            return {"ok": True, "computed": compute_cck8(sess, project_root=self.project_root)}
        except ValueError as exc:
            if str(exc).startswith("source_reload_failed"):
                raise RuntimeErrorResponse("validation_failed", str(exc), "source_reload_failed")
            raise

    def _materialize_prism_payload(self, payload, options, auto_analyze=True, auto_graph=True):
        """Replace data in one staged workspace transaction, then create only missing dependents."""
        kind = payload["kind"]
        payload.update(saveAsNew=bool(options.get("saveAsNew") or options.get("replaceExisting") is False),
                       skipDuplicate=options.get("duplicatePolicy")=="skip",
                       explicitName=bool(options.get("tableName")))
        result = self.prism_call("prism.table.import_sheet",payload)
        table = result["table"]
        tid = table["tableId"]
        unique_tname = table["name"]
        ws = result["workspace"]
        graph = next((g for g in ws["graphs"] if g["tableId"]==tid),None)
        analysis_id = (graph or {}).get("analysisId") or next(
            (a["analysisId"] for a in ws["analyses"] if a["tableId"]==tid),None)
        analysis_ok = True
        analysis_error = None
        if analysis_id:
            linked = next(a for a in ws["analyses"] if a["analysisId"]==analysis_id)
            if linked.get("status") in ("error","stale"):
                analysis_ok = False
                analysis_error = " · ".join(linked.get("diagnostics") or ["需重算"])
        if auto_analyze and not analysis_id and not result.get("skipped") and payload.get("recommendedTest"):
            try:
                a_res = self.prism_call("prism.analysis.run", {
                    "tableId": tid,
                    "test": payload["recommendedTest"],
                    "params": payload.get("analysisParams") or {},
                    "autoManaged": True,
                })
                analysis_id = a_res["analysis"]["analysisId"]
            except Exception as exc:
                analysis_id = None
                analysis_ok = False
                analysis_error = str(exc)

        graph_id = (graph or {}).get("graphId")
        graph_svg = None
        graph_ok = True
        graph_error = None
        if auto_graph and not result.get("skipped"):
            try:
                if graph_id:
                    if options.get("chartStyle") and graph.get("autoManaged") and not graph.get("chartTypeCustomized"):
                        requested = payload["graphStyle"]["chartType"]
                        if graph["style"]["chartType"]!=requested:
                            self.prism_call("prism.graph.update_style",dict(graphId=graph_id,
                                style=dict(chartType=requested),sourceStyle=True))
                    if not graph.get("analysisId") and analysis_id and graph.get("autoManaged"):
                        self.prism_call("prism.graph.update_style",dict(graphId=graph_id,analysisId=analysis_id))
                    g_res = self.prism_call("prism.graph.render",dict(graphId=graph_id))
                else:
                    style = dict(payload.get("graphStyle") or {})
                    style.pop("title",None)
                    g_res = self.prism_call("prism.graph.render",dict(tableId=tid,analysisId=analysis_id,
                                                                     style=style,autoManaged=True))
                graph_id = g_res["graph"]["graphId"]
                graph_svg = g_res.get("svg")
            except Exception as exc:
                graph_id = None
                graph_ok = False
                graph_error = str(exc)

        return {
            "tableId": tid, "reused":result["reused"], "skipped":result.get("skipped",False),
            "tableName": unique_tname,
            "kind": kind,
            "analysisId": analysis_id,
            "graphId": graph_id,
            "svg": graph_svg,
            "tableOk": True,
            "analysisOk": analysis_ok,
            "analysisError": analysis_error,
            "graphOk": graph_ok,
            "graphError": graph_error,
            "partialFailure": (not analysis_ok) or (not graph_ok),
        }

    def cck8_send_to_prism(self, params=None):
        from runtime.cck8_multisource import build_cck8_prism_payload, compact_computed_for_ipc, compute_cck8
        self._require_project()
        params = dict(params or {})
        self._check_project_id(params)
        sess = self._load_cck8_session()
        try:
            computed = compute_cck8(sess, project_root=self.project_root)
            payload = build_cck8_prism_payload(
                sess, computed,
                table_name=params.get("tableName"),
                table_kind=str(params.get("tableKind") or "auto"),
                chart_style=params.get("chartStyle"),
            )
        except ValueError as exc:
            reason = "source_reload_failed" if str(exc).startswith("source_reload_failed") else "cck8_send_failed"
            raise RuntimeErrorResponse("validation_failed", str(exc), reason)
        from runtime.cck8_multisource import source_key, unique_sources
        sess["sources"], _ = unique_sources(sess["sources"])
        payload["sourceKind"] = "cck8"
        payload["duplicatesSkipped"] = sess.get("duplicatesSkipped",0)
        payload["mapping"] = {k:sess.get(k) for k in ("mode","metric","shareLayout","tableMapping","independentWells")}
        payload["mapping"]["groups"] = [{k:v for k,v in group.items() if k!="color"} for group in sess["groups"]]
        if computed["mode"]=="ic50":
            payload["mapping"]["ic50Timepoint"]=sess.get("ic50Timepoint")
        payload["mapping"]["sources"] = [
            [source_key(src),src.get("timepoint"),
             sess.get("sharedWells") if sess.get("shareLayout",True) else (sess.get("perSourceWells") or {}).get(src["sourceId"]),
             (sess.get("wellSamples") or {}).get(src["sourceId"]),
             src["sourceId"]==sess.get("activeSourceId") if computed["mode"]=="viability" else None]
            for src in sess["sources"]]
        payload["sourceMeta"] = [
            dict(sourceKey=list(source_key(src)), **{key: src.get(key) for key in ("sourceId","filename","sha256","activeSheet","timepoint","parser","batchId",
                                          "originalRows","originalCols","truncated","unavailable")})
            for src in sess["sources"]]
        payload["sampling"] = dict(unit=computed["samplingUnit"], observations=computed["sampleHierarchy"],
                                   groups=computed["groups"], control=computed["controlGroupId"],
                                   timepoints=computed["timepoints"], mode=computed["mode"])
        built = self._materialize_prism_payload(payload, params, auto_analyze=True, auto_graph=True)
        target_group = "graph" if built.get("graphId") else "table"
        target_id = built.get("graphId") or built["tableId"]
        ws = self.prism_call("prism.workspace", {"activeGroup": target_group, "activeId": target_id})
        self._save_workspace_state()
        partial_errors = [e for e in (built.get("analysisError"), built.get("graphError")) if e]
        return {
            "ok": True,
            "mode": computed["mode"],
            "metric": computed["metric"],
            "tableId": built["tableId"], "reused":built["reused"], "skipped":built["skipped"],
            "tableName": built["tableName"],
            "analysisId": built.get("analysisId"),
            "graphId": built.get("graphId"),
            "tableOk": built["tableOk"],
            "analysisOk": built["analysisOk"],
            "analysisError": built.get("analysisError"),
            "graphOk": built["graphOk"],
            "graphError": built.get("graphError"),
            "partialFailure": built["partialFailure"],
            "partialError": "；".join(partial_errors) if partial_errors else None,
            "svg": built.get("svg"),
            "computed": compact_computed_for_ipc(computed),
            "workspace": ws,
            "projectSaveStage": self.save_stage,
        }

    def table_import_spreadsheets(self, params=None):
        """Universal multi-file Excel/CSV/TSV importer directly into Prism Workbench."""
        from runtime.cck8_multisource import hydrate_source_sheet, merge_spreadsheets_for_prism
        self._require_project()
        params = dict(params or {})
        self._check_project_id(params)
        strategy = str(params.get("strategy") or "separate").strip()
        if strategy not in ("timepoint_merge", "row_append", "separate"):
            raise RuntimeErrorResponse("validation_failed", f"未知合并策略：{strategy}", "invalid_merge_strategy")
        expand = bool(params.get("expandSheets", True))
        try:
            preloaded_sources = [
                hydrate_source_sheet(s, self.project_root)
                for s in (params.get("sources") or []) if isinstance(s, dict)
            ]
        except ValueError as exc:
            reason = "source_reload_failed" if str(exc).startswith("source_reload_failed") else "spreadsheet_merge_failed"
            raise RuntimeErrorResponse("validation_failed", str(exc), reason)
        has_raw = bool(params.get("paths") or params.get("files"))
        sources = list(preloaded_sources)
        imported_meta = [
            {
                "path": s.get("relPath") or s.get("filename") or "",
                "filename": s.get("filename") or "",
                "bytes": int(s.get("bytes") or 0),
                "sha256": s.get("sha256") or "",
            }
            for s in preloaded_sources
        ]
        per_file_results = [
            {"filename": s.get("filename") or "", "path": s.get("relPath") or "", "ok": True, "error": None,
             "truncated": bool(s.get("truncated", False)), "warnings": list(s.get("warnings") or [])}
            for s in preloaded_sources
        ]
        if has_raw:
            new_sources, new_meta, new_per_file = self._import_data_files_internal(
                paths=params.get("paths"), files=params.get("files"), expand_sheets=expand
            )
            sources.extend(new_sources)
            imported_meta.extend(new_meta)
            per_file_results.extend(new_per_file)
        elif not sources:
            raise RuntimeErrorResponse("invalid_request", "请先选择至少 1 个 Excel / CSV 文件", "no_data_files")
        # Apply optional per-source timepoint overrides
        tp_overrides = params.get("timepoints") or {}
        if isinstance(tp_overrides, dict):
            for idx, src in enumerate(sources):
                key = str(src.get("filename") or idx)
                if key in tp_overrides or str(idx) in tp_overrides:
                    src["timepointLocked"]=True
                if key in tp_overrides:
                    src["timepoint"] = str(tp_overrides[key])
                elif str(idx) in tp_overrides:
                    src["timepoint"] = str(tp_overrides[str(idx)])
        from runtime.cck8_multisource import unique_sources
        sources, skipped = unique_sources(sources,params)
        try:
            payloads = merge_spreadsheets_for_prism(
                sources, strategy=strategy, base_name=params.get("tableName"), project_root=self.project_root
            )
        except ValueError as exc:
            reason = "source_reload_failed" if str(exc).startswith("source_reload_failed") else "spreadsheet_merge_failed"
            raise RuntimeErrorResponse("validation_failed", str(exc), reason)
        auto_analyze = bool(params.get("autoAnalyze", True))
        auto_graph = bool(params.get("autoGraph", True))
        for payload in payloads:
            payload["duplicatesSkipped"]=skipped
        self._before_commit()
        created = [self._materialize_prism_payload(p, params, auto_analyze=auto_analyze, auto_graph=auto_graph) for p in payloads]
        first = created[0]
        active_grp = "graph" if (params.get("openGraph") and first.get("graphId")) else "table"
        active_id = first["graphId"] if active_grp == "graph" else first["tableId"]
        ws = self.prism_call("prism.workspace", {"activeGroup": active_grp, "activeId": active_id})
        self._save_workspace_state()
        table_ok = all(c.get("tableOk") for c in created)
        analysis_ok = all(c.get("analysisOk") for c in created)
        graph_ok = all(c.get("graphOk") for c in created)
        partial_errors = [
            err for c in created for err in (c.get("analysisError"), c.get("graphError")) if err
        ]
        return {
            "ok": True,
            "strategy": strategy,
            "importedFiles": imported_meta,
            "perFileResults": per_file_results,
            "sourceCount": len(sources), "duplicatesSkipped":skipped,
            "tables": created,
            "tableIds": [c["tableId"] for c in created],
            "graphIds": [c["graphId"] for c in created if c.get("graphId")],
            "tableOk": table_ok,
            "analysisOk": analysis_ok,
            "graphOk": graph_ok,
            "partialFailure": (not analysis_ok) or (not graph_ok),
            "partialError": "；".join(partial_errors) if partial_errors else None,
            "workspace": ws,
            "project": self.project_summary(),
        }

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

    def project_import_docx(self, raw_path):
        self._require_project()
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise RuntimeErrorResponse("invalid_request", "所选论文路径为空", "invalid_docx_path")
        source = Path(raw_path).expanduser()
        if not source.is_absolute() or source.is_symlink() or not source.is_file():
            raise RuntimeErrorResponse("permission_denied", "只接受原生文件面板选中的普通 .docx 文件",
                                       "invalid_selected_file")
        if source.suffix.lower() != ".docx":
            raise RuntimeErrorResponse("unsupported_capability", "仅支持标准 Word .docx 文件（暂不支持旧版 .doc）",
                                       "unsupported_document_format", {"extension": source.suffix.lower()})
        data = source.read_bytes()
        read_docx(data, source.name)
        stem = source.stem or "manuscript"
        name = stem + ".docx"
        ordinal = 2
        while (self.project_root / name).exists():
            name = "%s-%d.docx" % (stem, ordinal)
            ordinal += 1
        self._write_new(name, data)
        self._scan_files()
        self._record_project_asset(name, data)
        doc = self.document_open(name)
        return {"imported": [{"path": name, "bytes": len(data), "sha256": _sha(data)}],
                "document": doc, "project": self.project_summary()}

    def document_create_blank(self, title=None):
        self._require_project()
        from editors.document import DocumentSession as _DocSess
        from adapters.doc_formats import serialize_snapshot as _ser_docx
        doc_title = str(title or "实验结果对照草稿").strip()[:80] or "实验结果对照草稿"
        doc = _DocSess("mac-doc-blank-" + self._session_nonce,
                       document_id="mac-doc-blank-" + self._session_nonce, title=doc_title)
        doc.insert_paragraph(doc_title, "Title", bookmark="title")
        doc.insert_paragraph("在此记录实验结果说明；右侧可实时对照并同步第 2 步统计 P 值。", "Normal", bookmark="results")
        res = _ser_docx(doc.export_snapshot(), "docx")
        if not res.get("ok"):
            raise RuntimeErrorResponse("internal_error", "创建空白 .docx 草稿失败", "docx_create_failed")
        name = "manuscript-draft.docx"
        ordinal = 2
        while (self.project_root / name).exists():
            name = "manuscript-draft-%d.docx" % ordinal
            ordinal += 1
        self._write_new(name, res["bytes"])
        self._scan_files()
        self._record_project_asset(name, res["bytes"])
        view = self.document_open(name)
        return {"path": name, "document": view, "project": self.project_summary()}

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
        self.confirm_intent_seq = int(getattr(self, "confirm_intent_seq", 0) or 0) + 1
        intent_id = f"{version}-{self.confirm_intent_seq}-{uuid.uuid4().hex[:12]}"
        self.confirm_intent_id = intent_id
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
        return {"stage": self.save_stage, "versionId": version, "confirmIntentId": intent_id, "files": out,
                "originalsUnchanged": True}

    def commit_originals(self):
        self._require_project()
        if self.save_stage != "confirmed":
            raise RuntimeErrorResponse("invalid_request", "请先保存草稿并确认项目版本", "confirmation_required")
        if not self.drafts:
            if self.references_dirty and self.reference_version_path:
                self.references_dirty = False
                self.confirm_intent_id = None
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
        intent_id = self.confirm_intent_id
        if not intent_id:
            self.confirm_intent_seq = int(getattr(self, "confirm_intent_seq", 0) or 0) + 1
            intent_id = f"intent-{self.confirm_intent_seq}-{uuid.uuid4().hex[:12]}"
            self.confirm_intent_id = intent_id
            self._save_workspace_state()
        payload_digest = _sha("".join(
            item["path"] + ":" + _sha(item["data"]) for item in items).encode("utf-8"))
        payload_key = "mac-batch-" + _sha(f"{intent_id}:{payload_digest}".encode("utf-8"))
        response = self.fileio.commit_batch(items, idempotency_key=payload_key)
        if not response.get("ok"):
            err = response.get("error") or {}
            raise RuntimeErrorResponse(err.get("code", "internal_error"),
                                       err.get("message", "原件事务提交失败"),
                                       err.get("reason"), err.get("details"),
                                       err.get("recoverable", False), err.get("actions", ["none"]))
        # Verify on-disk bytes/SHA-256 match committed payload BEFORE clearing drafts!
        for rel, data in sorted(self.drafts.items()):
            disk_path = self._project_child(rel)
            actual_bytes = disk_path.read_bytes() if disk_path.is_file() else None
            if actual_bytes is None or _sha(actual_bytes) != _sha(data):
                raise RuntimeErrorResponse(
                    "integrity_mismatch",
                    f"原件 {rel} 落盘校验与待提交内容不一致，已保留草稿未清空",
                    "disk_verification_failed",
                    {
                        "path": rel,
                        "expectedSha256": _sha(data),
                        "actualSha256": _sha(actual_bytes) if actual_bytes is not None else None,
                    },
                    True,
                    ["compare", "saveAs"],
                )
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
        self.confirm_intent_id = None
        self.references_dirty = False
        self.save_stage = "clean"
        self._scan_files()
        self._save_workspace_state()
        return {"stage": self.save_stage, "committed": results, "backupCreated": True,
                "confirmIntentId": intent_id, "idempotencyKey": payload_key,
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
            load_presets, save_presets, upsert_wb_group, delete_wb_group, rename_wb_group,
            save_custom_palette, delete_custom_palette, set_wb_auto_crop,
            save_graph_template, delete_graph_template,
        )
        params = dict(params or {})
        try:
            if kind == "get":
                return load_presets()
            if kind == "save":
                state = load_presets()
                if "wbAutoCrop" in params:
                    state["wbAutoCrop"] = bool(params["wbAutoCrop"])
                if isinstance(params.get("graphTemplates"), list):
                    state["graphTemplates"] = params["graphTemplates"]
                if isinstance(params.get("customPalettes"), list):
                    state["customPalettes"] = params["customPalettes"]
                if isinstance(params.get("wbGroups"), list):
                    state["wbGroups"] = params["wbGroups"]
                return save_presets(state)
            if kind == "templates_save":
                saved, tid = save_graph_template(params.get("name"), params.get("style"), params.get("id"))
                return {"presets": saved, "templateId": tid, "graphTemplates": saved["graphTemplates"]}
            if kind == "templates_delete":
                saved = delete_graph_template(params.get("id"))
                return {"presets": saved, "graphTemplates": saved["graphTemplates"]}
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

    def reports_methods_text(self, params=None):
        self._require_project()
        from runtime.prism_methods import format_methods_and_legend
        params = dict(params or {})
        state = self.workbench.state
        graph = None
        if params.get("graphId"):
            graph = next((g for g in state.get("graphs", []) if g.get("graphId") == params["graphId"]), None)
        if params.get("graphId") and (not graph or params.get("analysisId") not in (None, graph.get("analysisId"))):
            raise RuntimeErrorResponse("validation_failed", "图与分析不匹配，请重新选择")
        aid = params.get("analysisId") or (graph.get("analysisId") if graph else None)
        analysis = next((a for a in state.get("analyses", []) if a.get("analysisId") == aid), None)
        if not analysis:
            raise RuntimeErrorResponse("not_found", "未找到对应的统计分析结果，请先运行分析", "analysis_not_found", recoverable=True)
        table = next((t for t in state.get("tables", []) if t.get("tableId") == analysis.get("tableId")), None)
        if graph is None:
            linked = [g for g in state.get("graphs",[]) if g.get("analysisId")==aid]
            if len(linked)==1:
                graph=linked[0]
            elif len(linked)>1:
                raise RuntimeErrorResponse("validation_failed","此分析对应多张图，请从目标图中打开论文描述","ambiguous_graph")
        try:
            return format_methods_and_legend(analysis, table=table, graph=graph)
        except ValueError as exc:
            raise RuntimeErrorResponse("validation_failed", str(exc), "invalid_analysis_state", recoverable=True) from None

    def _before_commit(self):
        if self._pending_commit:
            self._pending_commit.checkpoint()

    def _prepare_commit(self, method, invoke):
        gate = self._pending_commit = _PendingCommit()
        def compute():
            # Only the suspended thread may access mutable project state.
            prior = {k:v for k,v in vars(self).items() if k.startswith(("transwell_", "_transwell_", "_point_"))}
            # ImageSession keeps an in-memory list of ROIs and measurements.
            # Keep provisional entries private until the user accepts publication.
            image = self.image
            try:
                if method == "image.measure" and image:
                    candidate = copy.copy(image)
                    for key in ("rois","roi_order","results","history"):
                        setattr(candidate,key,copy.copy(getattr(image,key)))
                    self.image = candidate
                gate.value = invoke()
            except Exception as exc:
                if not gate.commit and method == "image.measure":
                    self.image = image
                    vars(self).update(prior)
                gate.error = exc
            finally:
                gate.ready.set()

        gate.thread = threading.Thread(target=compute, name="workstation-compute", daemon=True)
        gate.thread.start()
        gate.ready.wait()
        if not gate.reached:
            return self._finish_commit({"ticket":gate.ticket, "commit":True})
        return {"pendingTicket":gate.ticket}

    def _finish_commit(self, params):
        gate = self._pending_commit
        if not gate or gate.ticket != params.get("ticket"):
            raise RuntimeErrorResponse("conflict", "任务已结束或失效", "stale_operation")
        gate.commit = params.get("commit") is True
        gate.decision.set()
        gate.thread.join()
        self._pending_commit = None
        if not gate.commit:
            return {"cancelled":True}
        if gate.error:
            raise gate.error
        return gate.value

    def close(self):
        if self._pending_commit:
            self._finish_commit(dict(ticket=self._pending_commit.ticket, commit=False))
        self._close_sessions()
        return {"closed": True}

    def prism_call(self, method, params):
        self._require_project()
        self._check_project_id(params)
        if method.startswith("prism.cleanup."):
            if params.get("projectId") != self.project_id or params.get("projectSessionId") != self.project_session_id:
                raise RuntimeErrorResponse("conflict", "请重新确认当前项目", "stale_project_session")
            params = dict(params, _sent=(self.wb_notebook_state or {}).get("sentState") or {})
        writing = method in ("prism.figure.export_svg", "prism.graph.export_svg") and params.get("writeToProject", True)
        try:
            if writing:
                self._exports_dir()
            result = self.workbench.call(method, params, self._measurement_rows(), before_commit=self._before_commit)
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError, OSError) as exc:
            if writing and isinstance(exc, OSError):
                raise self._export_error(exc) from None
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
            result = self.workbench.paper()
            if result:
                result["engineProvenance"] = next((a.get("engineProvenance") for a in self.workbench.state["analyses"]
                    if a["analysisId"] == result["analysisId"]), None)
            return result
        return self.analysis_result

    def cloud_call(self, method, params):
        from runtime import cloud_sync
        try:
            return cloud_sync.dispatch(self.project_root, method, params)
        except Exception as exc:
            message = str(exc) if isinstance(exc, cloud_sync.CloudError) else "云同步失败，请检查权限、服务器与项目状态"
            raise RuntimeErrorResponse("cloud_error", message, recoverable=True) from None

    def project_flush(self):
        self._require_project()
        if self.workbench:
            self.workbench.flush_disk()
        saved = self.save_draft() if self.drafts or self.references_dirty else {"files":[]}
        return dict(saved, ok=True, projectSaveStage=self.save_stage)

    def dispatch(self, method, params):
        params = params if isinstance(params, dict) else {}
        # The packaged host requires a lease; legacy direct library clients have no Web callbacks.
        scoped = method not in ("ping","project.open","project.create_demo","project.summary","cloud.detect",
                                "cloud.status") and not method.startswith(("updater.","presets.","user_presets."))
        if self.project_id and scoped and ("projectSessionId" in params or os.environ.get("LABARCHIVE_SESSION_REQUIRED")=="1"):
            if params.get("projectId") != self.project_id or params.get("projectSessionId") != self.project_session_id:
                raise RuntimeErrorResponse("validation_failed", "请求来自旧项目会话，已拒绝写入", "stale_project_session")
        if method=="operation.finish" and (not self.project_session_id or params.get("projectSessionId")!=self.project_session_id):
            raise RuntimeErrorResponse("conflict", "请求来自旧项目会话", "stale_project_session")
        if self._pending_commit and method not in ("operation.finish","runtime.close"):
            if self._pending_commit.thread.is_alive():
                raise RuntimeErrorResponse("conflict", "请等待当前任务完成", "operation_pending")
            self._pending_commit = None
        if method in ("image.threshold_mask","image.transwell_stain_area","image.particles","image.set_display",
                      "image.roi","measurement.point"):
            self._check_geometry(params)
        if method in {"updater.status", "updater.prefs", "updater.check",
                      "updater.verify_and_stage", "updater.apply"}:
            from runtime import app_updater
            try:
                if not hasattr(self, "_updater"):
                    self._updater = app_updater.Updater()
                return self._updater.dispatch(method, params)
            except app_updater.UpdateError as exc:
                raise RuntimeErrorResponse(exc.code, str(exc), details=exc.details, recoverable=True) from None
        routes = {
            "cloud.detect": lambda: self.cloud_call(method, params),
            "cloud.status": lambda: self.cloud_call(method, params),
            "cloud.hydrate": lambda: self.cloud_call(method, params),
            "cloud.migrate": lambda: self.cloud_call(method, params),
            "cloud.webdav.test": lambda: self.cloud_call(method, params),
            "cloud.webdav.configure": lambda: self.cloud_call(method, params),
            "cloud.webdav.preview": lambda: self.cloud_call(method, params),
            "cloud.webdav.sync": lambda: self.cloud_call(method, params),
            "ping": lambda: {"ready": True, "pid": os.getpid(), "projectPath": self.project_path},
            "project.open": lambda: self.project_open(params.get("path")),
            "project.reload_current": self.project_reload_current,
            "project.flush": self.project_flush,
            "project.create_demo": lambda: self.project_create_demo(params.get("parent")),
            "project.import_images": lambda: self.project_import_images(params.get("paths")),
            "project.import_image_bytes": lambda: self.project_import_image_bytes(
                params.get("dataBase64", params.get("data")), params.get("filenameHint")),
            "project.summary": self.project_summary,
            "project.files": self.project_files,
            "grid.open": lambda: self.grid_open(params.get("role", "experiment"), params.get("path")),
            "grid.view": lambda: self.grid_view(params.get("role")),
            "grid.edit": lambda: self.grid_edit(params.get("role", "experiment"), params.get("cell"),
                                                   params.get("value", ""), params.get("valueType")),
            "prism.selection_stats": lambda: auth.selection_stats(params.get("values", [])),
            "wb.notebook.compute": lambda: auth.notebook(params.get("rows", []), params.get("controlGroup", ""), params.get("useFold", False)),
            "operation.finish": lambda: self._finish_commit(params),
            "prism.cleanup.preview": lambda: self.prism_call(method, params),
            "prism.cleanup.apply": lambda: self.prism_call(method, params),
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
            "presets.save": lambda: self._presets_call("save", params),
            "presets.templates.save": lambda: self._presets_call("templates_save", params),
            "presets.templates.delete": lambda: self._presets_call("templates_delete", params),
            "presets.wb_group": lambda: self._presets_call("wb_group", params),
            "presets.palette": lambda: self._presets_call("palette", params),
            "presets.settings": lambda: self._presets_call("settings", params),
            "reports.methods_text": lambda: self.reports_methods_text(params),
            "image.open": lambda: self.image_open(params.get("path"), params.get("channel", "gray"),
                                                    params.get("profile"), params.get("rotationDeg"),
                                                    params.get("padColor")),
            "image.set_display": lambda: self.image_set_display(params),
            "image.profile": lambda: self.image_profile_compute(params),
            "image.profile_recompute": lambda: self.image_profile_recompute(params),
            "image.thumbnail": lambda: self.image_thumbnail(params),
            "image.measure_batch": lambda: self.image_measure_batch(params),
            "image.measure_batch_undo": self.image_measure_batch_undo,
            "image.wb_pair_preview": lambda: self.image_wb_pair_preview(params),
            "wb_slot.open": lambda: self.wb_slot_open(params),
            "wb_slot.update": lambda: self.wb_slot_update(params),
            "wb_slot.close": lambda: self.wb_slot_close(params),
            "wb_slot.sync_blot": lambda: self.wb_slot_sync_blot(params),
            "wb_slot.send_to_prism": lambda: self.wb_slot_send_to_prism(params),
            "wb_notebook.save": lambda: self.wb_notebook_save(params),
            "export.save_asset": lambda: self.export_save_asset(params, rpc=True),
            "image.roi": lambda: self.image_roi(params.get("x"), params.get("y"),
                                                params.get("width"), params.get("height"),
                                                params.get("kind", "rectangle"), params.get("points")),
            "image.measure": lambda: self.image_measure(params),
            "image.send_to_prism": lambda: self.image_send_to_prism(params),
            "data.import_files": lambda: self.data_import_files(params),
            "cck8.state": lambda: self.cck8_state(params),
            "cck8.update": lambda: self.cck8_update(params),
            "cck8.compute": lambda: self.cck8_compute(params),
            "cck8.send_to_prism": lambda: self.cck8_send_to_prism(params),
            "table.import_spreadsheets": lambda: self.table_import_spreadsheets(params),
            "image.threshold": lambda: self.image_threshold(params.get("low"), params.get("high")),
            "image.threshold_mask": lambda: self.image_threshold_mask(params),
            "image.transwell_stain_area": lambda: self.image_transwell_stain_area(params),
            "image.particles": lambda: self.image_particle_analysis(
                params.get("low"), params.get("high"),
                params.get("minSize", params.get("minArea", 0)),
                params.get("maxSize", params.get("maxArea")),
                roi=params.get("roi"),
                watershed=params.get("watershed", True),
                min_circularity=params.get("minCircularity", 0.0),
                max_circularity=params.get("maxCircularity", 1.0),
                exclude_edges=params.get("excludeEdges", False),
                auto_otsu=params.get("autoOtsu", False),
                dark_objects=params.get("darkObjects"),
                include_mask=params.get("includeMask", False),
                full_image=bool(params.get("fullImage", False)),
                x=params.get("x"), y=params.get("y"),
                width=params.get("width"), height=params.get("height"),
                kind=params.get("kind"), points=params.get("points"),
            ),
            "image.calibration": lambda: self.image_calibration(params.get("pixelWidth"),
                                                                  params.get("pixelHeight"), params.get("unit", "um"),
                                                                  clear=bool(params.get("clear", False))),
            "measurement.point": lambda: self.measurement_manual_point(params.get("action"),
                                                                         params.get("x"), params.get("y"),
                                                                         params.get("radius", 10),
                                                                         params.get("pointId"), params.get("roi")),
            "measurement.delete": lambda: self.measurement_delete(params.get("rowId"), params.get("projectId")),
            "document.view": self.document_view,
            "document.open": lambda: self.document_open(params.get("path")),
            "document.create_blank": lambda: self.document_create_blank(params.get("title")),
            "project.import_docx": lambda: self.project_import_docx(params.get("path")),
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
        if params.get("prepareCommit") is True and method in (
                "image.open","wb_slot.open","image.measure","image.measure_batch","table.import_spreadsheets",
                "data.import_files","prism.analysis.run","prism.table.edit","prism.table.exclude",
                "prism.table.paste","prism.table.structure"):
            if not self.project_session_id or params.get("projectSessionId") != self.project_session_id:
                raise RuntimeErrorResponse("conflict", "请刷新项目", "stale_project_session")
            value = self._prepare_commit(method, routes[method])
        else:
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
                "rollingBallRadius": max(0.0, min(500.0, float(s.get("rollingBallRadius") or 0.0))),
                "customBoxes": clean_cb,
                "firstLaneMarker": bool(s.get("firstLaneMarker")),
                "visualBrightness": max(0.5, min(2.5, float(s.get("visualBrightness") if s.get("visualBrightness") is not None else 1.0))),
                "visualContrast": max(0.5, min(3.0, float(s.get("visualContrast") if s.get("visualContrast") is not None else 1.0))),
                "visualInvert": bool(s.get("visualInvert")),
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
    sent_raw = raw.get("sentState")
    sent_clean = None
    if isinstance(sent_raw, dict):
        tmap_clean = {}
        if isinstance(sent_raw.get("targetsMap"), dict):
            for tk, tv in list(sent_raw["targetsMap"].items())[:64]:
                if isinstance(tv, dict):
                    tmap_clean[str(tk)[:256]] = {
                        "tableId": str(tv.get("tableId") or "")[:64] or None,
                        "analysisId": str(tv.get("analysisId") or "")[:64] or None,
                        "graphId": str(tv.get("graphId") or "")[:64] or None,
                    }
        sent_clean = {
            "digest": str(sent_raw.get("digest") or "")[:128],
            "firstTableId": str(sent_raw.get("firstTableId") or "")[:64] or None,
            "firstGraphId": str(sent_raw.get("firstGraphId") or "")[:64] or None,
            "firstAnalysisId": str(sent_raw.get("firstAnalysisId") or "")[:64] or None,
            "tableIds": [str(x)[:64] for x in list(sent_raw.get("tableIds") or [])[:32]],
            "analysisIds": [str(x)[:64] for x in list(sent_raw.get("analysisIds") or [])[:32]],
            "graphIds": [str(x)[:64] for x in list(sent_raw.get("graphIds") or [])[:32]],
            "targetsMap": tmap_clean,
            "sentAt": str(sent_raw.get("sentAt") or "")[:40],
        }
    return {
        "version": 1,
        "activeBlotId": str(raw.get("activeBlotId") or "")[:64],
        "activeBrushGroup": str(raw.get("activeBrushGroup") or "对照组")[:64],
        "normMode": str(raw.get("normMode") or "fold_change_per_blot")[:40],
        "controlGroup": str(raw.get("controlGroup") or "")[:64],
        "mergeBlotIds": [str(x)[:64] for x in list(raw.get("mergeBlotIds") or [])[:32]],
        "activeTargetKey": str(raw.get("activeTargetKey") or "")[:80],
        "sentState": sent_clean,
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
