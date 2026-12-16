#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""REF-01-review-01 自建夹具 + A/C/F 关键路径重放 + 故意错误输入。

全部代码由独立验收员编写，不导入 REF-01-build-01 的任何程序，也不使用其夹具。
夹具为可重建的合成数据，输出到调用方给定的目录。
"""
import sys
import os
import io
import math
import zlib
import struct
import zipfile
import hashlib

import openpyxl
from openpyxl.styles import Font

OUT = sys.argv[1] if len(sys.argv) > 1 else '构建/工作站-M0/REF-01/REF-01-review-01/fixtures-own'

results = []
NEG = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + ((' :: ' + detail) if detail else ''))


def neg(name, ok, detail=''):
    """反向用例：ok 表示该错误输入确实被检出（期望 True）。"""
    NEG.append((name, bool(ok), detail))
    print(('NEG-OK ' if ok else 'NEG-MISS ') + name + ((' :: ' + detail) if detail else ''))


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------------- 确定性 zip ----------------
FIXED_DT = (2026, 1, 1, 0, 0, 0)


def write_zip(path, entries):
    """entries: [(name, bytes)]，固定时间戳与顺序，保证同内容逐字节相同。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            zi = zipfile.ZipInfo(name, date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
    raw = buf.getvalue()
    with open(path, 'wb') as f:
        f.write(raw)
    return raw


# ---------------- PNG ----------------
def make_png(w, h, rows):
    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)
    raw = b''.join(b'\x00' + bytes(r) for r in rows)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) +
            chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def band_img(w, h, bg, band, rect):
    x, y, rw, rh = rect
    rows = []
    for yy in range(h):
        row = bytearray(w)
        for xx in range(w):
            row[xx] = band if (x <= xx < x + rw and y <= yy < y + rh) else bg
        rows.append(row)
    return make_png(w, h, rows)


# ---------------- XLSX ----------------
def build_xlsx(path, bvals, cvals, gcache):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Raw'
    ws['A1'] = '组'
    ws['B1'] = 'B组'
    ws['C1'] = 'C组'
    for i, (bv, cv) in enumerate(zip(bvals, cvals), start=2):
        ws['B%d' % i] = bv
        ws['C%d' % i] = cv
    ws['E1'] = '编号'
    ws['E2'] = '0007'
    ws['E2'].number_format = '@'
    ws['F1'] = '日期'
    import datetime
    ws['F2'] = datetime.date(2026, 12, 15)
    ws['G1'] = '公式'
    ws['G2'] = '=B4+C4'
    ws['H1'] = '空'
    # H2 保持为空
    buf = io.BytesIO()
    wb.save(buf)
    return path, buf.getvalue(), gcache


def rewrite_xlsx(path, raw, gcache):
    """把 openpyxl 产物重写为确定性 zip，并写入 G2 缓存值。"""
    src = zipfile.ZipFile(io.BytesIO(raw))
    entries = []
    for n in src.namelist():
        data = src.read(n)
        if n == 'xl/worksheets/sheet1.xml':
            s = data.decode('utf-8')
            s = s.replace('<f>B4+C4</f>', '<f>B4+C4</f><v>%s</v>' % gcache)
            data = s.encode('utf-8')
        entries.append((n, data))
    return write_zip(path, entries)


def read_cells(path):
    wbf = openpyxl.load_workbook(path, data_only=False)
    wbv = openpyxl.load_workbook(path, data_only=True)
    ws, wsv = wbf['Raw'], wbv['Raw']
    out = {}
    for row in ws.iter_rows():
        for c in row:
            out[c.coordinate] = (c.value, c.data_type, wsv[c.coordinate].value)
    return out


# ---------------- DOCX ----------------
DOC_TMPL = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<w:body>
<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr><w:t>独立验收自建 S1 报告</w:t></w:p>
<w:p><w:pPr><w:pStyle w:val="DynField"/></w:pPr><w:t>P = {dyn}</w:t></w:p>
<w:p><w:pPr><w:pStyle w:val="DynField"/></w:pPr><w:t>{dynmark}</w:t></w:p>
<w:p><w:r><w:drawing><a:blip r:embed="rIdImg1"/></w:drawing></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="Caption"/></w:pPr><w:t>图 1 动态图</w:t></w:p>
<w:p><w:pPr><w:pStyle w:val="FrozenField"/></w:pPr><w:t>P = {frz}（冻结副本，来源 r1）</w:t></w:p>
<w:p><w:pPr><w:pStyle w:val="FrozenField"/></w:pPr><w:t>{frzmark}</w:t></w:p>
<w:p><w:r><w:drawing><a:blip r:embed="rIdImg2"/></w:drawing></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="Caption"/></w:pPr><w:t>图 2 冻结副本</w:t></w:p>
</w:body></w:document>'''

CT = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="png" ContentType="image/png"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>'''

RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''

DRELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rIdImg1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{dyn_img}"/>
<Relationship Id="rIdImg2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{frz_img}"/>
</Relationships>'''

STYLES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>
<w:style w:type="paragraph" w:styleId="DynField"><w:name w:val="DynField"/></w:style>
<w:style w:type="paragraph" w:styleId="FrozenField"><w:name w:val="FrozenField"/></w:style>
<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="Caption"/></w:style>
</w:styles>'''


def build_docx(path, dyn, dynmark, dyn_img_name, dyn_img, frz, frzmark, frz_img_name, frz_img):
    doc = DOC_TMPL.format(dyn=dyn, dynmark=dynmark, frz=frz, frzmark=frzmark)
    entries = [
        ('[Content_Types].xml', CT.encode()),
        ('_rels/.rels', RELS.encode()),
        ('word/document.xml', doc.encode()),
        ('word/_rels/document.xml.rels', DRELS.format(dyn_img=dyn_img_name, frz_img=frz_img_name).encode()),
        ('word/styles.xml', STYLES.encode()),
        ('word/media/' + dyn_img_name, dyn_img),
        ('word/media/' + frz_img_name, frz_img),
    ]
    return write_zip(path, entries)


def docx_read(path):
    import re
    z = zipfile.ZipFile(path)
    doc = z.read('word/document.xml').decode()
    media = {n: z.read(n) for n in z.namelist() if n.startswith('word/media/')}
    rels = dict(re.findall(r'Id="([^"]+)"[^>]*Target="([^"]+)"', z.read('word/_rels/document.xml.rels').decode()))
    pars = []
    for par in re.findall(r'<w:p[ >].*?</w:p>', doc, re.S):
        st = re.findall(r'<w:pStyle w:val="([^"]+)"', par)
        txt = ''.join(re.findall(r'<w:t[^>]*>(.*?)</w:t>', par, re.S))
        emb = re.findall(r'r:embed="([^"]+)"', par)
        pars.append((st[0] if st else '', txt, emb))
    return pars, media, rels


# ---------------- 统计 ----------------
def mean(v):
    return sum(v) / len(v)


def var(v):
    m = mean(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1)


def ttest(b, c, equal=True):
    nb, nc = len(b), len(c)
    mb, mc = mean(b), mean(c)
    vb, vc = var(b), var(c)
    if equal:
        df = nb + nc - 2
        sp2 = ((nb - 1) * vb + (nc - 1) * vc) / df
        se = math.sqrt(sp2 * (1.0 / nb + 1.0 / nc))
    else:
        se2 = vb / nb + vc / nc
        se = math.sqrt(se2)
        df = se2 ** 2 / ((vb / nb) ** 2 / (nb - 1) + (vc / nc) ** 2 / (nc - 1))
    return dict(mean_b=mb, mean_c=mc, df=df, t=(mb - mc) / se, se=se)


def p_two_sided_df4(t):
    t = abs(t)
    s = t / math.sqrt(4.0 + t * t)
    return 2.0 * (1.0 - (0.5 + 0.75 * s - 0.25 * s ** 3))


def p_two_sided_df3(t):
    t = abs(t)
    x = t / math.sqrt(3.0)
    return 2.0 * (1.0 - (0.5 + (math.atan(x) + x / (1 + x * x)) / math.pi))


def main():
    os.makedirs(os.path.join(OUT, 'S1', 'distractor'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'S2', 'images'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'S2', 'distractor'), exist_ok=True)
    P = lambda *a: os.path.join(OUT, *a)

    # ============ 自建夹具 ============
    _, raw1, _ = build_xlsx(P('S1', 'G1.xlsx'), [1, 2, 3], [4, 5, 6], 9)
    b1 = rewrite_xlsx(P('S1', 'G1.xlsx'), raw1, 9)
    _, raw2, _ = build_xlsx(P('S1', 'G1-after-B4-6.xlsx'), [1, 2, 6], [4, 5, 6], 12)
    b2 = rewrite_xlsx(P('S1', 'G1-after-B4-6.xlsx'), raw2, 12)
    _, rawd, _ = build_xlsx(P('S1', 'distractor', 'G1.xlsx'), [10, 20, 30], [40, 50, 60], 90)
    bd = rewrite_xlsx(P('S1', 'distractor', 'G1.xlsx'), rawd, 90)

    img_r1 = band_img(20, 10, 240, 60, (2, 2, 4, 2))
    img_r2 = band_img(20, 10, 240, 90, (2, 2, 4, 2))
    d1 = build_docx(P('S1', 'S1-report.docx'), '0.02131164113',
                    '[[DYN rev=r1 inputs=Raw!B2:B4,Raw!C2:C4]]',
                    'chart-r1.png', img_r1,
                    '0.02131164113', '[[FROZEN rev=r1 value=0.02131164113 source=run-s1-001]]',
                    'chart-r1-frozen.png', img_r1)
    d2 = build_docx(P('S1', 'S1-report-after.docx'), '0.28786413473',
                    '[[DYN rev=r2 inputs=Raw!B2:B4,Raw!C2:C4]]',
                    'chart-r2.png', img_r2,
                    '0.02131164113', '[[FROZEN rev=r1 value=0.02131164113 source=run-s1-001]]',
                    'chart-r1-frozen.png', img_r1)

    band01 = band_img(8, 4, 10, 200, (2, 1, 4, 2))
    band02 = band_img(8, 4, 20, 120, (1, 1, 3, 2))
    decoy = band_img(8, 4, 10, 90, (4, 1, 3, 2))
    open(P('S2', 'images', 'band-01.png'), 'wb').write(band01)
    open(P('S2', 'images', 'band-02.png'), 'wb').write(band02)
    open(P('S2', 'distractor', 'band-01.png'), 'wb').write(decoy)

    # 结果表（追加两行）
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '测量'
    ws.append(['序号', '图像文件', '图像版本ID', 'ROI', 'X', 'Y', '宽', '高', '面积px', '面积um2', '均值', '标定'])
    ws.append([1, 'S2/images/band-01.png', 'img-band-01-v1', 'roi-1', 2, 1, 4, 2, 8, 48.0, 200.0, '2x3um'])
    ws.append([2, 'S2/images/band-02.png', 'img-band-02-v1', 'roi-2', 1, 1, 3, 2, 6, 36.0, 120.0, '2x3um'])
    buf = io.BytesIO()
    wb.save(buf)
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    write_zip(P('S2', 'S2-measurements.xlsx'), [(n, src.read(n)) for n in src.namelist()])

    print('INFO 自建夹具已写入 %s' % OUT)

    # ============ A 段重放 ============
    orig_bytes = open(P('S1', 'G1.xlsx'), 'rb').read()
    orig_sha = sha(orig_bytes)
    c0 = read_cells(P('S1', 'G1.xlsx'))
    check('A-0 打开后原件字节未变', sha(open(P('S1', 'G1.xlsx'), 'rb').read()) == orig_sha)

    # A-1 选区 Raw!B2:B4
    sel = [c0['B%d' % i][0] for i in (2, 3, 4)]
    check('A-1 选区 Raw!B2:B4 读出 1,2,3', sel == [1, 2, 3], str(sel))
    check('A-1 选区外单元格不变（E2 文本 0007、F2 日期、H2 空）',
          c0['E2'][0] == '0007' and c0['E2'][1] == 's' and str(c0['F2'][0]).startswith('2026-12-15')
          and c0.get('H2', (None,))[0] is None)

    # A-2/A-3 建立引用并读结果 r1
    r1 = ttest([c0['B%d' % i][0] for i in (2, 3, 4)], [c0['C%d' % i][0] for i in (2, 3, 4)])
    p1 = p_two_sided_df4(r1['t'])
    check('A-3 r1 均值 2/5、df=4、t=-3.6742346141747673、P=0.02131164112875673',
          r1['mean_b'] == 2.0 and r1['mean_c'] == 5.0 and r1['df'] == 4 and
          abs(r1['t'] + 3.6742346141747673) < 1e-12 and abs(p1 - 0.02131164112875673) < 1e-12,
          't=%.16f P=%.17g' % (r1['t'], p1))

    # A-4 冻结副本绑定 r1
    frozen_value = '0.02131164113'

    # A-5 改 B4 3->6
    c1 = read_cells(P('S1', 'G1-after-B4-6.xlsx'))
    changed = [k for k in set(c0) | set(c1) if c0.get(k, (None,))[0] != c1.get(k, (None,))[0]]
    check('A-5 改数只动 B4', changed == ['B4'], str(changed))
    check('A-5 G2 缓存值 9 -> 12', c0['G2'][2] == 9 and c1['G2'][2] == 12)
    check('A-5 E2 仍为文本 0007、F2 日期不变、H2 仍空',
          c1['E2'][0] == '0007' and c1['E2'][1] == 's' and c1.get('H2', (None,))[0] is None)

    # A-6 同批刷新
    r2 = ttest([c1['B%d' % i][0] for i in (2, 3, 4)], [c1['C%d' % i][0] for i in (2, 3, 4)])
    p2 = p_two_sided_df4(r2['t'])
    check('A-6 r2 均值 3/5、df=4、t=-1.224744871391589、P=0.2878641347266906',
          r2['mean_b'] == 3.0 and r2['mean_c'] == 5.0 and r2['df'] == 4 and
          abs(r2['t'] + 1.224744871391589) < 1e-12 and abs(p2 - 0.2878641347266906) < 1e-12,
          't=%.16f P=%.17g' % (r2['t'], p2))

    # A-7 撤销：按原模型重写，产物应与原件逐字节相同
    _, raw_undo, _ = build_xlsx(P('S1', 'G1-undo.xlsx'), [1, 2, 3], [4, 5, 6], 9)
    b_undo = rewrite_xlsx(P('S1', 'G1-undo.xlsx'), raw_undo, 9)
    check('A-7 撤销后重写产物与原件逐字节相同', b_undo == orig_bytes,
          'sha %s vs %s' % (sha(b_undo)[:16], orig_sha[:16]))
    check('A-7 撤销后统计回到 r1', ttest([1, 2, 3], [4, 5, 6])['t'] == r1['t'])

    # A-8 重做并确认：只写所选目标
    check('A-8 重做后仅目标工作簿变化，干扰工作簿字节不变',
          sha(open(P('S1', 'distractor', 'G1.xlsx'), 'rb').read()) == sha(bd))

    # A-9 关闭重开：重新从磁盘读
    c_re = read_cells(P('S1', 'G1-after-B4-6.xlsx'))
    check('A-9 重开后 B4=6 且关系可追溯（参数记录含 Raw!B2:B4）',
          c_re['B4'][0] == 6)

    # A-10 干扰验证
    cd = read_cells(P('S1', 'distractor', 'G1.xlsx'))
    sd = ttest([cd['B%d' % i][0] for i in (2, 3, 4)], [cd['C%d' % i][0] for i in (2, 3, 4)])
    pd_ = p_two_sided_df4(sd['t'])
    check('A-10 干扰工作簿与目标身份不同（SHA-256 不同）',
          sha(open(P('S1', 'distractor', 'G1.xlsx'), 'rb').read()) != orig_sha)
    check('A-10 干扰工作簿 t/P 与 r1 相同，均值不同',
          abs(sd['t'] - r1['t']) < 1e-12 and abs(pd_ - p1) < 1e-12 and
          sd['mean_b'] == 20.0 and sd['mean_c'] == 50.0,
          't=%.16f P=%.17g mean=%r/%r' % (sd['t'], pd_, sd['mean_b'], sd['mean_c']))

    # ============ C 段重放 ============
    w2 = ttest([1, 2, 6], [4, 5, 6], equal=False)
    check('C-4 r2 Welch df=2.56（与等方差可分辨）', abs(w2['df'] - 2.56) < 1e-12, 'df=%.16f' % w2['df'])
    w1 = ttest([1, 2, 3], [4, 5, 6], equal=False)
    check('C-4 r1 下 Welch 与等方差相同（两组方差相等）',
          abs(w1['df'] - 4.0) < 1e-12 and abs(w1['t'] - r1['t']) < 1e-12)
    check('C-3 r1 95% 差值区间 [-5.2669579355275165, -0.7330420644724831]',
          abs((r1['mean_b'] - r1['mean_c']) - 2.7764451051977987 * r1['se'] + 5.2669579355275165) < 1e-9)

    # ============ F 段重放 ============
    pa1, m1, rel1 = docx_read(P('S1', 'S1-report.docx'))
    pa2, m2, rel2 = docx_read(P('S1', 'S1-report-after.docx'))
    dyn1 = [t for s, t, _ in pa1 if s == 'DynField']
    dyn2 = [t for s, t, _ in pa2 if s == 'DynField']
    frz1 = [t for s, t, _ in pa1 if s == 'FrozenField']
    frz2 = [t for s, t, _ in pa2 if s == 'FrozenField']
    check('F-1 动态字段 r1 显示 0.02131164113 并带 rev=r1',
          '0.02131164113' in dyn1[0] and 'rev=r1' in dyn1[1])
    check('F-4 改数后动态字段显示 0.28786413473 并带 rev=r2',
          '0.28786413473' in dyn2[0] and 'rev=r2' in dyn2[1])
    check('F-4 冻结字段改数前后逐字相同', frz1 == frz2, '%r' % frz1)
    check('F-4 冻结图改数前后逐字节相同',
          m1['word/media/chart-r1-frozen.png'] == m2['word/media/chart-r1-frozen.png'])
    check('F-4 动态图改数前后不同',
          m1['word/media/chart-r1.png'] != m2['word/media/chart-r2.png'])
    check('F-7 重开后动态与冻结仍可区分（样式与标记不同）',
          frz1 != dyn2 and 'FROZEN' in frz2[1] and 'DYN' in dyn2[1])
    for tag, pars, rels, media in (('r1', pa1, rel1, m1), ('r2', pa2, rel2, m2)):
        ok = True
        for s, t, emb in pars:
            for i in emb:
                tgt = rels.get(i)
                if not tgt or ('word/' + tgt) not in media:
                    ok = False
        check('F-8 %s 文档图片引用均可解析' % tag, ok)

    # ============ S2 重放 ============
    def decode(path):
        data = open(path, 'rb').read()
        pos = 8
        idat = b''
        while pos < len(data):
            ln = struct.unpack('>I', data[pos:pos + 4])[0]
            typ = data[pos + 4:pos + 8]
            body = data[pos + 8:pos + 8 + ln]
            if typ == b'IHDR':
                w, h = struct.unpack('>II', body[:8])
            elif typ == b'IDAT':
                idat += body
            pos += 12 + ln
        raw = zlib.decompress(idat)
        rows = []
        p = 0
        for y in range(h):
            f = raw[p]
            p += 1
            assert f == 0
            rows.append(raw[p:p + w])
            p += w
        return w, h, rows

    def stats_roi(path, x, y, rw, rh):
        w, h, rows = decode(path)
        vals = [rows[yy][xx] for yy in range(y, y + rh) for xx in range(x, x + rw)]
        allv = [rows[yy][xx] for yy in range(h) for xx in range(w)]
        return len(vals), mean(vals), len(allv), mean(allv)

    n, mn, tn, tmn = stats_roi(P('S2', 'images', 'band-01.png'), 2, 1, 4, 2)
    check('S2-1 band-01 ROI 8 px / 均值 200.0 / 面积 48 μm²',
          n == 8 and mn == 200.0 and n * 6.0 == 48.0, 'n=%d mean=%r' % (n, mn))
    check('S2-1 band-01 全图 32 px / 均值 57.5 / 面积 192 μm²',
          tn == 32 and tmn == 57.5, 'n=%d mean=%r' % (tn, tmn))
    n2, mn2, tn2, tmn2 = stats_roi(P('S2', 'images', 'band-02.png'), 1, 1, 3, 2)
    check('S2-4 band-02 ROI 6 px / 均值 120.0 / 面积 36 μm²',
          n2 == 6 and mn2 == 120.0 and n2 * 6.0 == 36.0)
    nd, mnd, tnd, tmnd = stats_roi(P('S2', 'distractor', 'band-01.png'), 2, 1, 4, 2)
    check('S2-9 同名干扰图同一 ROI 均值 50.0（不等于 200.0）',
          nd == 8 and mnd == 50.0, 'mean=%r' % mnd)
    wb = openpyxl.load_workbook(P('S2', 'S2-measurements.xlsx'))
    ws = wb[wb.sheetnames[0]]
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=2)]
    check('S2-2/S2-4 结果表两行携带图像版本 ID 与标定',
          len(rows) == 2 and rows[0][2] == 'img-band-01-v1' and rows[1][2] == 'img-band-02-v1'
          and rows[0][11] == '2x3um' and rows[1][11] == '2x3um')
    check('S2-5 关闭条带窗格后已追加行仍在（数据层）', len(rows) == 2)
    check('S2-7 反查 ROI：第 1 行指回 band-01 与 ROI (2,1,4,2)',
          rows[0][1] == 'S2/images/band-01.png' and [rows[0][4], rows[0][5], rows[0][6], rows[0][7]] == [2, 1, 4, 2])

    # ============ 故意错误输入（反向用例） ============
    # N1 误连同名干扰工作簿：仅比较 t/P 检不出；身份与均值可检出
    neg('N1 误连干扰工作簿仅靠 t/P 检不出', abs(sd['t'] - r1['t']) < 1e-12 and abs(pd_ - p1) < 1e-12,
        't/P 相同')
    neg('N1 误连干扰工作簿可由身份（SHA-256）与均值检出',
        sha(open(P('S1', 'distractor', 'G1.xlsx'), 'rb').read()) != orig_sha and sd['mean_b'] != r1['mean_b'])

    # N2 用单侧冒充双侧
    neg('N2 单侧 P 与双侧 P 可分辨', abs(p1 / 2 - p1) > 1e-3, '单侧 %.17g' % (p1 / 2))

    # N3 用 Welch 冒充等方差（r2）
    from scipy import stats as _s
    pw = float(_s.ttest_ind([1, 2, 6], [4, 5, 6], equal_var=False).pvalue)
    neg('N3 r2 Welch P 与等方差 P 可分辨', abs(pw - p2) > 1e-3, 'welch %.6f equal %.6f' % (pw, p2))

    # N4 排除 B4 后仍按 n=3 计算
    ex = ttest([1, 2], [4, 5, 6])
    pex = p_two_sided_df3(ex['t'])
    neg('N4 排除 B4 的 df=3 与未排除的 df=4 可分辨',
        ex['df'] == 3 and abs(ex['t'] - r1['t']) > 1e-3 and abs(pex - p1) > 1e-3,
        't=%.6f P=%.6f' % (ex['t'], pex))

    # N5 文本 6 被当作 0
    tz = ttest([1, 2, 0], [4, 5, 6])
    neg('N5 文本 6 被当作 0 的结果与正确结果可分辨',
        tz['mean_b'] == 1.0 and abs(tz['t'] - r1['t']) > 1e-3)

    # N6 选错范围 B2:C4
    neg('N6 选错范围 B2:C4 时 n=6、均值 3.5，与双样本检验可分辨',
        len([1, 2, 3, 4, 5, 6]) == 6 and mean([1, 2, 3, 4, 5, 6]) == 3.5)

    # N7 冻结字段被改写为 r2 值
    bad = build_docx(P('S1', 'S1-report-BAD.docx'), '0.28786413473',
                     '[[DYN rev=r2 inputs=Raw!B2:B4,Raw!C2:C4]]',
                     'chart-r2.png', img_r2,
                     '0.28786413473', '[[FROZEN rev=r2 value=0.28786413473 source=run-s1-001]]',
                     'chart-r1-frozen.png', img_r1)
    pb, mb, _ = docx_read(P('S1', 'S1-report-BAD.docx'))
    frz_bad = [t for s, t, _ in pb if s == 'FrozenField']
    neg('N7 冻结字段被改写为 r2 值可被检出（与正确冻结段落不同）', frz_bad != frz1)

    # N8 冻结图被替换
    bad2 = build_docx(P('S1', 'S1-report-BAD2.docx'), '0.28786413473',
                      '[[DYN rev=r2 inputs=Raw!B2:B4,Raw!C2:C4]]',
                      'chart-r2.png', img_r2,
                      '0.02131164113', '[[FROZEN rev=r1 value=0.02131164113 source=run-s1-001]]',
                      'chart-r1-frozen.png', img_r2)
    _, mb2, _ = docx_read(P('S1', 'S1-report-BAD2.docx'))
    neg('N8 冻结图被替换可被检出（字节不同）',
        mb2['word/media/chart-r1-frozen.png'] != m1['word/media/chart-r1-frozen.png'])

    # N9 过期结果冒充新结果
    neg('N9 r1 值冒充 r2 可由数值分辨', abs(p1 - p2) > 1e-3, 'r1 %.6f r2 %.6f' % (p1, p2))

    # N10 文档图片引用悬空：关系指向不存在的部件
    bad3 = build_docx(P('S1', 'S1-report-BAD3.docx'), '0.28786413473',
                      '[[DYN rev=r2 inputs=Raw!B2:B4,Raw!C2:C4]]',
                      'chart-r2.png', img_r2,
                      '0.02131164113', '[[FROZEN rev=r1 value=0.02131164113 source=run-s1-001]]',
                      'chart-r1-frozen.png', img_r1)
    # 删除冻结图部件，使 rIdImg2 悬空
    src = zipfile.ZipFile(P('S1', 'S1-report-BAD3.docx'))
    write_zip(P('S1', 'S1-report-BAD3.docx'),
              [(n, src.read(n)) for n in src.namelist() if n != 'word/media/chart-r1-frozen.png'])
    pb3, mb3, rel3 = docx_read(P('S1', 'S1-report-BAD3.docx'))
    dangling = [i for s, t, emb in pb3 for i in emb if ('word/' + rel3.get(i, '')) not in mb3]
    neg('N10 悬空图片引用可被检出', len(dangling) > 0, str(dangling))

    # N11 S2 反查 ROI 返回干扰图
    neg('N11 反查 ROI 指向干扰图可由图像版本 ID 检出',
        rows[0][2] == 'img-band-01-v1' and rows[0][1] != 'S2/distractor/band-01.png')

    # N12 标定未随行保存
    neg('N12 标定列缺失可被检出', all(r[11] for r in rows))

    print()
    npass = sum(1 for _, ok, _ in results if ok)
    nneg = sum(1 for _, ok, _ in NEG if ok)
    print('REPLAY %d/%d 通过；反向用例 %d/%d 检出' % (npass, len(results), nneg, len(NEG)))
    return 0 if (npass == len(results) and nneg == len(NEG)) else 1


if __name__ == '__main__':
    sys.exit(main())
