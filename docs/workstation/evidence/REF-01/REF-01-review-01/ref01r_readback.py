#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""REF-01-review-01 独立夹具回读。

由独立验收员编写，不调用 REF-01-build-01 的任何程序。
自带 PNG 解码器（zlib + 逐行反滤波），用 openpyxl 读 XLSX，用 zipfile 读 DOCX。
"""
import sys
import os
import zlib
import struct
import zipfile
import hashlib
import json
import re

import openpyxl

FIX = sys.argv[1] if len(sys.argv) > 1 else '构建/工作站-M0/REF-01/REF-01-review-01/fixtures-regen'

results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + ((' :: ' + detail) if detail else ''))


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


# ---------------- PNG ----------------
def read_png(path):
    data = open(path, 'rb').read()
    assert data[:8] == b'\x89PNG\r\n\x1a\n', 'bad signature'
    pos = 8
    idat = b''
    w = h = bitdepth = ctype = None
    while pos < len(data):
        ln = struct.unpack('>I', data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b'IHDR':
            w, h, bitdepth, ctype, comp, filt, inter = struct.unpack('>IIBBBBB', body)
            assert inter == 0, 'interlaced not supported'
        elif typ == b'IDAT':
            idat += body
        elif typ == b'IEND':
            break
        pos += 12 + ln
    raw = zlib.decompress(idat)
    assert ctype == 0 and bitdepth == 8, 'only 8-bit gray supported, got ctype=%s bd=%s' % (ctype, bitdepth)
    bpp = 1
    stride = w * bpp
    out = []
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if f == 0:
            pass
        elif f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        else:
            raise ValueError('bad filter %d' % f)
        out.append(bytes(line))
        prev = line
    return w, h, out


def roi_stats(w, h, rows, x, y, rw, rh):
    vals = []
    for yy in range(y, y + rh):
        for xx in range(x, x + rw):
            vals.append(rows[yy][xx])
    return len(vals), sum(vals) / len(vals)


def whole_stats(w, h, rows):
    vals = [rows[yy][xx] for yy in range(h) for xx in range(w)]
    return len(vals), sum(vals) / len(vals)


# ---------------- XLSX ----------------
def cells(path, sheet='Raw'):
    wb = openpyxl.load_workbook(path, data_only=False)
    wbv = openpyxl.load_workbook(path, data_only=True)
    ws, wsv = wb[sheet], wbv[sheet]
    out = {}
    for row in ws.iter_rows():
        for c in row:
            if c.value is not None or c.data_type != 'n':
                out[c.coordinate] = (c.value, c.data_type,
                                     wsv[c.coordinate].value)
    return out, wb.sheetnames


def main():
    p = lambda *a: os.path.join(FIX, *a)

    # ---- S1 工作簿 ----
    g1 = p('S1', 'G1.xlsx')
    cs, sheets = cells(g1)
    check('S1/G1.xlsx 含 Raw 表', 'Raw' in sheets, str(sheets))
    b = [cs.get('B%d' % i, (None,))[0] for i in (2, 3, 4)]
    c = [cs.get('C%d' % i, (None,))[0] for i in (2, 3, 4)]
    check('Raw!B2:B4 = 1,2,3', b == [1, 2, 3], str(b))
    check('Raw!C2:C4 = 4,5,6', c == [4, 5, 6], str(c))
    e2 = cs.get('E2')
    check('Raw!E2 为文本 0007（不被转成数字）',
          e2 is not None and e2[0] == '0007' and e2[1] == 's', str(e2))
    f2 = cs.get('F2')
    check('Raw!F2 为日期 2026-12-15', f2 is not None and str(f2[0]).startswith('2026-12-15'), str(f2))
    g2 = cs.get('G2')
    check('Raw!G2 为公式 =B4+C4', g2 is not None and g2[0] == '=B4+C4', str(g2))
    check('Raw!G2 缓存值 = 9', g2 is not None and g2[2] == 9, str(g2))
    check('Raw!H2 为空单元格', 'H2' not in cs or cs['H2'][0] is None, str(cs.get('H2')))

    # ---- 改数后 ----
    ga = p('S1', 'G1-after-B4-6.xlsx')
    csa, _ = cells(ga)
    check('改数后 Raw!B4 = 6', csa.get('B4', (None,))[0] == 6, str(csa.get('B4')))
    check('改数后其余数据格不变（B2,B3,C2:C4）',
          [csa.get('B2')[0], csa.get('B3')[0], csa.get('C2')[0], csa.get('C3')[0], csa.get('C4')[0]] == [1, 2, 4, 5, 6])
    check('改数后 G2 缓存值 = 12', csa.get('G2')[2] == 12, str(csa.get('G2')))
    check('改数后 E2 仍为文本 0007', csa.get('E2')[0] == '0007' and csa.get('E2')[1] == 's')
    diff = [k for k in set(cs) | set(csa)
            if (cs.get(k) or (None, None, None))[0] != (csa.get(k) or (None, None, None))[0]]
    check('改数只改动 B4 与 G2（公式文本不变）', sorted(diff) == ['B4'], '差异格 %s' % sorted(diff))

    # ---- 同名干扰 ----
    gd = p('S1', 'distractor', 'G1.xlsx')
    csd, _ = cells(gd)
    db = [csd.get('B%d' % i, (None,))[0] for i in (2, 3, 4)]
    dc = [csd.get('C%d' % i, (None,))[0] for i in (2, 3, 4)]
    check('干扰工作簿与目标同名不同内容', os.path.basename(gd) == 'G1.xlsx' and sha(gd) != sha(g1))
    print('INFO 干扰工作簿 B=%s C=%s' % (db, dc))
    check('干扰工作簿数据为 r1 的线性变换（B=10x, C=10x）',
          db == [x * 10 for x in b] and dc == [x * 10 for x in c], '%s %s' % (db, dc))

    # ---- 分析参数 ----
    params = json.load(open(p('S1', 'analysis-params-v1.json'), encoding='utf-8'))
    print('INFO analysis-params = %s' % json.dumps(params, ensure_ascii=False))
    txt = json.dumps(params, ensure_ascii=False)
    check('分析参数含等方差/双侧/先 B 后 C', 'equal_var' in txt and 'two_sided' in txt)

    # ---- 文档：动态与冻结 ----
    def docx_parts(path):
        z = zipfile.ZipFile(path)
        doc = z.read('word/document.xml').decode('utf-8')
        media = {n: z.read(n) for n in z.namelist() if n.startswith('word/media/')}
        rels = z.read('word/_rels/document.xml.rels').decode('utf-8')
        return doc, media, rels

    d1, m1, r1 = docx_parts(p('S1', 'S1-report.docx'))
    d2, m2, r2 = docx_parts(p('S1', 'S1-report-after.docx'))

    def para_texts(doc):
        return re.findall(r'<w:p[ >].*?</w:p>', doc, re.S)

    def text_of(par):
        return ''.join(re.findall(r'<w:t[^>]*>(.*?)</w:t>', par, re.S))

    def style_of(par):
        m = re.search(r'w:val="([^"]+)"', par)
        return m.group(1) if m else ''

    p1 = [(style_of(x), text_of(x)) for x in para_texts(d1)]
    p2 = [(style_of(x), text_of(x)) for x in para_texts(d2)]
    frozen1 = [t for s, t in p1 if s == 'FrozenField']
    frozen2 = [t for s, t in p2 if s == 'FrozenField']
    dyn1 = [t for s, t in p1 if s == 'DynField']
    dyn2 = [t for s, t in p2 if s == 'DynField']
    check('两份文档均含动态字段与冻结字段段落（各含值段与标记段）',
          len(dyn1) == 2 and len(dyn2) == 2 and len(frozen1) == 2 and len(frozen2) == 2,
          'dyn %d/%d frozen %d/%d' % (len(dyn1), len(dyn2), len(frozen1), len(frozen2)))
    check('冻结字段段落改数前后逐字相同', frozen1 == frozen2, '%r vs %r' % (frozen1, frozen2))
    check('动态字段段落改数前后不同', dyn1 != dyn2, '%r -> %r' % (dyn1, dyn2))
    check('动态字段 r1 文本含 0.02131164113', '0.02131164113' in (dyn1[0] if dyn1 else ''), str(dyn1))
    check('动态字段 r2 文本含 0.28786413473', '0.28786413473' in (dyn2[0] if dyn2 else ''), str(dyn2))
    check('冻结字段文本含 r1 与 0.02131164113',
          '0.02131164113' in (frozen1[0] if frozen1 else '') and 'r1' in (frozen1[0] if frozen1 else ''),
          str(frozen1))
    check('动态字段标记含 rev=r1 / rev=r2',
          'rev=r1' in d1 and 'rev=r2' in d2, '')
    check('冻结字段标记在两份文档中均为 rev=r1',
          d1.count('[[FROZEN rev=r1') == 1 and d2.count('[[FROZEN rev=r1') == 1)

    fz1 = m1.get('word/media/chart-r1-frozen.png')
    fz2 = m2.get('word/media/chart-r1-frozen.png')
    check('两份文档均含冻结图副本', fz1 is not None and fz2 is not None)
    check('冻结图副本改数前后逐字节相同', fz1 == fz2,
          'sha %s vs %s' % (hashlib.sha256(fz1 or b'').hexdigest()[:16],
                            hashlib.sha256(fz2 or b'').hexdigest()[:16]))
    dy1 = m1.get('word/media/chart-r1.png')
    dy2 = m2.get('word/media/chart-r2.png')
    check('动态图改数前后不同（r1 -> r2）', dy1 is not None and dy2 is not None and dy1 != dy2)
    check('改数后文档不再含 r1 动态图部件', 'word/media/chart-r1.png' not in m2,
          str(sorted(m2)))
    # 关系与引用一致性：document.xml 引用的 rId 必须能在 rels 中解析到实际存在的部件
    for tag, doc, rels, media in (('r1 文档', d1, r1, m1), ('r2 文档', d2, r2, m2)):
        ids = set(re.findall(r'r:embed="([^"]+)"', doc))
        relmap = dict(re.findall(r'Id="([^"]+)"[^>]*Target="([^"]+)"', rels))
        ok = True
        det = []
        for i in sorted(ids):
            tgt = relmap.get(i)
            if not tgt:
                ok = False
                det.append('%s 无关系' % i)
                continue
            part = 'word/' + tgt.replace('../', '')
            if part not in media:
                ok = False
                det.append('%s -> %s 部件缺失' % (i, part))
        check('%s 图片引用均可解析到实际部件' % tag, ok, '; '.join(det))

    # ---- 图 PNG ----
    for name in ('chart-r1.png', 'chart-r2.png'):
        w, h, rows = read_png(p('S1', name))
        print('INFO %s %dx%d' % (name, w, h))

    # ---- S2 ----
    roi = json.load(open(p('S2', 'roi-defs-v1.json'), encoding='utf-8'))
    print('INFO roi-defs = %s' % json.dumps(roi, ensure_ascii=False))
    px_area = None
    m = re.search(r'"pixel_area_um2"\s*:\s*([0-9.]+)', json.dumps(roi))
    if m:
        px_area = float(m.group(1))
    if px_area is None:
        # 从像素宽高推
        w_um = roi.get('pixel_width_um') or roi.get('pixel_width')
        h_um = roi.get('pixel_height_um') or roi.get('pixel_height')
        px_area = float(w_um) * float(h_um)
    check('标定像素面积 = 6 μm²（2×3）', abs(px_area - 6.0) < 1e-12, str(px_area))

    exp = {
        ('images/band-01.png', (2, 1, 4, 2)): (8, 200.0, 32, 57.5),
        ('images/band-02.png', (1, 1, 3, 2)): (6, 120.0, 32, 38.75),
        ('distractor/band-01.png', (2, 1, 4, 2)): (8, 50.0, 32, 25.0),
    }
    for (rel, (x, y, rw, rh)), (npx, mean, tot, wmean) in exp.items():
        w, h, rows = read_png(p('S2', rel))
        n, mn = roi_stats(w, h, rows, x, y, rw, rh)
        tn, wmn = whole_stats(w, h, rows)
        check('S2 %s ROI%s 像素数 %d 均值 %.4f' % (rel, (x, y, rw, rh), npx, mean),
              n == npx and abs(mn - mean) < 1e-12, '实测 n=%d mean=%r' % (n, mn))
        check('S2 %s 全图像素数 %d 均值 %.4f' % (rel, tot, wmean),
              tn == tot and abs(wmn - wmean) < 1e-12, '实测 n=%d mean=%r' % (tn, wmn))
        check('S2 %s 全图面积 = %d μm²' % (rel, tot * 6), abs(tn * px_area - tot * 6.0) < 1e-9)

    # 同名干扰图身份
    check('S2 干扰图与原图同名不同内容',
          sha(p('S2', 'distractor', 'band-01.png')) != sha(p('S2', 'images', 'band-01.png')))

    # ---- S2 结果表 ----
    wb = openpyxl.load_workbook(p('S2', 'S2-measurements.xlsx'))
    ws = wb[wb.sheetnames[0]]
    hdr = [c.value for c in ws[1]]
    print('INFO S2 结果表表头 = %s' % hdr)
    check('S2 初始结果表仅表头（无数据行）', ws.max_row == 1, 'max_row=%d' % ws.max_row)
    wbe = openpyxl.load_workbook(p('S2', 'S2-measurements-expected.xlsx'))
    wse = wbe[wbe.sheetnames[0]]
    rows_e = [[c.value for c in r] for r in wse.iter_rows(min_row=2)]
    print('INFO S2 预期行 = %s' % rows_e)
    check('S2 预期结果表含两行追加记录', len(rows_e) == 2, str(len(rows_e)))

    print()
    npass = sum(1 for _, ok, _ in results if ok)
    print('READBACK %d/%d 通过' % (npass, len(results)))
    return 0 if npass == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
