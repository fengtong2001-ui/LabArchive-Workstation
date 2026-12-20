"""Prism editor session for MOD-C: column table, analysis config, graph, undo/redo.

The editor imports only standard library and sibling modules. Statistics are computed
through an injected worker port (analyze(request)) whose PACT-compatible result is kept
as plain JSON data; graph/document consumers read only plain dictionaries.
"""
from __future__ import annotations

import copy
import json
import math

from .anova import (compare_means as anova_compare_means,
                    one_way_anova as anova_one_way_anova,
                    two_way_anova as anova_two_way_anova)
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .figure import (FigureError, build_figure,
                     export_figure_svg as figure_export_svg,
                     update_figure_title as figure_update_title,
                     update_panel_error_bars as figure_update_error_bars,
                     update_panel_significance as figure_update_significance,
                     validate_figure_record)
from .graph import GraphModel
from .layouts import (GroupedTable, LayoutError, XYTable, layout_public_for_table,
                      table_from_snapshot, validate_grouped_pairing,
                      validate_xy_pairing)
from .table import ColumnTable

SESSION_SCHEMA = "prism.session.v1"
METHOD = "ttest_independent_two_sample"


class PrismStoreError(RuntimeError):
    def __init__(self, response):
        self.response = response
        super().__init__("prism store error")


class PrismSession:
    def __init__(self, session_id="prism-session", table=None, stats_engine=None,
                 analysis_columns=None, parameters=None, graph_id="graph-s1",
                 graph_title="S1 Graph", asset_id=None):
        self.session_id = session_id
        self.asset_id = asset_id or f"asset:{session_id}"
        self.table = table or ColumnTable("table-s1", "S1 Column")
        self.stats_engine = stats_engine
        self.analysis_columns = list(analysis_columns) if analysis_columns else None
        self.parameters = {"equal_variance": True, "alternative": "two-sided", "alpha": 0.05}
        if parameters:
            if isinstance(parameters, dict):
                for key in ("equal_variance", "alternative", "alpha"):
                    if key in parameters:
                        self.parameters[key] = parameters[key]
        self.graph = GraphModel(graph_id, graph_title)
        self.figure = None
        self.version_counter = 1
        self.document_version = "r1"
        self.undo_stack = []
        self.redo_stack = []
        self.analysis_started = False
        self.result = None
        self.result_error = None
        self.run_counter = 0
        self.trace_seq = 0
        self.events = []
        self.frozen = []
        self.frozen_counter = 0
        self.store = None
        self.store_session_id = None
        self.store_base_rev = None
        self.store_asset_id = None
        self._last_persisted_text = None
        self.store_last_draft = None
        self.store_last_commit = None
        self._commit_receipts = {}
        self._sync_graph()

    # ---------------- helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return f"prism-{self.trace_seq:04d}"

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions, trace_id=self._trace())

    def _table_kind(self):
        return getattr(self.table, "kind", "column")

    def _layout_public(self):
        return layout_public_for_table(self.table)

    def _layout_error(self, exc):
        return self._err(exc.code, exc.message, reason=exc.reason, details=exc.details)

    def _figure_error(self, exc):
        return self._err(exc.code, exc.message, reason=exc.reason, details=exc.details)

    def _figure_context(self):
        return {"sessionId": self.session_id,
                "documentVersion": self.document_version,
                "tableId": self.table.table_id,
                "tableKind": self._table_kind(),
                "inputDigest": self._input_digest()}

    @staticmethod
    def _figure_summary(record):
        if not isinstance(record, dict):
            return None
        return {
            "figureId": record.get("figureId"),
            "revision": record.get("revision"),
            "figureRevision": record.get("figureRevision"),
            "title": record.get("title"),
            "width": record.get("width"),
            "height": record.get("height"),
            "layoutMode": record.get("layoutMode"),
            "panelIds": [p.get("panelId") for p in record.get("panels", [])],
            "panelCount": len(record.get("panels", [])),
            "errorDefinitions": copy.deepcopy(record.get("errorDefinitions", [])),
            "significanceCount": record.get("significanceCount", 0),
        }

    @staticmethod
    def _bump_figure_revision(new_record, old_record):
        old_rev = int(old_record.get("revision", 1)) if isinstance(old_record, dict) else 0
        rev = old_rev + 1
        new_record["revision"] = rev
        new_record["figureRevision"] = "f%d" % rev
        return new_record

    def _columns(self):
        if self._table_kind() != "column":
            return self.table.column_ids()
        if self.analysis_columns is not None:
            return list(self.analysis_columns)
        return self.table.column_ids()[:2]

    def _input_digest(self, columns=None):
        cols = list(columns) if columns is not None else self._columns()
        return self.table.input_digest(cols)

    def input_snapshot(self):
        return self.table.input_snapshot(self._columns())

    def input_digest(self):
        return self._input_digest()

    def _graph_fields(self, result=None):
        if not result:
            return None
        return {
            "method": result.get("method"),
            "methodLabel": result.get("methodLabel"),
            "parameters": copy.deepcopy(result.get("parameters")),
            "values": copy.deepcopy(result.get("values")),
            "sampleSizes": copy.deepcopy(result.get("sampleSizes")),
            "exclusions": copy.deepcopy(result.get("exclusions")),
            "emptyCells": copy.deepcopy(result.get("emptyCells")),
            "inputDigest": result.get("inputDigest"),
            "resultVersion": result.get("resultVersion"),
            "engine": copy.deepcopy(result.get("engine")),
            "precision": copy.deepcopy(result.get("precision")),
        }

    def _sync_graph(self):
        cols = self._columns()
        # Keep only existing columns in the graph but let missing columns surface via digest if needed.
        existing = [c for c in cols if self.table.column(c) is not None]
        try:
            digest = self._input_digest(cols)
        except Exception:
            digest = None
        rv = self.result.get("resultVersion") if self.result else None
        if self.result and rv is None:
            rv = self.document_version
        self.graph.sync_from_table(self.table, existing, self.document_version, digest,
                                   result_version=rv,
                                   result_fields=self._graph_fields(self.result))
        return self.graph.to_public()

    def _validate_parameters(self, params):
        if not isinstance(params, dict):
            return None, self._err("invalid_request", "parameters must be an object",
                                   reason="invalid_parameters")
        p = {"equal_variance": params.get("equal_variance", True),
             "alternative": params.get("alternative", "two-sided"),
             "alpha": params.get("alpha", 0.05)}
        if not isinstance(p["equal_variance"], bool):
            return None, self._err("invalid_request", "equal_variance must be boolean",
                                   reason="invalid_equal_variance")
        if p["alternative"] == "two_sided":
            p["alternative"] = "two-sided"
        if p["alternative"] != "two-sided":
            return None, self._err("unsupported_operation",
                                   f"alternative {p['alternative']!r} is not supported",
                                   reason="unsupported_alternative",
                                   details={"alternative": p["alternative"]})
        if isinstance(p["alpha"], bool) or not isinstance(p["alpha"], (int, float)):
            return None, self._err("validation_failed", "alpha must be a number in (0,1)",
                                   reason="invalid_alpha")
        p["alpha"] = float(p["alpha"])
        if not (0.0 < p["alpha"] < 1.0):
            return None, self._err("validation_failed", "alpha must be in (0,1)",
                                   reason="invalid_alpha")
        p["confidenceLevel"] = round(1.0 - p["alpha"], 12)
        return p, None

    # ---------------- table mutations / history ----------------
    def _perform_change(self, description, mutate):
        before = self.table.snapshot()
        try:
            extra = mutate(self.table)
        except LayoutError as exc:
            return self._layout_error(exc)
        except ValueError as exc:
            return self._err("invalid_command", str(exc), reason="invalid_cell_operation")
        after = self.table.snapshot()
        if before == after:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version,
                      inputDigest=self._input_digest())
        self.undo_stack.append({"before": before, "after": after,
                                "description": description})
        self.redo_stack.clear()
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        analysis_resp = (self._recompute_analysis()
                         if self.analysis_started and self._table_kind() == "column"
                         else None)
        self._sync_graph()
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  inputDigest=self._input_digest(), description=description,
                  changed=extra, analysisStarted=self.analysis_started,
                  analysisStatus=("none" if analysis_resp is None else
                                  ("succeeded" if analysis_resp.get("ok") else "failed")),
                  analysisError=(None if analysis_resp is None or analysis_resp.get("ok")
                                 else copy.deepcopy(analysis_resp)))

    # ---------------- C04 table layouts / paired mapping ----------------
    def create_table(self, kind="column", name=None, table_id=None, groups=None,
                     x_column=None, y_columns=None):
        if not isinstance(kind, str) or kind.strip().lower() not in ("column", "grouped", "xy"):
            return self._err("validation_failed", "table kind must be column, grouped or xy",
                             reason="invalid_table_kind", details={"kind": kind})
        kind = kind.strip().lower()
        if table_id is not None and (not isinstance(table_id, str) or not table_id.strip()):
            return self._err("validation_failed", "table_id must be a non-empty string",
                             reason="invalid_table_id", details={"tableId": table_id})
        if name is not None and (not isinstance(name, str) or not name.strip()):
            return self._err("validation_failed", "table name must be a non-empty string",
                             reason="invalid_table_name", details={"name": name})
        tid = table_id.strip() if isinstance(table_id, str) else self.table.table_id
        tname = name.strip() if isinstance(name, str) else None
        try:
            if kind == "column":
                new_table = ColumnTable(tid, tname or "Column Table")
            elif kind == "grouped":
                new_table = GroupedTable(tid, tname or "Grouped Table", groups=groups)
            else:
                new_table = XYTable(tid, tname or "XY Table", x_column=x_column,
                                    y_columns=y_columns)
        except LayoutError as exc:
            return self._layout_error(exc)
        before = self.table.snapshot()
        after = new_table.snapshot()
        if before == after:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version,
                      tableId=self.table.table_id, tableKind=kind,
                      layout=self._layout_public(), inputDigest=self._input_digest())
        self.undo_stack.append({"before": before, "after": after,
                                "description": "create %s table" % kind})
        self.redo_stack.clear()
        self.version_counter += 1
        self.document_version = "r%d" % self.version_counter
        self.table = new_table
        self.analysis_started = False
        self.result = None
        self.result_error = None
        self._sync_graph()
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  tableId=self.table.table_id, tableKind=kind, name=self.table.name,
                  layout=self._layout_public(),
                  description="create %s table" % kind,
                  changed={"kind": kind, "tableId": self.table.table_id},
                  analysisStarted=False, inputDigest=self._input_digest(),
                  undoDepth=len(self.undo_stack))

    def table_layout(self):
        layout = self._layout_public()
        resp = ok(sessionId=self.session_id)
        resp.update(copy.deepcopy(layout))
        resp["layout"] = layout
        return resp

    def group_subcolumn_map(self):
        layout = self._layout_public()
        kind = layout.get("tableKind", self._table_kind())
        resp = ok(sessionId=self.session_id, tableId=self.table.table_id,
                  tableKind=kind)
        if kind == "grouped":
            for key in ("groups", "groupToSubcolumns", "subcolumnToGroup",
                        "subcolumns", "rows", "columns"):
                resp[key] = copy.deepcopy(layout.get(key))
        elif kind == "xy":
            for key in ("xColumn", "ySeries", "xToY", "rows", "rowPairing",
                        "columns"):
                resp[key] = copy.deepcopy(layout.get(key))
        else:
            resp["columns"] = copy.deepcopy(layout.get("columns"))
            resp["rows"] = copy.deepcopy(layout.get("rows"))
        resp["layout"] = layout
        return resp

    def xy_mapping(self):
        return self.table_layout()

    # ---- grouped layout cell APIs ----
    def _require_grouped(self):
        if not isinstance(self.table, GroupedTable):
            return self._err("invalid_command",
                             "grouped table layout is required for subcolumn operations",
                             reason="grouped_table_required",
                             details={"tableKind": self._table_kind()})
        return None

    def set_subcolumn_value(self, group_id, subcolumn_id, row, value, value_type=None):
        err = self._require_grouped()
        if err is not None:
            return err

        def mutate(table):
            table.set_subcolumn_value(group_id, subcolumn_id, row, value, value_type)
            return {"state": table.subcolumn_cell_state(group_id, subcolumn_id, row)}
        return self._perform_change("set subcolumn value", mutate)

    def set_subcolumn_text(self, group_id, subcolumn_id, row, text):
        return self.set_subcolumn_value(group_id, subcolumn_id, row, text, "text")

    def exclude_subcolumn_cell(self, group_id, subcolumn_id, row):
        err = self._require_grouped()
        if err is not None:
            return err

        def mutate(table):
            table.exclude_subcolumn_cell(group_id, subcolumn_id, row)
            return {"state": table.subcolumn_cell_state(group_id, subcolumn_id, row)}
        return self._perform_change("exclude subcolumn cell", mutate)

    def include_subcolumn_cell(self, group_id, subcolumn_id, row):
        err = self._require_grouped()
        if err is not None:
            return err

        def mutate(table):
            table.include_subcolumn_cell(group_id, subcolumn_id, row)
            return {"state": table.subcolumn_cell_state(group_id, subcolumn_id, row)}
        return self._perform_change("include subcolumn cell", mutate)

    def clear_subcolumn_cell(self, group_id, subcolumn_id, row):
        err = self._require_grouped()
        if err is not None:
            return err

        def mutate(table):
            table.clear_subcolumn_cell(group_id, subcolumn_id, row)
            return {"state": table.subcolumn_cell_state(group_id, subcolumn_id, row)}
        return self._perform_change("clear subcolumn cell", mutate)

    def subcolumn_cell_state(self, group_id, subcolumn_id, row):
        err = self._require_grouped()
        if err is not None:
            return err
        try:
            state = self.table.subcolumn_cell_state(group_id, subcolumn_id, row)
            value = self.table.subcolumn_cell_value(group_id, subcolumn_id, row)
        except LayoutError as exc:
            return self._layout_error(exc)
        return ok(sessionId=self.session_id, tableId=self.table.table_id,
                  tableKind="grouped", groupId=group_id, subcolumnId=subcolumn_id,
                  row=row, state=state, value=value)

    def subcolumn_cell_value(self, group_id, subcolumn_id, row):
        err = self._require_grouped()
        if err is not None:
            return err
        try:
            return ok(sessionId=self.session_id, tableId=self.table.table_id,
                      tableKind="grouped", groupId=group_id,
                      subcolumnId=subcolumn_id, row=row,
                      value=self.table.subcolumn_cell_value(group_id, subcolumn_id, row))
        except LayoutError as exc:
            return self._layout_error(exc)

    # ---- XY layout cell APIs ----
    def _require_xy(self):
        if not isinstance(self.table, XYTable):
            return self._err("invalid_command",
                             "XY table layout is required for XY operations",
                             reason="xy_table_required",
                             details={"tableKind": self._table_kind()})
        return None

    def set_x_value(self, row, value, value_type=None):
        err = self._require_xy()
        if err is not None:
            return err

        def mutate(table):
            table.set_x_value(row, value, value_type)
            return {"state": table.xy_cell_state(table.x_column["columnId"], row)}
        return self._perform_change("set X value", mutate)

    def set_y_value(self, series_id, row, value, value_type=None):
        err = self._require_xy()
        if err is not None:
            return err

        def mutate(table):
            table.set_y_value(series_id, row, value, value_type)
            return {"state": table.xy_cell_state(series_id, row)}
        return self._perform_change("set Y value", mutate)

    def set_xy_value(self, column_id, row, value, value_type=None):
        err = self._require_xy()
        if err is not None:
            return err

        def mutate(table):
            table.set_xy_value(column_id, row, value, value_type)
            return {"state": table.xy_cell_state(column_id, row)}
        return self._perform_change("set XY value", mutate)

    def exclude_xy_cell(self, column_id, row):
        err = self._require_xy()
        if err is not None:
            return err

        def mutate(table):
            table.exclude_xy_cell(column_id, row)
            return {"state": table.xy_cell_state(column_id, row)}
        return self._perform_change("exclude XY cell", mutate)

    def include_xy_cell(self, column_id, row):
        err = self._require_xy()
        if err is not None:
            return err

        def mutate(table):
            table.include_xy_cell(column_id, row)
            return {"state": table.xy_cell_state(column_id, row)}
        return self._perform_change("include XY cell", mutate)

    def clear_xy_cell(self, column_id, row):
        err = self._require_xy()
        if err is not None:
            return err

        def mutate(table):
            table.clear_xy_cell(column_id, row)
            return {"state": table.xy_cell_state(column_id, row)}
        return self._perform_change("clear XY cell", mutate)

    def xy_cell_state(self, column_id, row):
        err = self._require_xy()
        if err is not None:
            return err
        try:
            state = self.table.xy_cell_state(column_id, row)
            value = self.table.xy_cell_value(column_id, row)
        except LayoutError as exc:
            return self._layout_error(exc)
        return ok(sessionId=self.session_id, tableId=self.table.table_id,
                  tableKind="xy", columnId=column_id, row=row,
                  state=state, value=value)

    def xy_cell_value(self, column_id, row):
        err = self._require_xy()
        if err is not None:
            return err
        try:
            return ok(sessionId=self.session_id, tableId=self.table.table_id,
                      tableKind="xy", columnId=column_id, row=row,
                      value=self.table.xy_cell_value(column_id, row))
        except LayoutError as exc:
            return self._layout_error(exc)

    # ---- paired mapping validation gate ----
    def validate_paired_mapping(self, pairing=None):
        kind = self._table_kind()
        try:
            if kind == "grouped":
                validated = validate_grouped_pairing(self.table, pairing)
            elif kind == "xy":
                validated = validate_xy_pairing(self.table, pairing)
            else:
                return self._err("validation_failed",
                                 "paired mapping validation requires a grouped or XY table",
                                 reason="paired_table_kind_unsupported",
                                 details={"tableKind": kind})
        except LayoutError as exc:
            return self._layout_error(exc)
        layout = self._layout_public()
        return ok(sessionId=self.session_id, tableId=self.table.table_id,
                  tableKind=kind, paired=True, pairing=validated,
                  mapping=layout, layout=layout,
                  pairedStatisticsSupported=False, engineCalled=False)

    # ---------------- C06 figure layout / error bars / significance / SVG ----------------
    def create_figure(self, panels, width=960.0, height=520.0, title="Figure",
                      rows=None, cols=None, margin=16.0, gap=12.0, figure_id=None):
        try:
            old = copy.deepcopy(self.figure)
            rev = (int(old.get("revision", 1)) + 1) if isinstance(old, dict) else 1
            fid = figure_id
            if fid is None and isinstance(old, dict):
                fid = old.get("figureId")
            new_record = build_figure(
                panels=panels, table=self.table, context=self._figure_context(),
                width=width, height=height, title=title, rows=rows, cols=cols,
                margin=margin, gap=gap, figure_id=fid, revision=rev)
        except FigureError as exc:
            return self._figure_error(exc)
        if old == new_record:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version,
                      figureId=new_record.get("figureId"),
                      figureRevision=new_record.get("figureRevision"),
                      figure=copy.deepcopy(new_record),
                      layout=self._figure_summary(new_record))
        self.undo_stack.append({"kind": "figure", "before": old,
                                "after": copy.deepcopy(new_record),
                                "description": "create figure"})
        self.redo_stack.clear()
        self.figure = new_record
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  figureId=self.figure["figureId"],
                  figureRevision=self.figure["figureRevision"],
                  figure=copy.deepcopy(self.figure),
                  layout=self._figure_summary(self.figure),
                  description="create figure",
                  changed={"figureId": self.figure["figureId"],
                           "revision": self.figure["revision"]},
                  undoDepth=len(self.undo_stack))

    def figure_public(self):
        if self.figure is None:
            return self._err("not_found", "figure has not been created",
                             reason="no_figure")
        return ok(sessionId=self.session_id,
                  figureId=self.figure.get("figureId"),
                  figureRevision=self.figure.get("figureRevision"),
                  documentVersion=self.document_version,
                  figure=copy.deepcopy(self.figure),
                  layout=self._figure_summary(self.figure))

    def export_figure_svg(self, width=None):
        if self.figure is None:
            return self._err("not_found", "figure has not been created",
                             reason="no_figure")
        try:
            rendered = figure_export_svg(self.figure, width=width)
        except FigureError as exc:
            return self._figure_error(exc)
        return ok(sessionId=self.session_id,
                  figureId=self.figure.get("figureId"),
                  figureRevision=self.figure.get("figureRevision"),
                  documentVersion=self.document_version,
                  width=rendered["width"], height=rendered["height"],
                  viewBox=rendered["viewBox"], scale=rendered["scale"],
                  svg=rendered["svg"], svgSha256=rendered["svgSha256"])

    def render_figure_svg(self, width=None):
        return self.export_figure_svg(width=width)

    def _commit_figure_change(self, description, new_record, changed):
        old = copy.deepcopy(self.figure)
        new_record = self._bump_figure_revision(copy.deepcopy(new_record), old)
        if old == new_record:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version,
                      figureId=old.get("figureId"),
                      figureRevision=old.get("figureRevision"),
                      figure=copy.deepcopy(old),
                      layout=self._figure_summary(old))
        self.undo_stack.append({"kind": "figure", "before": old,
                                "after": copy.deepcopy(new_record),
                                "description": description})
        self.redo_stack.clear()
        self.figure = new_record
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  figureId=self.figure["figureId"],
                  figureRevision=self.figure["figureRevision"],
                  figure=copy.deepcopy(self.figure),
                  layout=self._figure_summary(self.figure),
                  description=description, changed=changed,
                  undoDepth=len(self.undo_stack))

    def set_figure_title(self, title):
        if self.figure is None:
            return self._err("not_found", "figure has not been created",
                             reason="no_figure")
        try:
            new_record = figure_update_title(self.figure, title)
        except FigureError as exc:
            return self._figure_error(exc)
        return self._commit_figure_change("set figure title", new_record,
                                          {"title": new_record.get("title")})

    def set_panel_error_bars(self, panel_id, error_bars):
        if self.figure is None:
            return self._err("not_found", "figure has not been created",
                             reason="no_figure")
        try:
            new_record = figure_update_error_bars(self.figure, panel_id, error_bars)
        except FigureError as exc:
            return self._figure_error(exc)
        return self._commit_figure_change("set panel error bars", new_record,
                                          {"panelId": panel_id,
                                           "errorBars": copy.deepcopy(error_bars)})

    def set_panel_errorbars(self, panel_id, error_bars):
        return self.set_panel_error_bars(panel_id, error_bars)

    def set_panel_significance(self, panel_id, significance):
        if self.figure is None:
            return self._err("not_found", "figure has not been created",
                             reason="no_figure")
        try:
            new_record = figure_update_significance(self.figure, panel_id, significance)
        except FigureError as exc:
            return self._figure_error(exc)
        return self._commit_figure_change("set panel significance", new_record,
                                          {"panelId": panel_id,
                                           "significance": copy.deepcopy(significance)})

    # ---------------- C05 ANOVA / multiple comparisons (read-only) ----------------
    def _grouped_anova_input(self):
        if not isinstance(self.table, GroupedTable):
            return None, self._err(
                "unsupported_operation",
                "one-way ANOVA from a session table requires a grouped table",
                reason="unsupported_table_kind_for_anova",
                details={"tableKind": self._table_kind(),
                         "supportedTableKinds": ["grouped"]})
        rows = sorted(self.table.rows)
        groups = []
        metadata = {}
        for group in self.table.groups:
            usable = []
            counts = {"rawCellCount": 0, "usableValues": 0, "excludedCells": 0,
                      "emptyCells": 0, "nonNumericValues": 0, "nonFiniteValues": 0}
            for sub in group["subcolumns"]:
                sid = sub["subcolumnId"]
                for row in rows:
                    counts["rawCellCount"] += 1
                    state = self.table.cell_state(sid, row)
                    if state == "empty":
                        counts["emptyCells"] += 1
                        continue
                    if state == "excluded":
                        counts["excludedCells"] += 1
                        continue
                    value = self.table.cell_value(sid, row)
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        counts["nonNumericValues"] += 1
                        continue
                    if not math.isfinite(float(value)):
                        counts["nonFiniteValues"] += 1
                        continue
                    usable.append(float(value))
                    counts["usableValues"] += 1
            groups.append({"groupId": group["groupId"], "name": group["name"],
                           "values": usable})
            metadata[group["groupId"]] = counts
        source = {
            "kind": "grouped_table",
            "tableId": self.table.table_id,
            "tableName": self.table.name,
            "tableKind": "grouped",
            "rowCount": len(rows),
            "groupCount": len(self.table.groups),
            "tableSnapshotDigest": "sha256:" + sha256_hex(
                canonical_json(self.table.snapshot())),
        }
        return {"groups": groups, "source": source, "groupMetadata": metadata}, None

    def _attach_anova_session(self, response):
        if isinstance(response, dict) and response.get("ok"):
            response["sessionId"] = self.session_id
            response["documentVersion"] = self.document_version
            response["tableId"] = self.table.table_id
            response["tableKind"] = self._table_kind()
        return response

    def run_one_way_anova(self, groups=None):
        if groups is None:
            extracted, err = self._grouped_anova_input()
            if err is not None:
                return err
            response = anova_one_way_anova(
                extracted["groups"], source=extracted["source"],
                group_metadata=extracted["groupMetadata"])
        else:
            response = anova_one_way_anova(groups, source={"kind": "explicit"})
        return self._attach_anova_session(response)

    def run_two_way_anova(self, design=None):
        return self._attach_anova_session(anova_two_way_anova(design))

    def run_multiple_comparisons(self, groups=None, method="holm", alpha=0.05,
                                 pairs=None, correction_method=None):
        if groups is None:
            extracted, err = self._grouped_anova_input()
            if err is not None:
                return err
            one_way = anova_one_way_anova(
                extracted["groups"], source=extracted["source"],
                group_metadata=extracted["groupMetadata"])
        else:
            one_way = anova_one_way_anova(groups, source={"kind": "explicit"})
        if not one_way.get("ok"):
            return one_way
        response = anova_compare_means(
            one_way["result"], method=method, alpha=alpha, pairs=pairs,
            correction_method=correction_method)
        return self._attach_anova_session(response)

    def compare_means(self, groups=None, method="holm", alpha=0.05, pairs=None,
                      correction_method=None):
        return self.run_multiple_comparisons(
            groups=groups, method=method, alpha=alpha, pairs=pairs,
            correction_method=correction_method)

    def paste_columns(self, text, column_ids=("B", "C"), column_names=None, start_row=2):
        return self._perform_change(
            "paste two columns",
            lambda table: {"pasted": table.paste_columns(
                text, column_ids=column_ids, column_names=column_names, start_row=start_row)})

    def set_cell(self, column_id, row, text):
        def mutate(table):
            table.set_cell_value(column_id, row, text)
            return {"state": table.cell_state(column_id, row)}
        return self._perform_change(f"set {column_id}{row}", mutate)

    def set_cell_value(self, column_id, row, value, value_type=None):
        def mutate(table):
            table.set_cell_value(column_id, row, value, value_type)
            return {"state": table.cell_state(column_id, row)}
        return self._perform_change(f"set value {column_id}{row}", mutate)

    def set_cell_text(self, column_id, row, text):
        return self.set_cell_value(column_id, row, text, "text")

    def clear_cell(self, column_id, row):
        return self._perform_change(
            f"clear {column_id}{row}",
            lambda table: {"previous": table.clear_cell(column_id, row),
                           "state": table.cell_state(column_id, row)})

    def exclude_cell(self, column_id, row):
        return self._perform_change(
            f"exclude {column_id}{row}",
            lambda table: {"excluded": table.exclude_cell(column_id, row),
                           "state": table.cell_state(column_id, row)})

    def include_cell(self, column_id, row):
        return self._perform_change(
            f"include {column_id}{row}",
            lambda table: {"included": table.include_cell(column_id, row),
                           "state": table.cell_state(column_id, row)})

    def cell_state(self, column_id, row):
        return self.table.cell_state(column_id, row)

    def cell_value(self, column_id, row):
        return self.table.cell_value(column_id, row)

    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty",
                             reason="empty_undo_stack")
        entry = self.undo_stack.pop()
        if entry.get("kind") == "figure":
            self.figure = copy.deepcopy(entry["before"])
            self.redo_stack.append(entry)
            fig = self.figure if isinstance(self.figure, dict) else None
            return ok(sessionId=self.session_id, undone=True,
                      description=entry.get("description", "figure change"),
                      documentVersion=self.document_version,
                      inputDigest=self._input_digest(), figureUndone=True,
                      figureId=(fig.get("figureId") if fig else None),
                      figureRevision=(fig.get("figureRevision") if fig else None),
                      figure=copy.deepcopy(fig), analysisStatus="none")
        self.table = table_from_snapshot(entry["before"])
        self.redo_stack.append(entry)
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        analysis_resp = (self._recompute_analysis()
                         if self.analysis_started and self._table_kind() == "column"
                         else None)
        self._sync_graph()
        return ok(sessionId=self.session_id, undone=True, description=entry["description"],
                  documentVersion=self.document_version, inputDigest=self._input_digest(),
                  analysisStatus=("none" if analysis_resp is None else
                                  ("succeeded" if analysis_resp.get("ok") else "failed")))

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty",
                             reason="empty_redo_stack")
        entry = self.redo_stack.pop()
        if entry.get("kind") == "figure":
            self.figure = copy.deepcopy(entry["after"])
            self.undo_stack.append(entry)
            fig = self.figure if isinstance(self.figure, dict) else None
            return ok(sessionId=self.session_id, redone=True,
                      description=entry.get("description", "figure change"),
                      documentVersion=self.document_version,
                      inputDigest=self._input_digest(), figureRedone=True,
                      figureId=(fig.get("figureId") if fig else None),
                      figureRevision=(fig.get("figureRevision") if fig else None),
                      figure=copy.deepcopy(fig), analysisStatus="none")
        self.table = table_from_snapshot(entry["after"])
        self.undo_stack.append(entry)
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        analysis_resp = (self._recompute_analysis()
                         if self.analysis_started and self._table_kind() == "column"
                         else None)
        self._sync_graph()
        return ok(sessionId=self.session_id, redone=True, description=entry["description"],
                  documentVersion=self.document_version, inputDigest=self._input_digest(),
                  analysisStatus=("none" if analysis_resp is None else
                                  ("succeeded" if analysis_resp.get("ok") else "failed")))

    # ---------------- analysis ----------------
    def _recompute_analysis(self):
        if self._table_kind() != "column":
            self.result = None
            self.result_error = self._err(
                "unsupported_operation",
                "analysis recompute is only available for column tables",
                reason="unsupported_table_kind_for_analysis",
                details={"tableKind": self._table_kind()})
            self._sync_graph()
            return self.result_error
        if self.stats_engine is None:
            self.result = None
            self.result_error = self._err("invalid_request", "no stats engine attached",
                                          reason="no_stats_engine")
            self._sync_graph()
            return self.result_error
        cols = self._columns()
        try:
            snapshot = self.table.input_snapshot(cols)
        except ValueError as exc:
            self.result = None
            self.result_error = self._err("invalid_request", str(exc),
                                          reason="invalid_analysis_columns")
            self._sync_graph()
            return self.result_error
        digest = "sha256:" + sha256_hex(canonical_json(snapshot))
        self.run_counter += 1
        request = {
            "contractVersion": CONTRACT_VERSION,
            "requestId": f"{self.session_id}-req-{self.run_counter:04d}",
            "sessionId": self.session_id,
            "runId": f"run-prism-{self.run_counter:04d}",
            "method": METHOD,
            "params": copy.deepcopy(self.parameters),
            "input_snapshot": snapshot,
        }
        response = self.stats_engine.analyze(request)
        if not isinstance(response, dict):
            response = self._err("internal_error", "stats engine returned non-object",
                                 reason="invalid_engine_response")
        if response.get("ok"):
            if response.get("inputDigest") != digest:
                err = self._err("validation_failed",
                                "stats result inputDigest does not match editor input snapshot",
                                reason="input_digest_mismatch",
                                details={"editorDigest": digest,
                                         "engineDigest": response.get("inputDigest")})
                self.result = None
                self.result_error = err
                self._sync_graph()
                return err
            decorated = copy.deepcopy(response)
            decorated["documentVersion"] = self.document_version
            decorated["resultVersion"] = self.document_version
            decorated["inputDigest"] = digest
            self.result = decorated
            self.result_error = None
            if decorated.get("event"):
                self.events.append(copy.deepcopy(decorated["event"]))
            self._sync_graph()
            return copy.deepcopy(decorated)
        self.result = None
        err = copy.deepcopy(response)
        err["documentVersion"] = self.document_version
        err["inputDigest"] = digest
        self.result_error = err
        self._sync_graph()
        return copy.deepcopy(err)

    def run_analysis(self, equal_variance=None, alternative=None, alpha=None,
                     parameters=None, pairing=None):
        if pairing is not None:
            checked = self.validate_paired_mapping(pairing)
            if not checked.get("ok"):
                return checked
            return self._err(
                "unsupported_operation",
                "paired statistics are not implemented in headless C04; alignment was validated only",
                reason="paired_statistics_unverified",
                details={"tableId": self.table.table_id,
                         "tableKind": self._table_kind(),
                         "pairing": copy.deepcopy(checked.get("pairing"))})
        if self._table_kind() != "column":
            return self._err(
                "unsupported_operation",
                "independent two-sample t-test is only available for column tables",
                reason="unsupported_table_kind_for_ttest",
                details={"tableKind": self._table_kind()})
        candidate = dict(self.parameters)
        if parameters is not None:
            if not isinstance(parameters, dict):
                return self._err("invalid_request", "parameters must be an object",
                                 reason="invalid_parameters")
            for key in ("equal_variance", "alternative", "alpha"):
                if key in parameters:
                    candidate[key] = parameters[key]
        if equal_variance is not None:
            candidate["equal_variance"] = equal_variance
        if alternative is not None:
            candidate["alternative"] = alternative
        if alpha is not None:
            candidate["alpha"] = alpha
        validated, err = self._validate_parameters(candidate)
        if err is not None:
            return err
        self.parameters = {k: validated[k] for k in ("equal_variance", "alternative", "alpha")}
        self.analysis_started = True
        self._sync_graph()
        return self._recompute_analysis()

    def analyze(self, **kwargs):
        return self.run_analysis(**kwargs)

    # ---------------- graph / structured output ----------------
    def set_series_style(self, series_id, **patch):
        return self.graph.set_style(series_id, **patch)

    def set_series_point_shape(self, series_id, point_shape):
        return self.graph.set_style(series_id, pointShape=point_shape)

    def graph_public(self):
        return self.graph.to_public()

    def render_svg(self):
        return self.graph.render_svg()

    def result_public(self):
        if self.result is None:
            if self.result_error is not None:
                return copy.deepcopy(self.result_error)
            return self._err("not_found", "analysis has not been run",
                             reason="not_analyzed")
        r = self.result
        values = r.get("values") or {}
        source = {"tableId": self.table.table_id,
                  "columns": self._columns(),
                  "inputDigest": r.get("inputDigest"),
                  "documentVersion": self.document_version,
                  "resultVersion": r.get("resultVersion")}
        fields = []
        for name in ("t", "df", "pValue", "ciLow", "ciHigh", "mean1", "mean2", "difference"):
            if name in values:
                fields.append({"field": name, "value": values[name], "kind": "number",
                               "unit": None, "source": copy.deepcopy(source)})
        return {
            "schema": "prism.result.v1",
            "ok": True,
            "sessionId": self.session_id,
            "method": r.get("method"),
            "methodLabel": r.get("methodLabel"),
            "parameters": copy.deepcopy(r.get("parameters")),
            "engine": copy.deepcopy(r.get("engine")),
            "precision": copy.deepcopy(r.get("precision")),
            "groups": copy.deepcopy(r.get("groups")),
            "sampleSizes": copy.deepcopy(r.get("sampleSizes")),
            "values": copy.deepcopy(values),
            "fields": fields,
            "exclusions": copy.deepcopy(r.get("exclusions", [])),
            "emptyCells": copy.deepcopy(r.get("emptyCells", [])),
            "inputDigest": r.get("inputDigest"),
            "documentVersion": self.document_version,
            "resultVersion": r.get("resultVersion"),
            "source": copy.deepcopy(source),
            "diagnostics": copy.deepcopy(r.get("diagnostics", [])),
        }

    def document_field(self, field, precision=10):
        result = self.result_public()
        if not result.get("ok"):
            return result
        for item in result["fields"]:
            if item["field"] == field:
                value = item["value"]
                try:
                    display = format(float(value), ".%dg" % int(precision))
                except (TypeError, ValueError):
                    display = str(value)
                return {"field": field, "value": value, "display": display,
                        "kind": item["kind"], "unit": None,
                        "source": copy.deepcopy(item["source"])}
        return self._err("not_found", f"result field {field!r} not found",
                         reason="field_not_found", details={"field": field})

    def freeze_result(self, label="frozen"):
        if self.result is None:
            return self._err("invalid_command", "no current analysis result to freeze",
                             reason="no_result")
        self.frozen_counter += 1
        entry = {"label": label or f"frozen-{self.frozen_counter}",
                 "documentVersion": self.document_version,
                 "resultVersion": self.result.get("resultVersion"),
                 "inputDigest": self.result.get("inputDigest"),
                 "result": copy.deepcopy(self.result_public()),
                 "graph": copy.deepcopy(self.graph_public())}
        self.frozen.append(entry)
        return ok(sessionId=self.session_id, frozen=copy.deepcopy(entry),
                  count=len(self.frozen))

    def get_frozen(self, index=0):
        if index < 0 or index >= len(self.frozen):
            return self._err("not_found", "frozen result not found", reason="not_found")
        return ok(frozen=copy.deepcopy(self.frozen[index]), count=len(self.frozen))

    # ---------------- snapshots / reopen ----------------
    def to_snapshot(self):
        snap = {
            "schema": SESSION_SCHEMA,
            "sessionId": self.session_id,
            "table": self.table.snapshot(),
            "analysisColumns": self._columns(),
            "parameters": copy.deepcopy(self.parameters),
            "analysisStarted": self.analysis_started,
            "graph": {"graphId": self.graph.graph_id, "title": self.graph.title,
                      "styles": self.graph.styles_snapshot()},
            "documentVersion": self.document_version,
            "versionCounter": self.version_counter,
            "runCounter": self.run_counter,
            "result": copy.deepcopy(self.result),
            "resultError": copy.deepcopy(self.result_error),
            "frozen": copy.deepcopy(self.frozen),
        }
        if self.figure is not None:
            snap["figure"] = copy.deepcopy(self.figure)
        return snap

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, data, stats_engine=None, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != SESSION_SCHEMA:
            raise ValueError("invalid prism session snapshot schema")
        table = table_from_snapshot(data.get("table") or {})
        sess = cls(session_id=session_id or data.get("sessionId") or "prism-session",
                   table=table, stats_engine=stats_engine,
                   analysis_columns=data.get("analysisColumns"),
                   parameters=data.get("parameters"),
                   graph_id=(data.get("graph") or {}).get("graphId", "graph-s1"),
                   graph_title=(data.get("graph") or {}).get("title", "S1 Graph"))
        sess.document_version = data.get("documentVersion", "r1")
        sess.version_counter = int(data.get("versionCounter", 1))
        sess.run_counter = int(data.get("runCounter", 0))
        sess.analysis_started = bool(data.get("analysisStarted", False))
        sess.frozen = copy.deepcopy(data.get("frozen", []))
        sess.frozen_counter = len(sess.frozen)
        if data.get("figure") is not None:
            try:
                sess.figure = validate_figure_record(data.get("figure"))
            except Exception as exc:
                raise ValueError("invalid prism figure snapshot: %s" % exc)
        sess.graph.restore_styles((data.get("graph") or {}).get("styles") or {})
        if sess.analysis_started and stats_engine is not None and sess._table_kind() == "column":
            sess._recompute_analysis()
        elif data.get("result"):
            sess.result = copy.deepcopy(data["result"])
            sess.result_error = None
            sess._sync_graph()
        elif data.get("resultError"):
            sess.result_error = copy.deepcopy(data["resultError"])
            sess._sync_graph()
        else:
            sess._sync_graph()
        return sess

    # ---------------- STORE-01 hooks ----------------
    @classmethod
    def open_from_store(cls, store, asset_id, session_id=None, stats_engine=None,
                        title=None):
        opened = store.open_session(asset_id, read_only=False, title=title)
        if not opened.get("ok"):
            raise PrismStoreError(opened)
        try:
            snap = json.loads(opened["draftText"])
            sess = cls.from_snapshot(snap, stats_engine=stats_engine, session_id=session_id)
        except Exception as exc:
            raise PrismStoreError(error_response(
                "validation_failed", f"stored prism content is invalid: {exc}",
                reason="invalid_stored_prism"))
        sess.store = store
        sess.store_session_id = opened["sessionId"]
        sess.store_base_rev = opened["baseRev"]
        sess.store_asset_id = asset_id
        sess._last_persisted_text = opened["draftText"]
        return sess

    @classmethod
    def resume_from_store(cls, store, store_session_id, stats_engine=None, session_id=None):
        info = store.session_info(store_session_id)
        if not info.get("ok"):
            raise PrismStoreError(info)
        if info.get("disposed"):
            raise PrismStoreError(error_response("session_disposed",
                                                 "stored prism session is disposed",
                                                 reason="session_disposed",
                                                 actions=("reconnect",)))
        try:
            snap = json.loads(info["draftText"])
            sess = cls.from_snapshot(snap, stats_engine=stats_engine, session_id=session_id)
        except Exception as exc:
            raise PrismStoreError(error_response(
                "validation_failed", f"stored prism draft is invalid: {exc}",
                reason="invalid_stored_prism"))
        sess.store = store
        sess.store_session_id = store_session_id
        sess.store_base_rev = info["baseRev"]
        sess.store_asset_id = info.get("assetId")
        sess._last_persisted_text = info["draftText"]
        return sess

    def persist_draft(self, command_id=None, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "prism session is not attached to a store",
                             reason="no_store")
        text = self.snapshot_json()
        cmd = command_id or f"prism-draft-{len(self.undo_stack)}-{self.version_counter}"
        res = self.store.apply_edit(self.store_session_id, self.store_base_rev, cmd,
                                    {"op": "setText", "text": text}, actor=actor)
        if res.get("ok"):
            self._last_persisted_text = text
            self.store_last_draft = res
        return res

    def commit_to_store(self, idempotency_key, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "prism session is not attached to a store",
                             reason="no_store")
        text = self.snapshot_json()
        cached = self._commit_receipts.get(idempotency_key)
        if cached is not None:
            if cached["text"] != text:
                return self._err("idempotency_conflict",
                                 "idempotencyKey reused with different prism content",
                                 reason="idempotency_conflict")
            replay = copy.deepcopy(cached["receipt"])
            replay["idempotentReplay"] = True
            return replay
        if text != self._last_persisted_text:
            draft = self.persist_draft(
                command_id=f"prism-draft-before-{idempotency_key}-{self.version_counter}",
                actor=actor)
            if not draft.get("ok"):
                return draft
        receipt = self.store.commit_session(self.store_session_id, self.store_base_rev,
                                            idempotency_key, actor=actor)
        if receipt.get("ok"):
            self.store_base_rev = receipt["committedRevision"]
            self.store_last_commit = receipt
            self._last_persisted_text = text
            self._commit_receipts[idempotency_key] = {"text": text,
                                                      "receipt": copy.deepcopy(receipt)}
        return receipt
