#!/usr/bin/env python3
"""REF-01 合成夹具生成程序（确定性、可重建、纯标准库）。

生成内容：
  S1/G1.xlsx                 Raw!B2:B4=1,2,3  Raw!C2:C4=4,5,6（含文本编号、日期、公式、空单元格）
  S1/distractor/G1.xlsx      另一目录同名干扰工作簿（内容不同）
  S1/G1-after-B4-6.xlsx      预期「把 B4 从 3 改为 6」之后的单元格状态参考
  S1/analysis-params-v1.json 分析参数与输入版本记录
  S1/chart-r1.svg/.png       r1 均值图（2 与 5）
  S1/chart-r2.svg/.png       r2 均值图（3 与 5）
  S1/S1-report.docx          含动态字段、冻结字段、动态图与冻结图副本的文档样例
  S1/S1-report-after.docx    预期改数之后的文档状态参考
  S2/images/band-01.png      合成灰阶 WB 条带 01
  S2/images/band-02.png      合成灰阶 WB 条带 02
  S2/distractor/band-01.png  同名干扰图（内容不同）
  S2/roi-defs-v1.json        ROI 与标定定义
  S2/S2-measurements.xlsx    结果表（仅表头）
  S2/S2-measurements-expected.xlsx  两次追加之后的预期表

所有 ZIP 部件使用固定时间戳与固定压缩参数，PNG 不写时间戳块，
因此在任意目录重跑得到逐字节相同的文件。程序只写 --out 指定的目录，
不读取、不修改任何既有文件，不触碰用户实验数据。
"""
import argparse
import hashlib
import json
import struct
import zipfile
import zlib
from datetime import date
from pathlib import Path

FIXED_DT = (1980, 1, 1, 0, 0, 0)
XLSX_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
DOC_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# ---------------------------------------------------------------- 基础工具


def write_zip(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in entries:
            zi = zipfile.ZipInfo(name, date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)


def xml_escape(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def excel_serial(d):
    return (d - date(1899, 12, 30)).days


# ---------------------------------------------------------------- PNG


def png_gray8(width, height, rows):
    """rows: [[int,...], ...] 灰阶 0-255。输出无时间戳块的确定性 PNG。"""
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- XLSX


class Sheet:
    def __init__(self, name):
        self.name = name
        self.cells = {}   # (row, col) -> dict
        self.strings = []

    def s(self, ref, text):
        self.cells[ref] = {"t": "s", "v": text}

    def n(self, ref, value, style=0):
        self.cells[ref] = {"t": "n", "v": value, "s": style}

    def f(self, ref, formula, cached, style=0):
        self.cells[ref] = {"t": "n", "f": formula, "v": cached, "s": style}

    def sheet_xml(self):
        rows = {}
        for ref, c in self.cells.items():
            r = int("".join(ch for ch in ref if ch.isdigit()))
            rows.setdefault(r, []).append((ref, c))
        parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                 f'<worksheet xmlns="{XLSX_NS}"><sheetData>']
        for r in sorted(rows):
            parts.append(f'<row r="{r}">')
            for ref, c in sorted(rows[r], key=lambda x: x[0]):
                s_attr = f' s="{c["s"]}"' if c.get("s") else ""
                if c["t"] == "s":
                    idx = self.strings.index(c["v"])
                    parts.append(f'<c r="{ref}"{s_attr} t="s"><v>{idx}</v></c>')
                elif "f" in c:
                    parts.append(f'<c r="{ref}"{s_attr}><f>{xml_escape(c["f"])}</f>'
                                 f'<v>{c["v"]}</v></c>')
                else:
                    parts.append(f'<c r="{ref}"{s_attr}><v>{c["v"]}</v></c>')
            parts.append("</row>")
        parts.append("</sheetData></worksheet>")
        return "".join(parts).encode("utf-8")


def build_xlsx(sheets):
    shared = []
    for sh in sheets:
        for c in sh.cells.values():
            if c["t"] == "s" and c["v"] not in shared:
                shared.append(c["v"])
    for sh in sheets:
        sh.strings = shared

    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
          '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>']
    for i in range(1, len(sheets) + 1):
        ct.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                  'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
    ct.append("</Types>")

    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 f'<Relationships xmlns="{REL_NS}">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                 "</Relationships>")

    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          f'<workbook xmlns="{XLSX_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
          "<sheets>"]
    for i, sh in enumerate(sheets, 1):
        wb.append(f'<sheet name="{xml_escape(sh.name)}" sheetId="{i}" r:id="rId{i}"/>')
    wb.append("</sheets></workbook>")

    wb_rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
               f'<Relationships xmlns="{REL_NS}">']
    for i in range(1, len(sheets) + 1):
        wb_rels.append(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>')
    n = len(sheets)
    wb_rels.append(f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    wb_rels.append(f'<Relationship Id="rId{n + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>')
    wb_rels.append("</Relationships>")

    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              f'<styleSheet xmlns="{XLSX_NS}">'
              '<numFmts count="0"/>'
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
              '<borders count="1"><border/></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2">'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
              "</cellXfs>"
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
              "</styleSheet>")

    ss = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          f'<sst xmlns="{XLSX_NS}" count="{len(shared)}" uniqueCount="{len(shared)}">']
    for s in shared:
        ss.append(f'<si><t xml:space="preserve">{xml_escape(s)}</t></si>')
    ss.append("</sst>")

    entries = [("[Content_Types].xml", "".join(ct).encode("utf-8")),
               ("_rels/.rels", root_rels.encode("utf-8")),
               ("xl/workbook.xml", "".join(wb).encode("utf-8")),
               ("xl/_rels/workbook.xml.rels", "".join(wb_rels).encode("utf-8")),
               ("xl/styles.xml", styles.encode("utf-8")),
               ("xl/sharedStrings.xml", "".join(ss).encode("utf-8"))]
    for i, sh in enumerate(sheets, 1):
        entries.append((f"xl/worksheets/sheet{i}.xml", sh.sheet_xml()))
    return entries


def g1_sheet(b_vals, c_vals, text_no, date_value):
    sh = Sheet("Raw")
    sh.s("A1", "样本")
    sh.s("B1", "B组")
    sh.s("C1", "C组")
    sh.s("E1", "文本编号")
    sh.s("F1", "日期")
    sh.s("G1", "公式")
    sh.s("H1", "空单元格")
    labels = ["S1", "S2", "S3"]
    for i in range(3):
        r = i + 2
        sh.s(f"A{r}", labels[i])
        sh.n(f"B{r}", b_vals[i])
        sh.n(f"C{r}", c_vals[i])
    sh.s("E2", text_no)                      # 文本编号，禁止转为数字
    sh.n("F2", excel_serial(date_value), 1)  # 日期序列值 + 日期格式
    sh.f("G2", "B4+C4", b_vals[2] + c_vals[2])  # 依赖 B4 的公式与缓存值
    # H2 故意留空：空单元格语义
    return sh


# ---------------------------------------------------------------- DOCX


def docx_entries(body_items, header_text):
    """body_items: [("p", style, text) | ("img", rel_id, filename, png_bytes), ...]"""
    images = [(it[1], it[3], it[2]) for it in body_items if it[0] == "img"]
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Default Extension="png" ContentType="image/png"/>',
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>',
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>',
          '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>',
          "</Types>"]

    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 f'<Relationships xmlns="{REL_NS}">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                 "</Relationships>")

    doc_rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                f'<Relationships xmlns="{REL_NS}">',
                '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
                '<Relationship Id="rIdHeader1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>']
    for rel_id, _png, fname in images:
        doc_rels.append(f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{fname}"/>')
    doc_rels.append("</Relationships>")

    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              f'<w:styles xmlns:w="{DOC_NS}">'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="Caption"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="DynField"><w:name w:val="DynField"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="FrozenField"><w:name w:val="FrozenField"/></w:style>'
              "</w:styles>")

    header = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              f'<w:hdr xmlns:w="{DOC_NS}"><w:p><w:r><w:t xml:space="preserve">'
              f"{xml_escape(header_text)}</w:t></w:r></w:p></w:hdr>")

    body = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            f'<w:document xmlns:w="{DOC_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
            "<w:body>"]
    for item in body_items:
        if item[0] == "p":
            _kind, style, text = item
            body.append(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                        f'<w:r><w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r></w:p>')
        else:
            _kind, rel_id, fname, _png = item
            body.append('<w:p><w:r><w:drawing>'
                        '<wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
                        '<wp:extent cx="1905000" cy="1143000"/>'
                        f'<wp:docPr id="1" name="{xml_escape(fname)}"/>'
                        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                        '<pic:nvPicPr><pic:cNvPr id="0" name=""/><pic:cNvPicPr/></pic:nvPicPr>'
                        f'<pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                        '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1905000" cy="1143000"/></a:xfrm>'
                        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>")
    body.append('<w:sectPr><w:headerReference w:type="default" r:id="rIdHeader1"/>'
                '<w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr>')
    body.append("</w:body></w:document>")

    entries = [("[Content_Types].xml", "".join(ct).encode("utf-8")),
               ("_rels/.rels", root_rels.encode("utf-8")),
               ("word/document.xml", "".join(body).encode("utf-8")),
               ("word/_rels/document.xml.rels", "".join(doc_rels).encode("utf-8")),
               ("word/styles.xml", styles.encode("utf-8")),
               ("word/header1.xml", header.encode("utf-8"))]
    for _rel_id, png, fname in images:
        entries.append((f"word/media/{fname}", png))
    return entries


# ---------------------------------------------------------------- 图


def chart_png(means):
    w, h = 200, 120
    rows = [[255] * w for _ in range(h)]
    base_y = 100
    for x in range(20, 181):
        rows[base_y][x] = 60
    for y in range(20, base_y + 1):
        rows[y][20] = 60
    for i, m in enumerate(means):
        x0 = 40 + i * 80
        top = base_y - int(m * 15)
        for y in range(top, base_y):
            for x in range(x0, x0 + 40):
                rows[y][x] = 90
    return png_gray8(w, h, rows)


def chart_svg(means, rev):
    bars = []
    for i, m in enumerate(means):
        x = 40 + i * 80
        top = 100 - int(m * 15)
        bars.append(f'<rect x="{x}" y="{top}" width="40" height="{100 - top}" fill="#5a5a5a"/>')
        bars.append(f'<text x="{x + 20}" y="{top - 4}" font-size="9" text-anchor="middle">{m}</text>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120">\n'
            f'<title>REF-01 合成均值图 rev={rev}</title>\n'
            '<rect width="200" height="120" fill="#ffffff"/>\n'
            '<line x1="20" y1="100" x2="180" y2="100" stroke="#3c3c3c"/>\n'
            '<line x1="20" y1="20" x2="20" y2="100" stroke="#3c3c3c"/>\n'
            + "\n".join(bars) + "\n"
            f'<text x="100" y="114" font-size="8" text-anchor="middle">B组 / C组 均值（rev={rev}）</text>\n'
            "</svg>\n").encode("utf-8")


# ---------------------------------------------------------------- S2 图像


def band_image(bg, band, rect):
    """rect=(x,y,w,h)；band 为条带灰阶值。"""
    w, h = 8, 4
    rows = [[bg] * w for _ in range(h)]
    x, y, bw, bh = rect
    for yy in range(y, y + bh):
        for xx in range(x, x + bw):
            rows[yy][xx] = band
    return w, h, rows


# ---------------------------------------------------------------- 主流程


def generate(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    files = []

    def emit(rel, data):
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        files.append(rel)

    def emit_zip(rel, entries):
        p = out / rel
        write_zip(p, entries)
        files.append(rel)

    # ---- S1 工作簿
    emit_zip("S1/G1.xlsx", build_xlsx([g1_sheet([1, 2, 3], [4, 5, 6], "0007", date(2026, 12, 15))]))
    emit_zip("S1/distractor/G1.xlsx",
             build_xlsx([g1_sheet([10, 20, 30], [40, 50, 60], "0008", date(2026, 12, 16))]))
    emit_zip("S1/G1-after-B4-6.xlsx",
             build_xlsx([g1_sheet([1, 2, 6], [4, 5, 6], "0007", date(2026, 12, 15))]))

    # ---- S1 分析参数
    params = {
        "schema": 1,
        "note": "REF-01 合成样例的分析参数记录；数值为本卡独立计算基准，不代表任何参考软件输出",
        "run_id": "run-s1-001",
        "method": "ttest_independent_two_sample",
        "params": {"equal_variance": True, "alternative": "two-sided", "alpha": 0.05,
                   "order": ["B组", "C组"]},
        "input_refs": [
            {"object": "Raw!B2:B4", "revision": "r1", "values": [1, 2, 3]},
            {"object": "Raw!C2:C4", "revision": "r1", "values": [4, 5, 6]},
        ],
        "revisions": {
            "r1": {"B组": [1, 2, 3], "C组": [4, 5, 6]},
            "r2": {"B组": [1, 2, 6], "C组": [4, 5, 6], "change": "Raw!B4 3 -> 6"},
        },
        "expected": {
            "r1": {"mean_B": 2.0, "mean_C": 5.0, "df": 4, "t": -3.674234614175,
                   "p_two_sided": 0.02131164113},
            "r2": {"mean_B": 3.0, "mean_C": 5.0, "df": 4, "t": -1.224744871392,
                   "p_two_sided": 0.28786413473},
        },
        "frozen": {"field": "P 值冻结副本", "bound_revision": "r1",
                   "value": 0.02131164113},
        "engine": "未核验（本卡不执行参考软件计算）",
    }
    emit("S1/analysis-params-v1.json",
         (json.dumps(params, ensure_ascii=False, indent=1, sort_keys=False) + "\n").encode("utf-8"))

    # ---- S1 图
    emit("S1/chart-r1.svg", chart_svg([2, 5], "r1"))
    emit("S1/chart-r2.svg", chart_svg([3, 5], "r2"))
    emit("S1/chart-r1.png", chart_png([2, 5]))
    emit("S1/chart-r2.png", chart_png([3, 5]))

    # ---- S1 文档
    dyn_marker = ("[[DYN run=run-s1-001 rev={rev} inputs=Raw!B2:B4,Raw!C2:C4 "
                  "method=ttest_independent_two_sample equal_var=true two_sided=true]]")
    frz_marker = "[[FROZEN rev=r1 value=0.02131164113 source=run-s1-001]]"

    def build_report(p_value, rev, dyn_png, dyn_name):
        items = [
            ("p", "Title", "REF-01 合成样例 S1 报告"),
            ("p", "Normal", "本文件为可重建的合成测试数据，不含任何真实实验内容。"),
            ("p", "Normal", "两组样本来自工作簿 G1.xlsx 的 Raw!B2:B4 与 Raw!C2:C4。"),
            ("p", "DynField", f"P = {p_value}"),
            ("p", "DynField", dyn_marker.format(rev=rev)),
            ("img", "rIdImg1", dyn_name, dyn_png),
            ("p", "Caption", "图 1 两组均值（动态，随输入版本刷新）"),
            ("p", "FrozenField", "P = 0.02131164113（冻结副本，来源 r1）"),
            ("p", "FrozenField", frz_marker),
            ("img", "rIdImg2", "chart-r1-frozen.png", chart_png([2, 5])),
            ("p", "Caption", "图 2 两组均值（冻结副本，来源 r1，不随改数变化）"),
        ]
        return docx_entries(items, "REF-01 合成样例 S1（页眉）")

    emit_zip("S1/S1-report.docx", build_report("0.02131164113", "r1", chart_png([2, 5]), "chart-r1.png"))
    emit_zip("S1/S1-report-after.docx", build_report("0.28786413473", "r2", chart_png([3, 5]), "chart-r2.png"))

    # ---- S2 图像与 ROI
    w1, h1, rows1 = band_image(10, 200, (2, 1, 4, 2))
    w2, h2, rows2 = band_image(20, 120, (1, 1, 3, 2))
    w3, h3, rows3 = band_image(10, 90, (4, 1, 3, 2))
    emit("S2/images/band-01.png", png_gray8(w1, h1, rows1))
    emit("S2/images/band-02.png", png_gray8(w2, h2, rows2))
    emit("S2/distractor/band-01.png", png_gray8(w3, h3, rows3))

    roi = {
        "schema": 1,
        "note": "REF-01 合成样例的 ROI 与标定定义；像素值可手算复核",
        "calibration": {"pixel_width_um": 2.0, "pixel_height_um": 3.0,
                        "pixel_area_um2": 6.0},
        "images": [
            {"file": "S2/images/band-01.png", "version_id": "img-band-01-v1",
             "width": w1, "height": h1, "bit_depth": 8, "background": 10, "band": 200,
             "band_rect": [2, 1, 4, 2]},
            {"file": "S2/images/band-02.png", "version_id": "img-band-02-v1",
             "width": w2, "height": h2, "bit_depth": 8, "background": 20, "band": 120,
             "band_rect": [1, 1, 3, 2]},
        ],
        "distractor": {"file": "S2/distractor/band-01.png", "version_id": "img-band-01-DECOY",
                       "width": w3, "height": h3, "bit_depth": 8, "background": 10, "band": 90,
                       "band_rect": [4, 1, 3, 2],
                       "note": "与 band-01.png 同名不同内容，用于验证不得误连"},
        "rois": [
            {"roi_id": "roi-1", "image": "S2/images/band-01.png",
             "image_version_id": "img-band-01-v1", "rect": [2, 1, 4, 2]},
            {"roi_id": "roi-2", "image": "S2/images/band-02.png",
             "image_version_id": "img-band-02-v1", "rect": [1, 1, 3, 2]},
        ],
    }
    emit("S2/roi-defs-v1.json",
         (json.dumps(roi, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))

    # ---- S2 结果表
    def meas_sheet(rows):
        sh = Sheet("Measurements")
        heads = ["序号", "图像文件", "图像版本ID", "ROI", "X", "Y", "宽", "高",
                 "面积px", "面积um2", "均值", "标定"]
        for i, hname in enumerate(heads):
            col = chr(ord("A") + i)
            sh.s(f"{col}1", hname)
        for r, row in enumerate(rows, start=2):
            for i, v in enumerate(row):
                col = chr(ord("A") + i)
                if isinstance(v, str):
                    sh.s(f"{col}{r}", v)
                else:
                    sh.n(f"{col}{r}", v)
        return sh

    emit_zip("S2/S2-measurements.xlsx", build_xlsx([meas_sheet([])]))
    expected_rows = [
        [1, "S2/images/band-01.png", "img-band-01-v1", "roi-1", 2, 1, 4, 2, 8, 48.0, 200.0, "2x3um"],
        [2, "S2/images/band-02.png", "img-band-02-v1", "roi-2", 1, 1, 3, 2, 6, 36.0, 120.0, "2x3um"],
    ]
    emit_zip("S2/S2-measurements-expected.xlsx", build_xlsx([meas_sheet(expected_rows)]))

    # ---- 清单
    lines = ["path\tbytes\tsha256"]
    for rel in sorted(files):
        data = (out / rel).read_bytes()
        lines.append(f"{rel}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}")
    (out / "fixtures-manifest-v1.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="输出目录（相对仓库根或临时目录）")
    args = ap.parse_args()
    files = generate(Path(args.out))
    print(f"GENERATED {len(files)} files into {args.out}")
    for rel in sorted(files):
        print("  " + rel)


if __name__ == "__main__":
    main()
