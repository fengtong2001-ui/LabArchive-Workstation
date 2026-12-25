"""S1 synthetic artifact builders and XLSX/DOCX structure/part validators.

All builders are pure in-memory; callers explicitly write returned bytes to their own
fresh temporary workspace.  Validation checks ZIP parts, XML text markers and adapters
without claiming external Word/WPS/Excel reopen.
"""
from __future__ import annotations

import hashlib
import io
import zipfile

from adapters.doc_formats import capabilities as doc_capabilities
from adapters.doc_formats import open_bytes as open_doc_bytes
from adapters.doc_formats import serialize_snapshot as serialize_docx
from adapters.grid_formats import open_bytes as open_grid_bytes
from adapters.grid_formats import serialize_snapshot as serialize_xlsx
from editors.document import DocumentSession, png_info
from editors.grid import GridSession
from editors.prism import ColumnTable, PrismSession
from workers.stats import StatsEngine


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_workbook_session(values_b=(1, 2, 3), values_c=(4, 5, 6),
                           display_name="G1.xlsx", asset_id="asset:seed:grid",
                           session_id="seed-grid", sheet_name="Raw",
                           row_labels=None) -> GridSession:
    sess = GridSession("seed", asset_id=asset_id, display_name=display_name,
                       session_id=session_id, sheet_name=sheet_name)
    labels = ["组别", "B", "C"]
    for col, label in zip(("A1", "B1", "C1"), labels):
        res = sess.set_cell_value(col, label, "text")
        if not res.get("ok"):
            raise ValueError("failed to seed workbook header: " + str(res))
    for offset, (bval, cval) in enumerate(zip(values_b, values_c)):
        row = 2 + offset
        for col, val in (("B", bval), ("C", cval)):
            res = sess.set_cell_value("%s%d" % (col, row), val, "number")
            if not res.get("ok"):
                raise ValueError("failed to seed workbook cell: " + str(res))
    return sess


def build_prism_session(values_b=(1, 2, 3), values_c=(4, 5, 6),
                        session_id="seed-prism", table_id="table-s1") -> PrismSession:
    table = ColumnTable(table_id, "S1 Column")
    table.ensure_column("B", "B")
    table.ensure_column("C", "C")
    for offset, (bval, cval) in enumerate(zip(values_b, values_c)):
        row = 2 + offset
        table.set_cell_value("B", row, bval, "number")
        table.set_cell_value("C", row, cval, "number")
    sess = PrismSession(session_id, table=table, stats_engine=StatsEngine(),
                        analysis_columns=["B", "C"])
    res = sess.run_analysis(equal_variance=True, alternative="two-sided", alpha=0.05)
    if not res.get("ok"):
        raise ValueError("failed to run initial S1 analysis: " + str(res))
    frozen = sess.freeze_result("s1-initial")
    if not frozen.get("ok"):
        raise ValueError("failed to freeze initial S1 result: " + str(frozen))
    return sess


def build_distractor_document_session() -> DocumentSession:
    doc = DocumentSession("doc-distractor", document_id="doc-s1-distractor",
                          title="同名干扰报告")
    doc.set_header("干扰样本页眉 · 非 S1 主报告", "Header")
    doc.insert_paragraph("同名干扰报告", "Title", bookmark="distractor-title")
    doc.insert_paragraph("本文件仅用于验证同名文件身份与隔离，不属于主报告。", "Normal")
    return doc


def export_workbook(session: GridSession) -> dict:
    res = serialize_xlsx(session.snapshot(), "xlsx")
    if not res.get("ok"):
        raise ValueError("workbook serialization failed: " + str(res))
    return res


def export_document(session: DocumentSession) -> dict:
    res = serialize_docx(session.export_snapshot(), "docx")
    if not res.get("ok"):
        raise ValueError("document serialization failed: " + str(res))
    return res


def verify_xlsx_export(data: bytes, display_name="G1.xlsx", expected_cells=None) -> dict:
    expected_cells = expected_cells or {}
    adapter = open_grid_bytes(data, "xlsx", display_name)
    cells = {}
    sheet_names = []
    if adapter.get("ok"):
        for sh in adapter.get("snapshot", {}).get("sheets", []):
            sheet_names.append(sh.get("name"))
            if sh.get("name") == "Raw":
                cells = sh.get("cells") or {}
    parts = []
    zip_ok = False
    testzip = None
    workbook_xml = ""
    sheet_xml = ""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            parts = sorted(zf.namelist())
            testzip = zf.testzip()
            zip_ok = testzip is None
            if "xl/workbook.xml" in parts:
                workbook_xml = zf.read("xl/workbook.xml").decode("utf-8", "replace")
            if "xl/worksheets/sheet1.xml" in parts:
                sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, OSError):
        zip_ok = False
    required = ["[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
                "xl/_rels/workbook.xml.rels", "xl/worksheets/sheet1.xml"]
    cell_matches = {}
    cell_details = {}
    for addr, expected in expected_cells.items():
        rec = cells.get(addr)
        actual = rec.get("value") if isinstance(rec, dict) else None
        vtype = rec.get("valueType") if isinstance(rec, dict) else None
        cell_matches[addr] = (actual == expected)
        cell_details[addr] = {"actual": actual, "valueType": vtype,
                              "expected": expected}
    return {
        "sha256": sha256_bytes(data),
        "byteLength": len(data),
        "zipOk": zip_ok,
        "testzip": testzip,
        "parts": parts,
        "requiredPartsPresent": all(p in parts for p in required),
        "missingParts": [p for p in required if p not in parts],
        "adapterOk": bool(adapter.get("ok")),
        "adapterError": None if adapter.get("ok") else adapter.get("error", {}).get("code"),
        "sheetNames": sheet_names,
        "workbookXmlHasRaw": 'name="Raw"' in workbook_xml,
        "sheetXmlHasSheetData": "<sheetData" in sheet_xml,
        "cells": {addr: {"value": d["actual"], "valueType": d["valueType"]}
                  for addr, d in cell_details.items()},
        "cellMatches": cell_matches,
        "allExpectedCellsMatch": all(cell_matches.values()) if cell_matches else True,
    }


def verify_docx_export(data: bytes, expected_texts=(), expected_png_hashes=(),
                       display_name="report.docx") -> dict:
    adapter = open_doc_bytes(data, "docx", display_name)
    parts = []
    zip_ok = False
    testzip = None
    doc_xml = ""
    header_xml = ""
    comments_xml = ""
    rels_xml = ""
    media_hashes = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            parts = sorted(zf.namelist())
            testzip = zf.testzip()
            zip_ok = testzip is None
            mapping = {n: zf.read(n) for n in zf.namelist()}
            doc_xml = mapping.get("word/document.xml", b"").decode("utf-8", "replace")
            header_xml = mapping.get("word/header1.xml", b"").decode("utf-8", "replace")
            comments_xml = mapping.get("word/comments.xml", b"").decode("utf-8", "replace")
            rels_xml = mapping.get("word/_rels/document.xml.rels", b"").decode("utf-8", "replace")
            for name, raw in mapping.items():
                if name.startswith("word/media/") and name.endswith(".png"):
                    info = png_info(raw)
                    media_hashes[name] = {
                        "sha256": info["sha256"], "width": info["width"],
                        "height": info["height"],
                    }
    except (zipfile.BadZipFile, OSError):
        zip_ok = False
    required = ["[Content_Types].xml", "_rels/.rels", "word/document.xml",
                "word/styles.xml", "word/header1.xml", "word/_rels/document.xml.rels"]
    snap = adapter.get("snapshot") or {}
    adapter_paras = [b.get("text", "") for b in snap.get("blocks", []) if b.get("type") == "paragraph"]
    adapter_images = [b for b in snap.get("blocks", []) if b.get("type") == "image"]
    adapter_tables = [b for b in snap.get("blocks", []) if b.get("type") == "table"]
    haystack = doc_xml + "\n" + header_xml + "\n" + comments_xml
    text_checks = {}
    for t in expected_texts:
        if isinstance(t, tuple):
            label, needle = t
        else:
            label, needle = t, t
        text_checks[label] = (needle in haystack)
    actual_media = sorted(v["sha256"] for v in media_hashes.values())
    expected_media = sorted(expected_png_hashes)
    return {
        "sha256": sha256_bytes(data),
        "byteLength": len(data),
        "zipOk": zip_ok,
        "testzip": testzip,
        "parts": parts,
        "requiredPartsPresent": all(p in parts for p in required),
        "missingParts": [p for p in required if p not in parts],
        "mediaCount": len(media_hashes),
        "media": media_hashes,
        "relsHasImageTargets": "media/image1.png" in rels_xml,
        "documentDrawings": doc_xml.count("<w:drawing>"),
        "documentParagraphCount": doc_xml.count("<w:p>") + doc_xml.count("<w:p "),
        "tableRows": doc_xml.count("<w:tr>"),
        "headerHasTitle": "S1 合成报告" in header_xml,
        "commentsAuthors": ("作者" in comments_xml) and ("审稿人" in comments_xml),
        "textChecks": text_checks,
        "allExpectedTexts": all(text_checks.values()) if text_checks else True,
        "mediaHashesMatch": actual_media == expected_media,
        "adapterOk": bool(adapter.get("ok")),
        "adapterError": None if adapter.get("ok") else adapter.get("error", {}).get("code"),
        "adapterParagraphCount": len(adapter_paras),
        "adapterImageCount": len(adapter_images),
        "adapterTableCount": len(adapter_tables),
        "adapterHasParagraphTitle": "实验档案工作站 S1 合成报告" in adapter_paras,
        "adapterHasFrozenText": any("冻结副本" in p for p in adapter_paras),
        "externalWordReopen": doc_capabilities().get("externalWordReopen"),
    }
