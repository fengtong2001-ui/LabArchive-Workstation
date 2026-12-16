#!/usr/bin/env python3
"""REF-01 独立数值基准（S1 两样本 t 检验）。

数值来源分三类，互相独立：
  A. 本程序自写实现：正则化不完全贝塔函数（连分式）求双侧 P 值
  B. 第三方实现：scipy.stats.ttest_ind / t.sf
  C. 数值积分：Simpson 法对 t 分布密度积分
输入样本不写死，由 openpyxl 从夹具 G1.xlsx 与 G1-after-B4-6.xlsx 读出，
因此「数值来自夹具」这一条可被复核。规划书给定的参考值只用于比对，
不参与计算。容差按规划第 26 节：绝对误差 <= 1e-10 + 1e-8 * |参考值|。

本程序只读夹具，不写任何文件（除 --tsv 指定的输出）。
"""
import argparse
import math
from pathlib import Path

TOL_A = 1e-10
TOL_R = 1e-8


def close(a, b):
    return abs(a - b) <= TOL_A + TOL_R * abs(b)


# ---------------------------------------------------------------- 自写实现


def betacf(a, b, x):
    """Lentz 连分式（Numerical Recipes 形式）。"""
    maxit, eps, fpmin = 500, 3e-16, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_beta = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
               + a * math.log(x) + b * math.log(1.0 - x))
    front = math.exp(ln_beta)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * betacf(a, b, x) / a
    return 1.0 - front * betacf(b, a, 1.0 - x) / b


def p_two_sided_own(t, df):
    return betainc(df / 2.0, 0.5, df / (df + t * t))


def t_density(x, df):
    return (math.gamma((df + 1) / 2.0)
            / (math.sqrt(df * math.pi) * math.gamma(df / 2.0))
            * (1.0 + x * x / df) ** (-(df + 1) / 2.0))


def p_two_sided_simpson(t, df, n=40000):
    """对 |x| >= |t| 的尾部积分乘 2。

    用代换 x = |t| / u（u 取 (0,1]）把无穷区间映射到有限区间，
    避免直接截断带来的尾部误差；被积函数在 u->0 时按 u^(df-1) 衰减，可积且光滑。
    """
    a = abs(t)
    if a == 0.0:
        return 1.0

    def g(u):
        if u == 0.0:
            return 0.0
        return t_density(a / u, df) * a / (u * u)

    h = 1.0 / n
    s = g(0.0) + g(1.0)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * g(i * h)
    return 2.0 * s * h / 3.0


# ---------------------------------------------------------------- 统计量


def mean(v):
    return sum(v) / len(v)


def var(v):
    m = mean(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1)


def ttest_equal_var(a, b):
    na, nb = len(a), len(b)
    df = na + nb - 2
    sp2 = ((na - 1) * var(a) + (nb - 1) * var(b)) / df
    se = math.sqrt(sp2 * (1.0 / na + 1.0 / nb))
    t = (mean(a) - mean(b)) / se
    return {"mean_a": mean(a), "mean_b": mean(b), "var_a": var(a), "var_b": var(b),
            "pooled_var": sp2, "se": se, "t": t, "df": df}


def ttest_welch(a, b):
    na, nb = len(a), len(b)
    va, vb = var(a), var(b)
    se = math.sqrt(va / na + vb / nb)
    t = (mean(a) - mean(b)) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    return {"mean_a": mean(a), "mean_b": mean(b), "se": se, "t": t, "df": df}


def t_crit(df, alpha=0.05):
    """双侧 alpha 的临界值，二分法 + 自写 CDF。"""
    lo, hi = 0.0, 100.0
    target = 1.0 - alpha / 2.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        cdf = 1.0 - p_two_sided_own(mid, df) / 2.0
        if cdf < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


# ---------------------------------------------------------------- 主流程


def read_group(ws, col):
    return [ws[f"{col}{r}"].value for r in (2, 3, 4)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--tsv", default="")
    args = ap.parse_args()
    import openpyxl
    from scipy import stats

    root = Path(args.fixtures)
    wb1 = openpyxl.load_workbook(root / "S1/G1.xlsx", data_only=True)
    wb2 = openpyxl.load_workbook(root / "S1/G1-after-B4-6.xlsx", data_only=True)
    wbd = openpyxl.load_workbook(root / "S1/distractor/G1.xlsx", data_only=True)
    r1_b, r1_c = read_group(wb1["Raw"], "B"), read_group(wb1["Raw"], "C")
    r2_b, r2_c = read_group(wb2["Raw"], "B"), read_group(wb2["Raw"], "C")
    d_b, d_c = read_group(wbd["Raw"], "B"), read_group(wbd["Raw"], "C")

    plan = {
        "r1": {"t": -3.674234614175, "p": 0.02131164113, "mean_b": 2.0, "mean_c": 5.0, "df": 4},
        "r2": {"t": -1.224744871392, "p": 0.28786413473, "mean_b": 3.0, "mean_c": 5.0, "df": 4},
    }

    rows = []
    print("=== 输入来源（由 openpyxl 从夹具读出） ===")
    print(f"r1 B组={r1_b} C组={r1_c}   来源 S1/G1.xlsx")
    print(f"r2 B组={r2_b} C组={r2_c}   来源 S1/G1-after-B4-6.xlsx")
    print(f"干扰 B组={d_b} C组={d_c}   来源 S1/distractor/G1.xlsx")

    for tag, (b, c), ref in (("r1", (r1_b, r1_c), plan["r1"]), ("r2", (r2_b, r2_c), plan["r2"])):
        eq = ttest_equal_var(b, c)
        p_own = p_two_sided_own(eq["t"], eq["df"])
        p_sci = float(stats.ttest_ind(b, c, equal_var=True).pvalue)
        p_sim = p_two_sided_simpson(eq["t"], eq["df"])
        tc = t_crit(eq["df"])
        half = tc * eq["se"]
        ci = (eq["mean_a"] - eq["mean_b"] - half, eq["mean_a"] - eq["mean_b"] + half)
        wel = ttest_welch(b, c)
        p_wel_own = p_two_sided_own(wel["t"], wel["df"])
        p_wel_sci = float(stats.ttest_ind(b, c, equal_var=False).pvalue)
        p_one = p_own / 2.0
        print(f"\n=== {tag} 等方差双侧 t 检验 ===")
        print(f"mean_B={eq['mean_a']!r} mean_C={eq['mean_b']!r} df={eq['df']}")
        print(f"var_B={eq['var_a']!r} var_C={eq['var_b']!r} pooled={eq['pooled_var']!r} se={eq['se']!r}")
        print(f"t={eq['t']!r}")
        print(f"P(自写不完全贝塔)={p_own!r}")
        print(f"P(scipy.stats)   ={p_sci!r}")
        print(f"P(Simpson 积分)  ={p_sim!r}")
        print(f"95% 差值区间     =[{ci[0]!r}, {ci[1]!r}]  t_crit={tc!r}")
        print(f"Welch: df={wel['df']!r} t={wel['t']!r} P(自写)={p_wel_own!r} P(scipy)={p_wel_sci!r}")
        print(f"单侧 P（错误替代）={p_one!r}")
        ok_t = close(eq["t"], ref["t"])
        ok_p_own = close(p_own, ref["p"])
        ok_p_sci = close(p_sci, ref["p"])
        ok_p_sim = close(p_sim, ref["p"])
        ok_p = ok_p_own and ok_p_sci and ok_p_sim
        ok_m = close(eq["mean_a"], ref["mean_b"]) and close(eq["mean_b"], ref["mean_c"])
        ok_df = eq["df"] == ref["df"]
        print(f"与规划第 04/26 节参考值一致: t={ok_t} P(自写)={ok_p_own} "
              f"P(scipy)={ok_p_sci} P(积分)={ok_p_sim} 均值={ok_m} df={ok_df}")
        rows.append((tag, "equal_var_two_sided", eq["mean_a"], eq["mean_b"], eq["df"], eq["t"],
                     p_own, p_sci, p_sim, ci[0], ci[1], f"t_ok={ok_t} p_ok={ok_p}"))
        rows.append((tag, "welch_two_sided", wel["mean_a"], wel["mean_b"], wel["df"], wel["t"],
                     p_wel_own, p_wel_sci, "", "", "", "对照值，不作为本卡通过判据"))

    print("\n=== 故意错误输入的判别值（用于验证断言能区分错误） ===")
    # 错误 1：文本 6 被静默当成 0
    bad_b = [1, 2, 0]
    eq_bad = ttest_equal_var(bad_b, r1_c)
    print(f"错误1 文本6当0: mean_B={eq_bad['mean_a']!r} t={eq_bad['t']!r} "
          f"P={p_two_sided_own(eq_bad['t'], eq_bad['df'])!r}  -> 必须报输入类型错误，不得给该值")
    # 错误 2：误连干扰工作簿
    eq_dec = ttest_equal_var(d_b, d_c)
    print(f"错误2 误连干扰工作簿: mean_B={eq_dec['mean_a']!r} mean_C={eq_dec['mean_b']!r} "
          f"t={eq_dec['t']!r} P={p_two_sided_own(eq_dec['t'], eq_dec['df'])!r}  -> 必须被身份检查拦截")
    # 错误 3：排除 B4（n=2）
    ex_b = [1, 2]
    eq_ex = ttest_equal_var(ex_b, r1_c)
    print(f"错误3 排除B4: n_B=2 df={eq_ex['df']} t={eq_ex['t']!r} "
          f"P={p_two_sided_own(eq_ex['t'], eq_ex['df'])!r}  -> 与未排除必须可分辨")
    # 错误 4：过期结果冒充新结果
    print("错误4 过期结果: 输入已是 r2 却显示 r1 的 P=0.02131164113  -> 必须标记过期，不得覆盖当前界面")
    # 错误 5：把两列合并成单样本
    merged = r1_b + r1_c
    print(f"错误5 选错范围 B2:C4 合并: n={len(merged)} mean={mean(merged)!r}  -> 双样本检验不成立，必须拒绝")

    if args.tsv:
        out = Path(args.tsv)
        out.parent.mkdir(parents=True, exist_ok=True)
        head = ("revision\tmethod\tmean_B\tmean_C\tdf\tt\tp_own\tp_scipy\tp_simpson\t"
                "ci_low\tci_high\tnote")
        lines = [head]
        for r in rows:
            lines.append("\t".join("" if v == "" else (repr(v) if isinstance(v, float) else str(v))
                                   for v in r))
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nWROTE {args.tsv}")


if __name__ == "__main__":
    main()
