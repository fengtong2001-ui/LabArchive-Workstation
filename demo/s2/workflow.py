"""DEMO-02 S2 headless composition root: WB images -> MOD-D -> MOD-A sheet -> MOD-C Prism -> MOD-G slides.

Only public module interfaces are composed here.  No business logic of ImageJ, grid,
Prism or Slides is reimplemented; the integration layer owns only the synthetic
workspace, the measurement append/undo/redo index (matching the UI-WB design
semantics), the image-source locator guard, and the headless SHELL-01 pane wiring.
"""
from __future__ import annotations

import copy
import hashlib
import math
import re
from pathlib import Path

from adapters.imagej import ImageJEngine
from editors.grid import GridSession
from editors.image import ImageSession, ImageSessionError
from editors.prism import ColumnTable, PrismSession
from editors.slides import SlidesSession
from shell import WorkbenchShell
from shell.errors import error_response, ok_response
from workers.stats import StatsEngine

from .artifacts import synthetic_wb_specs, write_wb_fixtures
from .panes import (ImagePaneEditor, PrismPaneEditor, SheetPaneEditor, SlidesPaneEditor)

SHEET_NAME = "Measurements"
HEADERS = ["序号", "图像文件", "图像版本ID", "ROI", "X", "Y", "宽", "高",
           "面积px", "面积um2", "均值", "标定", "来源路径", "原始像素SHA256", "图像修订"]
COLUMN_FIELDS = ["sequence", "imageFile", "imageId", "roiId", "x", "y", "width", "height",
                 "areaPx", "areaUm2", "mean", "calibrationLabel", "sourcePath",
                 "rawPixelHash", "imageVersion"]
NUMERIC_HEADERS = {"序号", "X", "Y", "宽", "高", "面积px", "面积um2", "均值"}
GROUP_COLUMNS = {"band-01": "grp-band-01", "band-02": "grp-band-02"}
SOURCE_ID = "prism:s2:wb-grouped"
PROFILE_CHOICES = ("imagej-classic", "fiji")


def _col_name(n: int) -> str:
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


COL_LETTERS = {header: _col_name(i + 1) for i, header in enumerate(HEADERS)}
HEADER_CELLS = {header: "%s1" % COL_LETTERS[header] for header in HEADERS}
ROW_CELLS = {header: {r: "%s%d" % (COL_LETTERS[header], r) for r in range(2, 80)}
             for header in HEADERS}


def _cell(header, row):
    return "%s%d" % (COL_LETTERS[header], row)


def _fmt_num(value):
    if value is None:
        return "-"
    if isinstance(value, float):
        return format(value, ".10g")
    return str(value)


def _calibration_label(cal):
    pw = cal.get("pixelWidth", 1.0)
    ph = cal.get("pixelHeight", 1.0)
    unit = cal.get("unit", "pixel")
    return "%gx%g%s" % (pw, ph, unit)


class S2Workflow:
    """Headless S2 workspace inside one fresh synthetic root (no user paths)."""

    def __init__(self, root, profile="imagej-classic"):
        if profile not in PROFILE_CHOICES:
            raise ValueError("unsupported internal image profile %r" % (profile,))
        self.root = Path(root).resolve()
        if self.root.exists() and any(self.root.iterdir()):
            raise ValueError("S2Workflow requires a fresh empty workspace root")
        self.root.mkdir(parents=True, exist_ok=True)
        self.profile = profile
        self.specs = synthetic_wb_specs()
        self.fixtures = write_wb_fixtures(self.root)

        self.engine = ImageJEngine()
        start = self.engine.start()
        if not start.get("ok"):
            raise ValueError("ImageJ headless helper failed to start: %s" % (start,))
        self.engine_start = start
        self.engine_info = start.get("helper") or {}

        self.image_sessions = {}
        self.sources = {}
        for key in ("band-01", "band-02"):
            spec = self.specs[key]
            fixture = self.fixtures[key]
            path = self.root / fixture["relPath"]
            try:
                sess = ImageSession.open_image_file(
                    self.engine, path, session_id="s2-image-" + key,
                    image_id=spec["imageId"], display_name=spec["displayName"],
                    profile=self.profile, asset_id="asset:image:" + key)
            except ImageSessionError as exc:
                self.engine.close()
                raise ValueError("failed to open synthetic WB image %s: %s" % (key, exc.response))
            cal = sess.set_calibration(2.0, 3.0, "um")
            if not cal.get("ok"):
                self.engine.close()
                raise ValueError("failed to calibrate %s: %s" % (key, cal))
            self.image_sessions[key] = sess
            self.sources[key] = {
                "imageKey": key, "imageId": spec["imageId"],
                "displayName": fixture["relPath"].split("/")[-1],
                "locator": fixture["relPath"], "initialLocator": fixture["relPath"],
                "fileSha256": fixture["sha256"], "bytes": fixture["bytes"],
                "rawPixelHash": sess.raw_pixel_hash(),
                "imageVersion": sess.image_version,
                "status": "linked", "reconnectLog": [],
            }

        # Decoy image with the same display name as band-01.png; used only to prove
        # identity separation and forbidden silent relinking.
        decoy = self.specs["decoy"]
        decoy_path = self.root / decoy["relPath"]
        try:
            decoy_sess = ImageSession.open_image_file(
                self.engine, decoy_path, session_id="s2-image-decoy",
                image_id=decoy["imageId"], display_name=decoy["displayName"],
                profile=self.profile, asset_id="asset:image:decoy")
        except ImageSessionError as exc:
            self.engine.close()
            raise ValueError("failed to open decoy image: %s" % (exc.response,))
        if not decoy_sess.set_calibration(2.0, 3.0, "um").get("ok"):
            self.engine.close()
            raise ValueError("failed to calibrate decoy image")
        decoy_sel = decoy_sess.select_roi("decoy-roi", x=2, y=1, width=4, height=2)
        decoy_meas = decoy_sess.measure("decoy-roi", label="decoy-band01-rect")
        if not decoy_sel.get("ok") or not decoy_meas.get("ok"):
            self.engine.close()
            raise ValueError("failed to measure decoy image: %s %s" % (decoy_sel, decoy_meas))
        self.decoy_session = decoy_sess
        self.decoy_baseline = decoy_meas["row"]

        # MOD-A: one worksheet, one measurement row per appended record.
        self.grid = GridSession("grid-s2", asset_id="asset:grid:s2-measurements",
                                display_name="S2-measurements.xlsx", session_id="grid-s2",
                                sheet_name=SHEET_NAME)
        for header in HEADERS:
            res = self.grid.set_cell_value(HEADER_CELLS[header], header, "text",
                                           sheet=SHEET_NAME)
            if not res.get("ok"):
                self.engine.close()
                raise ValueError("failed to seed measurement header: %s" % (res,))

        # MOD-C: grouped-by-image means in a normal ColumnTable consumed via public API.
        table = ColumnTable("table-s2", "S2 WB grouped means")
        for key in ("band-01", "band-02"):
            table.ensure_column(GROUP_COLUMNS[key], self.specs[key]["displayName"])
        self.prism = PrismSession(
            "prism-s2", table=table, stats_engine=StatsEngine(),
            analysis_columns=[GROUP_COLUMNS["band-01"], GROUP_COLUMNS["band-02"]],
            graph_id="graph-s2", graph_title="S2 WB 均值按图分组",
            asset_id="asset:prism:s2")

        # MOD-G: three-slide presentation; charts/summary are attached on first two rows.
        self.slides = SlidesSession("slides-s2", presentation_id="pres-s2",
                                    title="S2 WB 测量汇报", initial_slides=0)
        self.slide_ids = []
        for title, body in [
            ("S2 WB 灰度测量与汇报",
             "合成 WB 条带测量；测量记录追加到同一张 MOD-A 工作表。"),
            ("结果摘要与动态/冻结图",
             "动态图随同一表追加/撤销更新；冻结图保留初始测量版本。"),
            ("方法与边界",
             "无头 ImageJ 1.54p、Prism 分组汇总与 SHELL-01 视图模型；未启动 GUI/Office 软件。"),
        ]:
            res = self.slides.insert_slide(title=title, body=body)
            if not res.get("ok"):
                self.engine.close()
                raise ValueError("failed to create presentation slide: %s" % res)
            self.slide_ids.append(res["result"]["slideId"])

        self.records = []
        self.record_redo_stack = []
        self.record_counter = 0
        self.duplicate_attempts = []
        self.append_log = []
        self.remove_log = []
        self.source_check_log = []
        self.source_event_log = []
        self.prism_analysis_events = []
        self.presentation_ready = False
        self.dynamic_chart_id = None
        self.frozen_chart_id = None
        self.summary_shape_id = None
        self.frozen_initial_snapshot = None
        self.last_slide_sync = None
        self.shell = None
        self.panes = {}
        self.pane_ids = {}
        self._source_seq = 0
        self.closed = False

    # ---------------- generic helpers ----------------
    def _rel_path(self, relative):
        rel = Path(str(relative))
        if rel.is_absolute():
            raise ValueError("path must be relative to the fresh synthetic root")
        target = (self.root / rel).resolve()
        try:
            target.relative_to(self.root)
        except ValueError:
            raise ValueError("path escapes the synthetic workspace root")
        return target, rel.as_posix()

    def _trace_source(self):
        self._source_seq += 1
        return "s2-source-%04d" % self._source_seq

    def _record_public(self, record):
        return copy.deepcopy(record)

    def _write_record_row(self, record):
        values = {
            "序号": record["sequence"], "图像文件": record["imageFile"],
            "图像版本ID": record["imageId"], "ROI": record["roiId"],
            "X": record["x"], "Y": record["y"], "宽": record["width"], "高": record["height"],
            "面积px": record["areaPx"], "面积um2": record["areaUm2"],
            "均值": record["mean"], "标定": record["calibrationLabel"],
            "来源路径": record["sourcePath"], "原始像素SHA256": record["rawPixelHash"],
            "图像修订": record["imageVersion"],
        }
        for header in HEADERS:
            res = self.grid.set_cell_value(_cell(header, record["rowNumber"]), values[header],
                                           "number" if header in NUMERIC_HEADERS else "text",
                                           sheet=SHEET_NAME)
            if not res.get("ok"):
                return res
        return ok_response(rowNumber=record["rowNumber"], cellsWritten=len(HEADERS))

    def _clear_record_row(self, row_number):
        for header in reversed(HEADERS):
            res = self.grid.set_cell_value(_cell(header, row_number), None, sheet=SHEET_NAME)
            if not res.get("ok"):
                return res
        return ok_response(rowNumber=row_number, cellsCleared=len(HEADERS))

    def sheet_row(self, row_number):
        return {header: self.grid.cell_value(_cell(header, row_number), SHEET_NAME)
                for header in HEADERS}

    def sheet_rows(self):
        rows = []
        for record in self.records:
            rows.append(self.sheet_row(record["rowNumber"]))
        return rows

    def prism_group_values(self):
        snap = self.prism.input_snapshot()
        by_id = {g["id"]: g for g in snap.get("groups") or []}
        out = {}
        for key, col in GROUP_COLUMNS.items():
            group = by_id.get(col) or {}
            vals = [float(c["value"]) for c in group.get("cells") or []
                    if c.get("state") == "value" and c.get("value") is not None]
            out[key] = vals
        return out

    def _maybe_run_analysis(self):
        values = self.prism_group_values()
        counts = {k: len(v) for k, v in values.items()}
        event = {"counts": counts, "prismDocumentVersion": self.prism.document_version}
        if counts and min(counts.values()) >= 2:
            res = self.prism.run_analysis(equal_variance=True, alternative="two-sided", alpha=0.05)
            if res.get("ok"):
                event.update({"status": "succeeded",
                              "resultVersion": res.get("resultVersion"),
                              "sampleSizes": copy.deepcopy(res.get("sampleSizes")),
                              "mean1": (res.get("values") or {}).get("mean1"),
                              "mean2": (res.get("values") or {}).get("mean2"),
                              "variance1": (res.get("values") or {}).get("variance1"),
                              "variance2": (res.get("values") or {}).get("variance2"),
                              "pValue": (res.get("values") or {}).get("pValue")})
            else:
                event.update({"status": "failed", "errorCode": (res.get("error") or {}).get("code"),
                              "reason": (res.get("error") or {}).get("reason")})
        else:
            current = self.prism.result_public()
            event["status"] = "succeeded" if current.get("ok") else (
                "insufficient_samples" if counts and min(counts.values()) < 2 else "not_started")
            if not current.get("ok"):
                event["reason"] = (current.get("error") or {}).get("reason")
        self.prism_analysis_events.append(event)
        return copy.deepcopy(event)

    def _prism_payload(self):
        graph = self.prism.graph_public()
        result_version = graph.get("resultVersion") or self.prism.document_version
        digest = graph.get("inputDigest") or self.prism.input_digest()
        return {"sourceId": SOURCE_ID, "resultVersion": result_version,
                "inputDigest": digest, "graph": copy.deepcopy(graph)}

    def group_summary(self):
        values_by_key = self.prism_group_values()
        groups = []
        for key in ("band-01", "band-02"):
            vals = list(values_by_key.get(key) or [])
            n = len(vals)
            mean = (sum(vals) / n) if n else None
            sd = None
            if n > 1:
                sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / (n - 1))
            recs = [r for r in self.records if r["imageKey"] == key]
            groups.append({
                "imageKey": key, "imageId": self.specs[key]["imageId"],
                "columnId": GROUP_COLUMNS[key], "seriesId": GROUP_COLUMNS[key],
                "n": n, "values": vals, "mean": mean, "sampleSd": sd,
                "rowNumbers": [r["rowNumber"] for r in recs],
                "recordIds": [r["recordId"] for r in recs],
            })
        analysis = self.prism.result_public()
        analysis_public = None
        if analysis.get("ok"):
            vals = analysis.get("values") or {}
            analysis_public = {
                "ok": True, "resultVersion": analysis.get("resultVersion"),
                "method": analysis.get("method"), "sampleSizes": analysis.get("sampleSizes"),
                "mean1": vals.get("mean1"), "mean2": vals.get("mean2"),
                "variance1": vals.get("variance1"), "variance2": vals.get("variance2"),
                "pValue": vals.get("pValue"), "inputDigest": analysis.get("inputDigest"),
            }
        else:
            err = analysis.get("error") or {}
            analysis_public = {"ok": False, "code": err.get("code"), "reason": err.get("reason")}
        return {
            "groups": groups, "rowCount": len(self.records),
            "prismDocumentVersion": self.prism.document_version,
            "prismInputDigest": self.prism.input_digest(),
            "prismAnalysis": analysis_public,
            "prismGraphVersion": self.prism.graph_public().get("dataVersion"),
            "prismGraphResultVersion": self.prism.graph_public().get("resultVersion"),
        }

    def _summary_text(self):
        summary = self.group_summary()
        lines = ["S2 测量摘要（%d 行；按图像分组）" % summary["rowCount"]]
        for g in summary["groups"]:
            lines.append("%s: n=%d 均值=%s SD=%s 值=%s" % (
                g["imageKey"], g["n"], _fmt_num(g["mean"]), _fmt_num(g["sampleSd"]),
                "[" + ", ".join(_fmt_num(v) for v in g["values"]) + "]"))
        return "\n".join(lines)

    # ---------------- presentation (MOD-G) ----------------
    def setup_presentation(self):
        if self.presentation_ready:
            return ok_response(alreadyReady=True, dynamicChartId=self.dynamic_chart_id,
                               frozenChartId=self.frozen_chart_id)
        if len(self.records) < 2:
            return error_response("invalid_request", "at least two baseline measurements required",
                                  reason="insufficient_measurements", trace_id="s2-slides")
        slide_id = self.slide_ids[1]
        payload = self._prism_payload()
        dyn = self.slides.paste_chart(slide_id, payload, x=500000, y=1600000,
                                      width=3500000, height=2200000, frozen=False,
                                      name="WB 动态图")
        if not dyn.get("ok"):
            return dyn
        frozen = self.slides.paste_chart(slide_id, payload, x=4300000, y=1600000,
                                         width=3500000, height=2200000, frozen=True,
                                         name="WB 冻结图")
        if not frozen.get("ok"):
            return frozen
        summary_shape = self.slides.add_shape(
            slide_id, shape_type="textbox", x=500000, y=4000000, width=7300000,
            height=1700000, text=self._summary_text(), name="测量摘要")
        if not summary_shape.get("ok"):
            return summary_shape
        pub = self.slides.publish_source(payload)
        if not pub.get("ok"):
            return pub
        self.dynamic_chart_id = dyn["result"]["shapeId"]
        self.frozen_chart_id = frozen["result"]["shapeId"]
        self.summary_shape_id = summary_shape["result"]["shapeId"]
        self.presentation_ready = True
        located = self.slides.locate_chart(self.frozen_chart_id)
        if not located.get("ok"):
            return located
        self.frozen_initial_snapshot = {
            "shapeId": self.frozen_chart_id,
            "sourceVersion": located.get("sourceVersion"),
            "bindingVersion": located.get("bindingVersion"),
            "pngSha256": located.get("pngSha256"),
            "analysisSummary": copy.deepcopy(located.get("analysisSummary")),
            "graphData": copy.deepcopy(located.get("graphData")),
            "frame": copy.deepcopy(located.get("frame")),
            "sourceTrace": copy.deepcopy(located.get("sourceTrace")),
        }
        return ok_response(ready=True, dynamicChartId=self.dynamic_chart_id,
                           frozenChartId=self.frozen_chart_id,
                           summaryShapeId=self.summary_shape_id,
                           initialPayloadVersion=payload["resultVersion"],
                           frozenInitial=copy.deepcopy(self.frozen_initial_snapshot),
                           presentationVersion=self.slides.presentation_version)

    def sync_presentation(self):
        if not self.presentation_ready:
            self.last_slide_sync = {"ready": False}
            return {"ready": False}
        payload = self._prism_payload()
        pub = self.slides.publish_source(payload)
        refresh = self.slides.refresh_dynamic() if pub.get("ok") else pub
        text = self._summary_text()
        text_res = self.slides.set_shape_text(self.summary_shape_id, text)
        info = {
            "ready": True, "payloadVersion": payload["resultVersion"],
            "payloadDigest": payload["inputDigest"], "publishOk": bool(pub.get("ok")),
            "staleCharts": copy.deepcopy(pub.get("staleCharts")),
            "refreshOk": bool(refresh.get("ok")),
            "updatedCharts": copy.deepcopy(refresh.get("updatedCharts")),
            "frozenUntouched": copy.deepcopy(refresh.get("frozenUntouched")),
            "refreshErrors": copy.deepcopy(refresh.get("errors")),
            "summaryText": text, "summaryTextOk": bool(text_res.get("ok")),
            "presentationVersion": self.slides.presentation_version,
        }
        self.last_slide_sync = info
        return info

    def slides_state(self):
        charts = self.slides.chart_objects()
        located = {}
        for chart in charts:
            loc = self.slides.locate_chart(chart["shapeId"])
            located[chart["shapeId"]] = {
                "ok": bool(loc.get("ok")), "chartMode": loc.get("chartMode"),
                "frozen": loc.get("frozen"), "sourceVersion": loc.get("sourceVersion"),
                "bindingVersion": loc.get("bindingVersion"),
                "currentSourceVersion": loc.get("currentSourceVersion"),
                "pngSha256": loc.get("pngSha256"), "stdStale": loc.get("stale"),
                "analysisSummary": copy.deepcopy(loc.get("analysisSummary")),
                "sourceTrace": copy.deepcopy(loc.get("sourceTrace")),
                "frame": copy.deepcopy(loc.get("frame")),
            }
        summary_text = None
        if self.summary_shape_id:
            info = self.slides.shape_info(self.summary_shape_id)
            if info.get("ok"):
                shape = info.get("shape") or {}
                paras = shape.get("paragraphs") or []
                summary_text = "\n".join(p.get("text", "") for p in paras)
        return {
            "presentationVersion": self.slides.presentation_version,
            "slideOrder": [s["slideId"] for s in self.slides.thumbnails()],
            "thumbnails": [{"slideId": s["slideId"], "title": s["title"],
                            "order": i + 1} for i, s in enumerate(self.slides.thumbnails())],
            "charts": charts, "located": located,
            "summaryText": summary_text,
            "dynamicChartId": self.dynamic_chart_id,
            "frozenChartId": self.frozen_chart_id,
            "frozenInitial": copy.deepcopy(self.frozen_initial_snapshot),
        }

    # ---------------- measurement append / undo / delete (S2) ----------------
    def append_measurement(self, image_key, roi_id, rect, label=None):
        if image_key not in self.image_sessions:
            return error_response("not_found", "unknown image key %r" % (image_key,),
                                  reason="image_not_found", trace_id=self._trace_source())
        try:
            rect_tuple = tuple(int(v) for v in rect)
        except (TypeError, ValueError):
            return error_response("invalid_request", "rect must be four integers",
                                  reason="invalid_roi", trace_id=self._trace_source())
        if len(rect_tuple) != 4:
            return error_response("invalid_request", "rect must be [x, y, width, height]",
                                  reason="invalid_roi", trace_id=self._trace_source())
        existing = next((r for r in self.records if r["imageKey"] == image_key
                         and tuple(r["rect"]) == rect_tuple), None)
        if existing is not None:
            entry = {"imageKey": image_key, "rect": list(rect_tuple), "roiId": roi_id,
                     "duplicate": True, "rowNumber": existing["rowNumber"],
                     "recordId": existing["recordId"], "appended": False}
            self.duplicate_attempts.append(entry)
            return ok_response(operation="measure_append", appended=False, duplicate=True,
                               reason="same_image_same_roi", rowNumber=existing["rowNumber"],
                               record=self._record_public(existing),
                               duplicateAttempt=copy.deepcopy(entry),
                               rowCount=len(self.records))
        session = self.image_sessions[image_key]
        x, y, width, height = rect_tuple
        sel = session.select_roi(roi_id, "rectangle", x=x, y=y, width=width, height=height)
        if not sel.get("ok"):
            return sel
        meas = session.measure(roi_id, label=label)
        if not meas.get("ok"):
            return meas
        row = meas["row"]
        source = self.sources[image_key]
        self.record_counter += 1
        sequence = len(self.records) + 1
        local_index = sum(1 for r in self.records if r["imageKey"] == image_key) + 1
        calibration = copy.deepcopy(row["calibration"])
        record = {
            "recordId": "m-%04d" % self.record_counter,
            "sequence": sequence,
            "rowNumber": sequence + 1,
            "prismRow": local_index + 1,
            "imageKey": image_key,
            "imageId": row["imageId"],
            "imageVersion": row["imageVersion"],
            "imageFile": row["imageFile"],
            "sourcePath": source["locator"],
            "sourceSha256": source["fileSha256"],
            "rawPixelHash": row["rawPixelHash"],
            "imageResultRowId": meas["rowId"],
            "roiId": row["roiId"],
            "roiKind": row["roiKind"],
            "rect": list(rect_tuple),
            "x": row["x"], "y": row["y"], "width": row["width"], "height": row["height"],
            "coordinateSystem": copy.deepcopy(row["coordinateSystem"]),
            "calibration": calibration,
            "calibrationLabel": _calibration_label(calibration),
            "areaPx": row["areaPx"], "areaUm2": row["areaUm2"],
            "mean": row["mean"], "stdDev": row["stdDev"],
            "min": row["min"], "max": row["max"],
            "intDen": row["intDen"], "rawIntDen": row["rawIntDen"],
            "values": copy.deepcopy(row["values"]),
            "resultsTable": copy.deepcopy(row["resultsTable"]),
            "imagejVersion": row.get("imagejVersion"),
            "engine": copy.deepcopy(row.get("engine")),
            "runId": row.get("runId"),
        }
        grid_res = self._write_record_row(record)
        if not grid_res.get("ok"):
            return grid_res
        prism_res = self.prism.set_cell_value(GROUP_COLUMNS[image_key], record["prismRow"],
                                              record["mean"], "number")
        if not prism_res.get("ok"):
            self._clear_record_row(record["rowNumber"])
            return prism_res
        self.records.append(record)
        self.record_redo_stack.clear()
        analysis = self._maybe_run_analysis()
        slides_sync = self.sync_presentation()
        result = {
            "appended": True, "duplicate": False, "rowNumber": record["rowNumber"],
            "record": self._record_public(record), "gridRow": self.sheet_row(record["rowNumber"]),
            "prismUpdate": {"column": GROUP_COLUMNS[image_key], "row": record["prismRow"],
                            "value": record["mean"],
                            "documentVersion": self.prism.document_version},
            "analysis": analysis, "slides": slides_sync,
            "groups": self.group_summary()["groups"],
        }
        self.append_log.append({"rowNumber": record["rowNumber"],
                                "recordId": record["recordId"],
                                "imageKey": image_key, "mean": record["mean"]})
        return ok_response(operation="measure_append", **result)

    def _remove_last_record(self, keep_redo):
        if not self.records:
            return error_response("invalid_command", "no measurement rows to remove",
                                  reason="empty_measurement_history",
                                  trace_id=self._trace_source())
        record = self.records.pop()
        grid_res = self._clear_record_row(record["rowNumber"])
        if not grid_res.get("ok"):
            self.records.append(record)
            return grid_res
        prism_res = self.prism.clear_cell(GROUP_COLUMNS[record["imageKey"]], record["prismRow"])
        if not prism_res.get("ok"):
            self.records.append(record)
            self._write_record_row(record)
            return prism_res
        if keep_redo:
            self.record_redo_stack.append(record)
        else:
            self.record_redo_stack.clear()
        analysis = self._maybe_run_analysis()
        slides_sync = self.sync_presentation()
        return ok_response(removed=True, record=self._record_public(record),
                           rowNumber=record["rowNumber"], rowCount=len(self.records),
                           redoDepth=len(self.record_redo_stack),
                           gridCellsCleared=grid_res.get("cellsCleared"),
                           prismCleared={"column": GROUP_COLUMNS[record["imageKey"]],
                                         "row": record["prismRow"]},
                           analysis=analysis, slides=slides_sync,
                           groups=self.group_summary()["groups"])

    def undo_measurement(self):
        res = self._remove_last_record(keep_redo=True)
        if res.get("ok"):
            self.remove_log.append({"operation": "undo", "rowNumber": res["rowNumber"]})
        return res

    def delete_last_measurement(self):
        res = self._remove_last_record(keep_redo=False)
        if res.get("ok"):
            res["deleted"] = True
            self.remove_log.append({"operation": "delete", "rowNumber": res["rowNumber"]})
        return res

    def redo_measurement(self):
        if not self.record_redo_stack:
            return error_response("invalid_command", "no measurement redo available",
                                  reason="empty_measurement_redo",
                                  trace_id=self._trace_source())
        record = self.record_redo_stack.pop()
        record = copy.deepcopy(record)
        record["rowNumber"] = len(self.records) + 2
        grid_res = self._write_record_row(record)
        if not grid_res.get("ok"):
            return grid_res
        prism_res = self.prism.set_cell_value(GROUP_COLUMNS[record["imageKey"]],
                                              record["prismRow"], record["mean"], "number")
        if not prism_res.get("ok"):
            self._clear_record_row(record["rowNumber"])
            return prism_res
        self.records.append(record)
        analysis = self._maybe_run_analysis()
        slides_sync = self.sync_presentation()
        return ok_response(operation="measure_redo", redone=True,
                           rowNumber=record["rowNumber"],
                           record=self._record_public(record),
                           gridRow=self.sheet_row(record["rowNumber"]),
                           rowCount=len(self.records),
                           redoDepth=len(self.record_redo_stack),
                           analysis=analysis, slides=slides_sync,
                           groups=self.group_summary()["groups"])

    # ---------------- reverse lookup (row / group -> image version & ROI) ----------------
    def locate_measurement_row(self, row_number):
        record = next((r for r in self.records if r["rowNumber"] == int(row_number)), None)
        if record is None:
            return error_response("not_found", "measurement row %r not found" % (row_number,),
                                  reason="measurement_row_not_found",
                                  trace_id=self._trace_source())
        session = self.image_sessions[record["imageKey"]]
        trace = session.locate_result(record["imageResultRowId"])
        group = next((g for g in self.group_summary()["groups"]
                      if g["imageKey"] == record["imageKey"]), None)
        return ok_response(rowNumber=record["rowNumber"], record=self._record_public(record),
                           gridRow=self.sheet_row(record["rowNumber"]),
                           trace=trace,
                           prism={"column": GROUP_COLUMNS[record["imageKey"]],
                                  "row": record["prismRow"],
                                  "value": self.prism.cell_value(
                                      GROUP_COLUMNS[record["imageKey"]], record["prismRow"])},
                           group=copy.deepcopy(group),
                           source=self.source_summary(record["imageKey"]))

    def locate_group(self, image_key):
        if image_key not in ("band-01", "band-02"):
            return error_response("not_found", "group %r not found" % (image_key,),
                                  reason="group_not_found", trace_id=self._trace_source())
        group = next((g for g in self.group_summary()["groups"]
                      if g["imageKey"] == image_key), None)
        recs = [r for r in self.records if r["imageKey"] == image_key]
        traces = []
        for r in recs:
            tr = self.image_sessions[image_key].locate_result(r["imageResultRowId"])
            traces.append({"recordId": r["recordId"], "rowNumber": r["rowNumber"],
                           "trace": tr})
        return ok_response(imageKey=image_key, imageId=self.specs[image_key]["imageId"],
                           group=copy.deepcopy(group), records=[self._record_public(r) for r in recs],
                           traces=traces, source=self.source_summary(image_key),
                           prismColumn=GROUP_COLUMNS[image_key])

    # ---------------- image source locator guard (move / external change / explicit reconnect) ----------------
    def source_summary(self, image_key):
        meta = self.sources[image_key]
        sess = self.image_sessions[image_key]
        return {"imageKey": image_key, "imageId": meta["imageId"],
                "locator": meta["locator"], "initialLocator": meta["initialLocator"],
                "fileSha256": meta["fileSha256"], "rawPixelHash": meta["rawPixelHash"],
                "imageVersion": sess.image_version,
                "measurementCount": sum(1 for r in self.records if r["imageKey"] == image_key),
                "reconnectCount": len(meta["reconnectLog"])}

    def check_source(self, image_key):
        if image_key not in self.sources:
            return error_response("not_found", "unknown image key %r" % (image_key,),
                                  reason="image_not_found", trace_id=self._trace_source())
        meta = self.sources[image_key]
        path = self.root / meta["locator"]
        trace_id = self._trace_source()
        entry = {"imageKey": image_key, "locator": meta["locator"], "traceId": trace_id}
        if not path.is_file():
            error = error_response(
                "not_found", "图像源不可用：登记路径缺失，禁止自动匹配同名文件",
                reason="source_unavailable",
                details={"imageId": meta["imageId"], "recordedLocator": meta["locator"],
                         "autoMatched": False},
                recoverable=True, actions=["reselect", "reload"], trace_id=trace_id)
            entry["result"] = "source_unavailable"
            self.source_check_log.append(entry)
            return error
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != meta["fileSha256"]:
            error = error_response(
                "fingerprint_mismatch", "同名路径内容与原图指纹不符，禁止静默当作原图",
                reason="source_modified",
                details={"imageId": meta["imageId"], "recordedLocator": meta["locator"],
                         "expectedSha256": meta["fileSha256"], "actualSha256": actual,
                         "autoMatched": False},
                recoverable=True, actions=["reselect", "reload", "compare"], trace_id=trace_id)
            entry["result"] = "source_modified"
            self.source_check_log.append(entry)
            return error
        meta["status"] = "linked"
        res = ok_response(status="linked", linked=True, imageKey=image_key,
                          imageId=meta["imageId"], locator=meta["locator"],
                          sha256=actual, rawPixelHash=meta["rawPixelHash"],
                          imageVersion=self.image_sessions[image_key].image_version,
                          measurementCount=sum(1 for r in self.records
                                               if r["imageKey"] == image_key))
        entry["result"] = "linked"
        self.source_check_log.append(entry)
        return res

    def move_source(self, image_key, new_relative):
        if image_key not in self.sources:
            return error_response("not_found", "unknown image key %r" % (image_key,),
                                  reason="image_not_found", trace_id=self._trace_source())
        meta = self.sources[image_key]
        old_path = self.root / meta["locator"]
        try:
            new_path, normalized = self._rel_path(new_relative)
        except ValueError as exc:
            return error_response("invalid_request", str(exc), reason="path_outside_workspace",
                                  trace_id=self._trace_source())
        if not old_path.is_file():
            return error_response("not_found", "recorded image source is not present",
                                  reason="source_unavailable",
                                  trace_id=self._trace_source())
        new_path.parent.mkdir(parents=True, exist_ok=True)
        old_path.rename(new_path)
        meta["status"] = "disconnected"
        event = {"event": "external_move", "imageKey": image_key,
                 "fromLocator": meta["locator"], "toLocation": normalized,
                 "recordedLocatorKept": meta["locator"]}
        self.source_event_log.append(event)
        return ok_response(operation="external_move", moved=True,
                           imageKey=image_key, imageId=meta["imageId"],
                           fromLocator=meta["locator"], newLocation=normalized,
                           recordedLocator=meta["locator"],
                           measurementCount=sum(1 for r in self.records
                                                if r["imageKey"] == image_key),
                           imageVersionPreserved=self.image_sessions[image_key].image_version)

    def reconnect_source(self, image_key, candidate_relative, actor="integrator"):
        if image_key not in self.sources:
            return error_response("not_found", "unknown image key %r" % (image_key,),
                                  reason="image_not_found", trace_id=self._trace_source())
        meta = self.sources[image_key]
        trace_id = self._trace_source()
        try:
            candidate_path, normalized = self._rel_path(candidate_relative)
        except ValueError as exc:
            return error_response("invalid_request", str(exc), reason="path_outside_workspace",
                                  trace_id=trace_id)
        if not candidate_path.is_file():
            return error_response("not_found", "候选图像文件不存在",
                                  reason="source_unavailable",
                                  details={"imageId": meta["imageId"],
                                           "candidate": normalized},
                                  recoverable=True, actions=["reselect"],
                                  trace_id=trace_id)
        actual = hashlib.sha256(candidate_path.read_bytes()).hexdigest()
        if actual != meta["fileSha256"]:
            event = {"event": "reconnect_rejected", "imageKey": image_key,
                     "candidate": normalized, "expectedSha256": meta["fileSha256"],
                     "actualSha256": actual, "reason": "source_identity_mismatch"}
            meta["reconnectLog"].append(event)
            self.source_event_log.append(event)
            return error_response(
                "fingerprint_mismatch", "候选同名文件与原图指纹不符，禁止静默重连",
                reason="source_identity_mismatch",
                details={"imageId": meta["imageId"], "candidate": normalized,
                         "expectedSha256": meta["fileSha256"], "actualSha256": actual,
                         "recordedLocator": meta["locator"], "autoMatched": False},
                recoverable=True, actions=["reselect"], trace_id=trace_id)
        previous = meta["locator"]
        meta["locator"] = normalized
        meta["status"] = "linked"
        event = {"event": "explicit_reconnect", "imageKey": image_key,
                 "previousLocator": previous, "locator": normalized,
                 "sha256": actual, "actor": actor, "remeasured": False}
        meta["reconnectLog"].append(event)
        self.source_event_log.append(event)
        return ok_response(operation="explicit_reconnect", status="linked", linked=True,
                           imageKey=image_key, imageId=meta["imageId"],
                           previousLocator=previous, locator=normalized,
                           sha256=actual, rawPixelHash=meta["rawPixelHash"],
                           imageVersion=self.image_sessions[image_key].image_version,
                           remeasured=False,
                           measurementCount=sum(1 for r in self.records
                                                if r["imageKey"] == image_key))

    # ---------------- SHELL-01 pane model (headless; no GUI) ----------------
    def setup_shell(self):
        if self.shell is not None:
            return ok_response(alreadyReady=True, paneIds=copy.deepcopy(self.pane_ids))
        self.shell = WorkbenchShell()
        self.panes = {
            "image": ImagePaneEditor(self.image_sessions["band-01"], "s2-pane-image",
                                     "band-01.png"),
            "sheet": SheetPaneEditor(self.grid, "s2-pane-sheet", "S2-measurements.xlsx",
                                     sheet=SHEET_NAME),
            "prism": PrismPaneEditor(self.prism, "s2-pane-prism", "S2 Prism"),
            "slides": SlidesPaneEditor(self.slides, "s2-pane-slides", "S2 WB 汇报.pptx"),
        }
        self.pane_ids = {"image": "pImage", "sheet": "pSheet",
                         "prism": "pPrism", "slides": "pSlides"}
        for key in ("image", "sheet", "prism", "slides"):
            pane = self.panes[key]
            self.shell.register_session(pane.session_id, pane)
            opened = self.shell.open_pane(pane.session_id, pane_id=self.pane_ids[key],
                                          title=pane.display_name, kind=key,
                                          focus=(key == "image"))
            if not opened.get("ok"):
                return opened
        self.shell.focus_pane(self.pane_ids["image"], visible=True, reason="initial")
        return ok_response(ready=True, paneIds=copy.deepcopy(self.pane_ids),
                           order=self.shell.pane_order(),
                           focus=self.shell.focus_state(),
                           subscribers={k: p.subscriber_count() for k, p in self.panes.items()})

    def shell_state(self):
        if self.shell is None:
            return {"ready": False}
        return {
            "order": self.shell.pane_order(),
            "focus": self.shell.focus_state(),
            "imagePane": self.panes["image"].snapshot() if "image" in self.panes else None,
            "sheetPane": self.panes["sheet"].snapshot() if "sheet" in self.panes else None,
            "subscribers": {k: p.subscriber_count() for k, p in self.panes.items()},
            "recentClosed": list(self.shell.recent_closed),
        }

    def close(self):
        if self.closed:
            return {"closed": True, "alreadyClosed": True, "stats": self.engine.stats()}
        before = self.engine.stats()
        self.engine.close()
        after = self.engine.stats()
        self.closed = True
        return {"closed": after.get("alive") is False, "stats": after,
                "beforeAlive": before.get("alive")}


__all__ = ["S2Workflow", "HEADERS", "COLUMN_FIELDS", "SHEET_NAME", "SOURCE_ID",
           "GROUP_COLUMNS"]
