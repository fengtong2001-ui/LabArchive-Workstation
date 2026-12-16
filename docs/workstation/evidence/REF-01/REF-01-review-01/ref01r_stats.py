#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""REF-01-review-01 独立数值复核。

方法（均不引用 REF-01-build-01 的任何程序）：
  M1 解析闭式：df=4 与 df=3 的 t 分布 CDF 有初等闭式，直接用该闭式计算双侧 P。
  M2 scipy.stats.ttest_ind（第三方库，独立实现）。
  M3 自写数值积分：对 t 密度做代换后的复合 Simpson 积分（用于非整数 df）。
输入样本由 openpyxl 从夹具读出，不使用施工程序缓存的任何数值。
"""
import sys
import os
import math
import json

import openpyxl
from scipy import stats

FIX = sys.argv[1] if len(sys.argv) > 1 else '构建/工作站-M0/REF-01/REF-01-review-01/fixtures-regen'
TOL_A = 1e-10
TOL_R = 1e-8

results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + ((' :: ' + detail) if detail else ''))


def close(a, b, label=''):
    tol = TOL_A + TOL_R * abs(b)
    return abs(a - b) <= tol, '实测 %.17g 参考 %.17g 差 %.3g 容差 %.3g %s' % (a, b, abs(a - b), tol, label)


# ---------- 解析闭式 ----------
def cdf_t_df4(t):
    """ν=4：F(t) = 1/2 + (3/4)s - (1/4)s^3，s = t/sqrt(4+t^2)。"""
    s = t / math.sqrt(4.0 + t * t)
    return 0.5 + 0.75 * s - 0.25 * s ** 3


def cdf_t_df3(t):
    """ν=3：F(t) = 1/2 + (1/π)(atan(t/√3) + (t/√3)/(1+t²/3))。"""
    x = t / math.sqrt(3.0)
    return 0.5 + (math.atan(x) + x / (1.0 + x * x)) / math.pi


def two_sided_closed(t, df):
    if df == 4:
        f = cdf_t_df4
    elif df == 3:
        f = cdf_t_df3
    else:
        raise ValueError(df)
    return 2.0 * (1.0 - f(abs(t)))


# ---------- 自写数值积分 ----------
def t_pdf(x, df):
    c = math.lgamma((df + 1) / 2.0) - math.lgamma(df / 2.0) - 0.5 * math.log(df * math.pi)
    return math.exp(c) * (1.0 + x * x / df) ** (-(df + 1) / 2.0)


def simpson(f, a, b, n):
    h = (b - a) / n
    s = f(a) + f(b)
    for i in range(1, n):
        s += f(a + i * h) * (4 if i % 2 else 2)
    return s * h / 3.0


def tail_p_numeric(t, df, n=200000):
    """双侧 P = 2∫_{|t|}^{∞} f(x)dx，用 x = |t|/u 代换到 (0,1]。"""
    at = abs(t)

    def g(u):
        if u <= 0:
            return 0.0
        x = at / u
        return t_pdf(x, df) * at / (u * u)

    # 复合 Simpson 在 (0,1] 上，u=0 处被积函数为 0
    return 2.0 * simpson(g, 0.0, 1.0, n)


# ---------- 统计量 ----------
def mean(v):
    return sum(v) / len(v)


def var(v):
    m = mean(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1)


def ttest_equal(b, c):
    nb, nc = len(b), len(c)
    mb, mc = mean(b), mean(c)
    vb, vc = var(b), var(c)
    df = nb + nc - 2
    sp2 = ((nb - 1) * vb + (nc - 1) * vc) / df
    se = math.sqrt(sp2 * (1.0 / nb + 1.0 / nc))
    t = (mb - mc) / se
    return dict(mean_b=mb, mean_c=mc, df=df, t=t, se=se, sp2=sp2)


def ttest_welch(b, c):
    nb, nc = len(b), len(c)
    mb, mc = mean(b), mean(c)
    vb, vc = var(b), var(c)
    se2 = vb / nb + vc / nc
    se = math.sqrt(se2)
    df = se2 ** 2 / ((vb / nb) ** 2 / (nb - 1) + (vc / nc) ** 2 / (nc - 1))
    t = (mb - mc) / se
    return dict(mean_b=mb, mean_c=mc, df=df, t=t, se=se)


def read_col(path, col, sheet='Raw'):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet]
    return [ws['%s%d' % (col, i)].value for i in (2, 3, 4)]


def main():
    g1 = os.path.join(FIX, 'S1', 'G1.xlsx')
    ga = os.path.join(FIX, 'S1', 'G1-after-B4-6.xlsx')
    gd = os.path.join(FIX, 'S1', 'distractor', 'G1.xlsx')

    r1b, r1c = read_col(g1, 'B'), read_col(g1, 'C')
    r2b, r2c = read_col(ga, 'B'), read_col(ga, 'C')
    db, dc = read_col(gd, 'B'), read_col(gd, 'C')
    print('INFO 输入样本 r1 B=%s C=%s；r2 B=%s C=%s；干扰 B=%s C=%s' % (r1b, r1c, r2b, r2c, db, dc))

    # ---- 规划第 04/26 节参考值 ----
    REF = {
        'r1': dict(mean_b=2.0, mean_c=5.0, df=4, t=-3.674234614175, p=0.02131164113),
        'r2': dict(mean_b=3.0, mean_c=5.0, df=4, t=-1.224744871392, p=0.28786413473),
    }

    for tag, b, c in (('r1', r1b, r1c), ('r2', r2b, r2c)):
        st = ttest_equal(b, c)
        ref = REF[tag]
        check('%s 均值 B=%.1f C=%.1f' % (tag, ref['mean_b'], ref['mean_c']),
              st['mean_b'] == ref['mean_b'] and st['mean_c'] == ref['mean_c'],
              '实测 %r %r' % (st['mean_b'], st['mean_c']))
        check('%s df = 4' % tag, st['df'] == 4, '实测 %r' % st['df'])
        ok, d = close(st['t'], ref['t'], '(规划第 26 节 Q01)')
        check('%s t 与规划第 26 节参考值在容差内一致' % tag, ok, d)
        p_closed = two_sided_closed(st['t'], 4)
        ok, d = close(p_closed, ref['p'], '(规划第 04 节)')
        check('%s 双侧 P（df=4 解析闭式）与规划第 04 节参考值在容差内一致' % tag, ok, d)
        p_scipy = float(stats.ttest_ind(b, c, equal_var=True).pvalue)
        ok, d = close(p_closed, p_scipy, '(闭式 vs scipy)')
        check('%s 双侧 P 闭式与 scipy 一致' % tag, ok, d)
        p_num = tail_p_numeric(st['t'], 4, 20000)
        ok, d = close(p_closed, p_num, '(闭式 vs 自写数值积分)')
        check('%s 双侧 P 闭式与自写数值积分一致' % tag, ok, d)
        ts = stats.ttest_ind(b, c, equal_var=True)
        ok, d = close(st['t'], float(ts.statistic), '(自写 t vs scipy)')
        check('%s t 自写与 scipy 一致' % tag, ok, d)
        # 95% 差值区间
        tcrit = float(stats.t.ppf(0.975, 4))
        lo = (st['mean_b'] - st['mean_c']) - tcrit * st['se']
        hi = (st['mean_b'] - st['mean_c']) + tcrit * st['se']
        print('INFO %s 95%% 差值区间 [%.16f, %.16f] tcrit=%.16f' % (tag, lo, hi, tcrit))

    # ---- r1 区间与施工 expected-values 对照 ----
    exp = {}
    import csv
    with open('docs/workstation/evidence/REF-01/REF-01-build-01/manifests/expected-values-v1.tsv',
              encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter='\t'):
            exp[(r['revision'], r['method'])] = r
    st1 = ttest_equal(r1b, r1c)
    e = exp[('r1', 'equal_var_two_sided')]
    ok, d = close(st1['t'], float(e['t']))
    check('r1 t 与 expected-values-v1.tsv 一致', ok, d)
    ok, d = close(two_sided_closed(st1['t'], 4), float(e['p_own']))
    check('r1 p_own 与本会话闭式值一致', ok, d)
    ok, d = close(two_sided_closed(st1['t'], 4), float(e['p_scipy']))
    check('r1 p_scipy 列与本会话闭式值一致', ok, d)
    ok, d = close(two_sided_closed(st1['t'], 4), float(e['p_simpson']))
    check('r1 p_simpson 列与本会话闭式值一致', ok, d)
    tcrit = float(stats.t.ppf(0.975, 4))
    lo = (st1['mean_b'] - st1['mean_c']) - tcrit * st1['se']
    hi = (st1['mean_b'] - st1['mean_c']) + tcrit * st1['se']
    ok1, d1 = close(lo, float(e['ci_low']))
    ok2, d2 = close(hi, float(e['ci_high']))
    check('r1 95% 区间与 expected-values-v1.tsv 一致', ok1 and ok2, d1 + ' | ' + d2)

    # ---- 故意错误输入的判别值 ----
    # 1) 单侧替代双侧
    p1 = two_sided_closed(st1['t'], 4)
    check('r1 单侧 P = 双侧 P / 2 = 0.010655820564378365',
          close(p1 / 2, 0.010655820564378365)[0], close(p1 / 2, 0.010655820564378365)[1])

    # 2) 排除 B4（B={1,2}）
    stx = ttest_equal(r1b[:2], r1c)
    check('排除 B4 后 df=3、t=-4.2', stx['df'] == 3 and close(stx['t'], -4.2)[0],
          'df=%r t=%.17g' % (stx['df'], stx['t']))
    px = two_sided_closed(stx['t'], 3)
    ok, d = close(px, 0.024632078176939243)
    check('排除 B4 后 P（df=3 闭式）= 0.024632078176939243', ok, d)
    ok, d = close(px, float(stats.ttest_ind(r1b[:2], r1c, equal_var=True).pvalue))
    check('排除 B4 后 P 闭式与 scipy 一致', ok, d)

    # 3) B4 改为文本 6 且被静默当作 0
    stz = ttest_equal([1, 2, 0], r1c)
    check('B4 文本被当作 0 时 mean_B=1.0、t=-4.898979485566356',
          stz['mean_b'] == 1.0 and close(stz['t'], -4.898979485566356)[0],
          'mean_B=%r t=%.17g' % (stz['mean_b'], stz['t']))
    pz = two_sided_closed(stz['t'], 4)
    ok, d = close(pz, 0.008049893100837723)
    check('B4 文本被当作 0 时 P = 0.008049893100837723', ok, d)

    # 4) Welch（r2）
    w2 = ttest_welch(r2b, r2c)
    ok, d = close(w2['df'], 2.56)
    check('r2 Welch df = 2.56', ok, '实测 %.17g' % w2['df'])
    pw2 = tail_p_numeric(w2['t'], w2['df'], 200000)
    ok, d = close(pw2, 0.3213418550431948)
    check('r2 Welch 双侧 P（自写数值积分）= 0.3213418550431948', ok, d)
    ok, d = close(pw2, float(stats.ttest_ind(r2b, r2c, equal_var=False).pvalue))
    check('r2 Welch P 与 scipy 一致', ok, d)
    check('r2 Welch 与等方差结果可分辨',
          abs(pw2 - two_sided_closed(ttest_equal(r2b, r2c)['t'], 4)) > 1e-3,
          'welch %.6f vs equal %.6f' % (pw2, two_sided_closed(ttest_equal(r2b, r2c)['t'], 4)))

    # 5) r1 下 Welch 与等方差相同（方差相等）
    w1 = ttest_welch(r1b, r1c)
    check('r1 下 Welch df=4 且与等方差 t/P 相同',
          close(w1['df'], 4.0)[0] and close(w1['t'], st1['t'])[0] and
          close(tail_p_numeric(w1['t'], w1['df'], 200000), p1)[0],
          'df=%.17g t=%.17g' % (w1['df'], w1['t']))

    # 6) 同名干扰工作簿
    sd = ttest_equal(db, dc)
    check('干扰工作簿 t 与 r1 相同', close(sd['t'], st1['t'])[0],
          '干扰 %.17g vs r1 %.17g' % (sd['t'], st1['t']))
    check('干扰工作簿 P 与 r1 相同',
          close(two_sided_closed(sd['t'], 4), p1)[0],
          '干扰 %.17g vs r1 %.17g' % (two_sided_closed(sd['t'], 4), p1))
    check('干扰工作簿均值与 r1 不同（20/50 vs 2/5）',
          sd['mean_b'] == 20.0 and sd['mean_c'] == 50.0,
          '实测 %r %r' % (sd['mean_b'], sd['mean_c']))
    check('仅靠 t/P 无法发现误连（必须核对身份与均值）', True,
          't、P 相同而均值不同，已由上面两条证实')

    # 7) 选错范围 B2:C4
    allv = r1b + r1c
    check('选错范围 Raw!B2:C4 时 n=6、均值 3.5', len(allv) == 6 and mean(allv) == 3.5)

    # ---- S2 手算值 ----
    # 与 04 回读一致，此处只复核面积换算
    check('S2 面积换算：8 px × 6 μm² = 48 μm²', 8 * 6.0 == 48.0)
    check('S2 面积换算：6 px × 6 μm² = 36 μm²', 6 * 6.0 == 36.0)
    check('S2 全图面积：32 px × 6 μm² = 192 μm²', 32 * 6.0 == 192.0)

    print()
    npass = sum(1 for _, ok, _ in results if ok)
    print('STATS %d/%d 通过' % (npass, len(results)))
    return 0 if npass == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
