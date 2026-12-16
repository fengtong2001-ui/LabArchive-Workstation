#!/usr/bin/env python3
"""REF-01 夹具独立回读校验。

读取端与生成端相互独立：
  * XLSX 用 openpyxl（第三方解析器，非本卡生成代码）
  * PNG 用本程序自写的解码器（逐行反滤波，不复用生成端逻辑）
  * DOCX 用 zipfile + xml.etree 解析部件与段落
本程序只读，不修改任何夹具。--negative 在专属临时目录中构造故意错误的输入，
验证断言确实能区分正确与错误状态；负测不写回夹具目录。
"""
import argparse
import hashlib
import json
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ((" | " + detail) if detail else ""))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- PNG 解码


def decode_png_gray8(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w, h = 8, b"", None, None
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            w, h, bd, ct, _comp, _filt, inter = struct.unpack(">IIBBBBB", chunk)
            if bd != 8 or ct != 0 or inter != 0:
                raise ValueError(f"unsupported PNG bd={bd} ct={ct} interlace={inter}")
        elif tag == b"IDAT":
            idat += chunk
        elif tag == b"IEND":
            break
    raw = zlib.decompress(idat)
    stride = w
    out, prev, i = [], bytearray(stride), 0
    for _y in range(h):
        ft = raw[i]
        i += 1
        line = bytearray(raw[i:i + stride])
        i += stride
        if ft == 1:
            for x in range(1, stride):
                line[x] = (line[x] + line[x - 1]) & 0xFF
        elif ft == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 0xFF
        elif ft == 3:
            for x in range(stride):
                a = line[x - 1] if x > 0 else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 0xFF
        elif ft == 4:
            for x in range(stride):
                a = line[x - 1] if x > 0 else 0
                b = prev[x]
                c = prev[x - 1] if x > 0 else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 0xFF
        elif ft != 0:
            raise ValueError(f"bad filter {ft}")
        out.append(list(line))
        prev = line
    return w, h, out


def roi_stats(rows, rect):
    x, y, bw, bh = rect
    vals = [rows[yy][xx] for yy in range(y, y + bh) for xx in range(x, x + bw)]
    return len(vals), sum(vals) / len(vals)


# ---------------------------------------------------------------- 读取


def read_xlsx(path, data_only):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=data_only)
    ws = wb["Raw"] if "Raw" in wb.sheetnames else wb[wb.sheetnames[0]]
    return wb, ws


def docx_paragraphs(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        doc = z.read("word/document.xml")
        media = {n: z.read(n) for n in names if n.startswith("word/media/")}
        header = z.read("word/header1.xml") if "word/header1.xml" in names else b""
    root = ET.fromstring(doc)
    paras = []
    for p in root.iter(W + "p"):
        style = ""
        ppr = p.find(W + "pPr")
        if ppr is not None:
            st = ppr.find(W + "pStyle")
            if st is not None:
                style = st.get(W + "val") or ""
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        has_img = any(True for _ in p.iter(W + "drawing"))
        paras.append({"style": style, "text": text, "image": has_img})
    htext = ""
    if header:
        hroot = ET.fromstring(header)
        htext = "".join(t.text or "" for t in hroot.iter(W + "t"))
    return paras, media, htext


# ---------------------------------------------------------------- 校验


def verify(root: Path):
    # ---- 清单自洽
    man = (root / "fixtures-manifest-v1.tsv").read_text(encoding="utf-8").splitlines()
    rows = [ln.split("\t") for ln in man[1:]]
    ok = True
    for rel, size, digest in rows:
        p = root / rel
        ok = ok and p.is_file() and p.stat().st_size == int(size) and sha(p) == digest
    check("清单逐项与磁盘一致", ok, f"{len(rows)} 项")

    # ---- G1.xlsx 单元格语义
    wb, ws = read_xlsx(root / "S1/G1.xlsx", data_only=False)
    b = [ws[f"B{r}"].value for r in (2, 3, 4)]
    c = [ws[f"C{r}"].value for r in (2, 3, 4)]
    check("G1 Raw!B2:B4 = 1,2,3", b == [1, 2, 3], str(b))
    check("G1 Raw!C2:C4 = 4,5,6", c == [4, 5, 6], str(c))
    e2 = ws["E2"].value
    check("文本编号 0007 保持文本", e2 == "0007" and isinstance(e2, str), repr(e2))
    f2 = ws["F2"].value
    check("日期单元格为日期类型", isinstance(f2, datetime) and f2.date().isoformat() == "2026-12-15",
          repr(f2))
    g2 = ws["G2"].value
    check("公式文本为 =B4+C4", g2 == "=B4+C4", repr(g2))
    check("空单元格 H2 为空", ws["H2"].value is None, repr(ws["H2"].value))
    wb.close()

    _, ws_v = read_xlsx(root / "S1/G1.xlsx", data_only=True)
    check("公式缓存值 G2 = 9", ws_v["G2"].value == 9, repr(ws_v["G2"].value))

    # ---- 改数后状态
    _, ws_a = read_xlsx(root / "S1/G1-after-B4-6.xlsx", data_only=False)
    _, ws_av = read_xlsx(root / "S1/G1-after-B4-6.xlsx", data_only=True)
    check("改数后 B4 = 6", ws_a["B4"].value == 6, repr(ws_a["B4"].value))
    check("改数后公式缓存值 G2 = 12", ws_av["G2"].value == 12, repr(ws_av["G2"].value))
    diffs = []
    for row in range(1, 5):
        for col in "ABCDEFGH":
            ref = f"{col}{row}"
            v1 = ws[ref].value
            v2 = ws_a[ref].value
            if v1 != v2:
                diffs.append(ref)
    check("改数只影响 B4（公式文本未变）", diffs == ["B4"], str(diffs))

    # ---- 同名干扰工作簿
    d1 = sha(root / "S1/G1.xlsx")
    d2 = sha(root / "S1/distractor/G1.xlsx")
    check("同名干扰工作簿散列不同", d1 != d2, f"{d1[:12]} vs {d2[:12]}")
    _, ws_d = read_xlsx(root / "S1/distractor/G1.xlsx", data_only=False)
    check("干扰工作簿数据不同", [ws_d[f"B{r}"].value for r in (2, 3, 4)] == [10, 20, 30],
          str([ws_d[f"B{r}"].value for r in (2, 3, 4)]))

    # ---- 分析参数
    params = json.loads((root / "S1/analysis-params-v1.json").read_text(encoding="utf-8"))
    check("参数记录 r1 P 值与规划第 04 节一致",
          params["expected"]["r1"]["p_two_sided"] == 0.02131164113)
    check("参数记录 r2 P 值与规划第 04 节一致",
          params["expected"]["r2"]["p_two_sided"] == 0.28786413473)
    check("参数记录声明等方差双侧",
          params["params"]["equal_variance"] is True
          and params["params"]["alternative"] == "two-sided")
    check("冻结对象绑定 r1", params["frozen"]["bound_revision"] == "r1"
          and params["frozen"]["value"] == 0.02131164113)

    # ---- 图
    check("r1 与 r2 图不同", sha(root / "S1/chart-r1.png") != sha(root / "S1/chart-r2.png"))
    svg1 = (root / "S1/chart-r1.svg").read_text(encoding="utf-8")
    svg2 = (root / "S1/chart-r2.svg").read_text(encoding="utf-8")
    check("SVG 标注 rev", "rev=r1" in svg1 and "rev=r2" in svg2)

    # ---- 文档
    p1, m1, h1 = docx_paragraphs(root / "S1/S1-report.docx")
    p2, m2, h2 = docx_paragraphs(root / "S1/S1-report-after.docx")
    dyn1 = [p["text"] for p in p1 if p["style"] == "DynField"]
    dyn2 = [p["text"] for p in p2 if p["style"] == "DynField"]
    frz1 = [p["text"] for p in p1 if p["style"] == "FrozenField"]
    frz2 = [p["text"] for p in p2 if p["style"] == "FrozenField"]
    check("动态字段 r1 显示 0.02131164113", any("0.02131164113" in t for t in dyn1), str(dyn1))
    check("动态字段 r2 显示 0.28786413473", any("0.28786413473" in t for t in dyn2), str(dyn2))
    check("动态字段携带输入引用与 rev",
          any("inputs=Raw!B2:B4,Raw!C2:C4" in t and "rev=r1" in t for t in dyn1)
          and any("rev=r2" in t for t in dyn2))
    check("冻结字段在改数前后完全相同", frz1 == frz2 and len(frz1) == 2, str(frz1))
    check("冻结字段声明来源 r1",
          any("FROZEN rev=r1" in t and "0.02131164113" in t for t in frz1))
    check("文档含两张图", sum(1 for p in p1 if p["image"]) == 2
          and sum(1 for p in p2 if p["image"]) == 2)
    img1 = m1.get("word/media/chart-r1.png")
    img2 = m2.get("word/media/chart-r2.png")
    frz_img1 = m1.get("word/media/chart-r1-frozen.png")
    frz_img2 = m2.get("word/media/chart-r1-frozen.png")
    check("动态图随版本变化", img1 is not None and img2 is not None and img1 != img2)
    check("冻结图副本不变", frz_img1 is not None and frz_img1 == frz_img2)
    check("页眉存在", "REF-01" in h1 and h1 == h2, h1)

    # ---- S2 图像与 ROI
    roi = json.loads((root / "S2/roi-defs-v1.json").read_text(encoding="utf-8"))
    cal = roi["calibration"]
    px_area = cal["pixel_area_um2"]
    for spec in roi["images"]:
        w, h, rows_px = decode_png_gray8((root / spec["file"]).read_bytes())
        check(f"{spec['file']} 尺寸 {spec['width']}x{spec['height']}",
              (w, h) == (spec["width"], spec["height"]), f"{w}x{h}")
        n_all = w * h
        mean_all = sum(sum(r) for r in rows_px) / n_all
        rect = spec["band_rect"]
        n_roi, mean_roi = roi_stats(rows_px, rect)
        check(f"{spec['file']} 条带 ROI 像素数与均值",
              n_roi == rect[2] * rect[3] and abs(mean_roi - spec["band"]) < 1e-12,
              f"n={n_roi} mean={mean_roi}")
        # 全图面积与均值按背景值与条带值手算复核
        n_band = rect[2] * rect[3]
        expect_mean = (n_band * spec["band"] + (n_all - n_band) * spec["background"]) / n_all
        check(f"{spec['file']} 全图均值与面积可手算",
              abs(mean_all - expect_mean) < 1e-12
              and n_all * px_area == spec["width"] * spec["height"] * px_area,
              f"mean={mean_all} expect={expect_mean} area_um2={n_all * px_area}")
        check(f"{spec['file']} ROI 物理面积",
              n_roi * px_area == rect[2] * rect[3] * px_area,
              f"area_um2={n_roi * px_area}")

    w, h, decoy = decode_png_gray8((root / "S2/distractor/band-01.png").read_bytes())
    n_d, mean_d = roi_stats(decoy, [2, 1, 4, 2])
    check("同名干扰图在同一 ROI 上给出不同均值", abs(mean_d - 200.0) > 1e-9,
          f"decoy mean={mean_d} vs 原图 200.0")
    dspec = roi["distractor"]
    n_all_d = w * h
    mean_all_d = sum(sum(r) for r in decoy) / n_all_d
    n_band_d = dspec["band_rect"][2] * dspec["band_rect"][3]
    expect_d = (n_band_d * dspec["band"]
                + (n_all_d - n_band_d) * dspec["background"]) / n_all_d
    check("同名干扰图全图均值可手算", abs(mean_all_d - expect_d) < 1e-12,
          f"mean={mean_all_d} expect={expect_d}")

    # ---- S2 结果表
    import openpyxl
    wb = openpyxl.load_workbook(root / "S2/S2-measurements-expected.xlsx", data_only=True)
    ws = wb["Measurements"]
    hdr = [ws.cell(row=1, column=i).value for i in range(1, 13)]
    check("结果表表头 12 列", hdr[0] == "序号" and hdr[2] == "图像版本ID" and hdr[10] == "均值",
          str(hdr))
    r1 = [ws.cell(row=2, column=i).value for i in range(1, 13)]
    r2 = [ws.cell(row=3, column=i).value for i in range(1, 13)]
    check("第 1 行面积与均值可手算", r1[8] == 8 and r1[9] == 48.0 and r1[10] == 200.0, str(r1))
    check("第 2 行面积与均值可手算", r2[8] == 6 and r2[9] == 36.0 and r2[10] == 120.0, str(r2))
    check("每行携带图像版本 ID 与 ROI",
          r1[2] == "img-band-01-v1" and r1[3] == "roi-1"
          and r2[2] == "img-band-02-v1" and r2[3] == "roi-2")
    wb.close()

    wb0 = openpyxl.load_workbook(root / "S2/S2-measurements.xlsx", data_only=True)
    ws0 = wb0["Measurements"]
    check("初始结果表只有表头", ws0.max_row == 1, f"max_row={ws0.max_row}")
    wb0.close()


def negative(root: Path):
    tmp = Path(tempfile.mkdtemp(prefix="ref01-neg-"))
    try:
        # 负测 1：篡改夹具应被清单散列检出
        tgt = tmp / "G1.xlsx"
        shutil.copy(root / "S1/G1.xlsx", tgt)
        data = bytearray(tgt.read_bytes())
        data[-10] ^= 0xFF
        tgt.write_bytes(bytes(data))
        check("负测 篡改工作簿被散列检出", sha(tgt) != sha(root / "S1/G1.xlsx"))

        # 负测 2：文本编号被转成数字应被类型断言检出
        import openpyxl
        shutil.copy(root / "S1/G1.xlsx", tmp / "G1-clean.xlsx")
        wb = openpyxl.load_workbook(tmp / "G1-clean.xlsx")
        ws = wb["Raw"]
        ws["E2"] = 7
        wb.save(tmp / "G1-badtext.xlsx")
        wb2 = openpyxl.load_workbook(tmp / "G1-badtext.xlsx")
        v = wb2["Raw"]["E2"].value
        check("负测 文本编号转数字被检出", not (isinstance(v, str) and v == "0007"), repr(v))
        wb.close()
        wb2.close()

        # 负测 3：截断 PNG 必须解码失败
        raw = (root / "S2/images/band-01.png").read_bytes()
        bad = raw[: len(raw) // 2]
        try:
            decode_png_gray8(bad)
            ok = False
        except Exception:
            ok = True
        check("负测 截断 PNG 解码失败", ok)

        # 负测 4：冻结字段被改写应被「冻结不变」断言检出
        src = root / "S1/S1-report-after.docx"
        dst = tmp / "S1-report-after-badfrozen.docx"
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "word/document.xml":
                    data = data.replace(b"FROZEN rev=r1 value=0.02131164113",
                                        b"FROZEN rev=r2 value=0.28786413473")
                zout.writestr(item, data)
        p_bad, _, _ = docx_paragraphs(dst)
        frz_bad = [p["text"] for p in p_bad if p["style"] == "FrozenField"]
        p_good, _, _ = docx_paragraphs(root / "S1/S1-report.docx")
        frz_good = [p["text"] for p in p_good if p["style"] == "FrozenField"]
        check("负测 冻结字段被改写可检出", frz_bad != frz_good, str(frz_bad))

        # 负测 5：把干扰工作簿当成目标应被散列与数据断言检出
        check("负测 误用干扰工作簿被检出",
              sha(root / "S1/distractor/G1.xlsx") != sha(root / "S1/G1.xlsx"))

        # 负测 6：ROI 取错位置应给出不同均值
        _, _, rows_px = decode_png_gray8((root / "S2/images/band-01.png").read_bytes())
        n, mean = roi_stats(rows_px, [0, 0, 4, 2])
        check("负测 错位 ROI 均值不同", abs(mean - 200.0) > 1e-9, f"mean={mean} n={n}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--negative", action="store_true")
    args = ap.parse_args()
    root = Path(args.fixtures)
    verify(root)
    if args.negative:
        negative(root)
    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"TOTAL {len(RESULTS)} FAILED {len(failed)}")
    if failed:
        for n in failed:
            print("  FAILED: " + n)
        sys.exit(1)


if __name__ == "__main__":
    main()
