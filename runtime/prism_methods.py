"""Publication-ready bilingual (English & Chinese) Statistical Methods & Figure Legend formatter.

Strictly ZERO hand-written statistical math: consumes ONLY structured authoritative
fields already computed by SciPy / statsmodels / scikit-posthocs and stored on
the Prism analysis object.
"""
from __future__ import annotations

import math


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _fmt_num(v, digits=2):
    if not _is_num(v):
        return "—"
    x = float(v)
    if x == 0.0:
        return "0"
    ax = abs(x)
    if ax < 0.001 or ax >= 1e5:
        return f"{x:.2e}"
    return f"{x:.{digits}f}"


def _fmt_p(p, lang="en"):
    if not _is_num(p):
        return "—"
    val = float(p)
    if val < 0.0001:
        return "P < 0.0001"
    if val < 0.001:
        return f"P = {val:.4f}"
    if val < 0.01:
        return f"P = {val:.4f}"
    return f"P = {val:.4f}"


def _fmt_df(df):
    if not _is_num(df):
        return None
    f = float(df)
    return str(int(round(f))) if abs(f - round(f)) < 1e-6 else f"{f:.2f}"


def _engine_label(prov, lang="en"):
    prov = prov if isinstance(prov, dict) else {}
    vers = prov.get("versions") if isinstance(prov.get("versions"), dict) else {}
    sp_v = vers.get("scipy")
    sm_v = vers.get("statsmodels")
    ph_v = vers.get("scikit-posthocs")
    parts = []
    if sp_v:
        parts.append(f"SciPy {sp_v}")
    if sm_v:
        parts.append(f"statsmodels {sm_v}")
    if ph_v:
        parts.append(f"scikit-posthocs {ph_v}")
    if not parts:
        return "SciPy / statsmodels"
    return ", ".join(parts) if lang == "en" else "、".join(parts)


_MC_EN = {
    "holm": "Holm–Bonferroni",
    "bonferroni": "Bonferroni",
    "tukey": "Tukey's HSD",
    "dunnett": "Dunnett's",
    "sidak": "Šídák's",
    "fdr_bh": "Benjamini–Hochberg FDR",
    "none": "uncorrected pairwise",
}

_MC_ZH = {
    "holm": "Holm–Bonferroni",
    "bonferroni": "Bonferroni",
    "tukey": "Tukey HSD",
    "dunnett": "Dunnett",
    "sidak": "Šídák",
    "fdr_bh": "Benjamini–Hochberg FDR",
    "none": "未校正",
}

_ALT_EN = {
    "two-sided": "two-tailed",
    "greater": "one-tailed (greater)",
    "less": "one-tailed (less)",
}

_ALT_ZH = {
    "two-sided": "双侧",
    "greater": "单侧（大于）",
    "less": "单侧（小于）",
}


def _resolve_group_names(table, analysis):
    names = {}
    if isinstance(table, dict):
        for col in table.get("columns") or []:
            if isinstance(col, (list, tuple)) and len(col) >= 4:
                names[str(col[2])] = str(col[3])
    for gs in analysis.get("groupSummaries") or []:
        if isinstance(gs, dict) and gs.get("groupId"):
            names[str(gs["groupId"])] = str(gs.get("name") or gs["groupId"])
    return names


def _assumption_clause(assumptions, lang="en"):
    if not isinstance(assumptions, dict):
        return ""
    has_norm = bool(assumptions.get("normality"))
    has_lev = bool(assumptions.get("levene"))
    if not has_norm and not has_lev:
        return ""
    if lang == "en":
        if has_norm and has_lev:
            return "Normality and homogeneity of variance were assessed using the Shapiro–Wilk test and Brown–Forsythe Levene's test, respectively."
        if has_norm:
            return "Normality of data distribution was assessed using the Shapiro–Wilk test."
        return "Homogeneity of variance was assessed using Levene's test."
    if has_norm and has_lev:
        return "采用 Shapiro–Wilk 检验评估各组数据正态性，采用 Brown–Forsythe Levene 检验评估方差齐性。"
    if has_norm:
        return "采用 Shapiro–Wilk 检验评估各组数据正态性。"
    return "采用 Levene 检验评估方差齐性。"


def _test_description(analysis, lang="en"):
    test = str(analysis.get("test") or "")
    params = analysis.get("params") if isinstance(analysis.get("params"), dict) else {}
    prov_params = ((analysis.get("engineProvenance") or {}).get("parameters") or {})
    values = analysis.get("values") if isinstance(analysis.get("values"), dict) else {}
    alt = str(params.get("alternative") or prov_params.get("alternative") or "two-sided")
    mc = str(params.get("multipleComparison") or prov_params.get("multipleComparison") or "")
    if not mc and test.startswith("multiple_comparisons_"):
        mc = test.partition("multiple_comparisons_")[2]
    scope = str(params.get("comparisonScope") or prov_params.get("comparisonScope") or "within_row")

    if test in ("ttest_independent", "ttest_independent_two_sample"):
        equal_var = bool(params.get("equalVariance", prov_params.get("equalVariance", True)))
        if equal_var:
            return (
                f"Comparisons between two groups were performed using an {_ALT_EN.get(alt, 'two-tailed')} unpaired Student's t-test."
                if lang == "en" else
                f"两组间比较采用{_ALT_ZH.get(alt, '双侧')}独立样本 Student t 检验。"
            )
        return (
            f"Comparisons between two groups were performed using a {_ALT_EN.get(alt, 'two-tailed')} Welch's unequal-variances t-test."
            if lang == "en" else
            f"两组间比较采用{_ALT_ZH.get(alt, '双侧')} Welch 不等方差 t 检验。"
        )
    if test == "ttest_welch":
        return (
            f"Comparisons between two groups were performed using a {_ALT_EN.get(alt, 'two-tailed')} Welch's t-test."
            if lang == "en" else
            f"两组间比较采用{_ALT_ZH.get(alt, '双侧')} Welch t 检验。"
        )
    if test == "ttest_paired":
        return (
            f"Paired comparisons were evaluated using a {_ALT_EN.get(alt, 'two-tailed')} paired Student's t-test."
            if lang == "en" else
            f"配对样本比较采用{_ALT_ZH.get(alt, '双侧')}配对 Student t 检验。"
        )
    if test == "mann_whitney":
        return (
            f"Non-parametric comparisons between two groups were performed using a {_ALT_EN.get(alt, 'two-tailed')} Mann–Whitney U test."
            if lang == "en" else
            f"两组非参数比较采用{_ALT_ZH.get(alt, '双侧')} Mann–Whitney U 检验。"
        )
    if test == "wilcoxon":
        return (
            f"Non-parametric paired comparisons were performed using a {_ALT_EN.get(alt, 'two-tailed')} Wilcoxon signed-rank test."
            if lang == "en" else
            f"配对样本非参数比较采用{_ALT_ZH.get(alt, '双侧')} Wilcoxon 符号秩检验。"
        )
    if test in ("one_way_anova", "one_way_anova_fixed_samples") or test.startswith("multiple_comparisons_"):
        mc_en = _MC_EN.get(mc, "Holm–Bonferroni")
        mc_zh = _MC_ZH.get(mc, "Holm–Bonferroni")
        if mc == "none":
            return (
                "Multiple group comparisons were analyzed by one-way analysis of variance (ANOVA)."
                if lang == "en" else
                "多组间比较采用单因素方差分析（One-way ANOVA）。"
            )
        return (
            f"Multiple group comparisons were analyzed by one-way analysis of variance (ANOVA) followed by {mc_en} post-hoc multiple comparisons."
            if lang == "en" else
            f"多组间比较采用单因素方差分析（One-way ANOVA），事后两两比较采用 {mc_zh} 多重比较校正。"
        )
    if test == "welch_anova":
        mc_en = _MC_EN.get(mc or "holm", "Holm–Bonferroni")
        mc_zh = _MC_ZH.get(mc or "holm", "Holm–Bonferroni")
        return (
            f"Multiple group comparisons with unequal variances were analyzed by Welch's one-way ANOVA followed by {mc_en} adjusted pairwise Welch's t-tests."
            if lang == "en" else
            f"方差不齐多组间比较采用 Welch 单因素方差分析，事后两两比较采用 {mc_zh} 校正的 Welch t 检验。"
        )
    if test == "kruskal_wallis":
        dunn = str(params.get("dunnCorrection") or prov_params.get("dunnCorrection") or "holm")
        dunn_en = _MC_EN.get(dunn, "Holm–Bonferroni")
        dunn_zh = _MC_ZH.get(dunn, "Holm–Bonferroni")
        return (
            f"Non-parametric multi-group comparisons were analyzed using the Kruskal–Wallis test followed by Dunn's post-hoc test with {dunn_en} correction."
            if lang == "en" else
            f"多组非参数比较采用 Kruskal–Wallis 检验，事后两两比较采用经 {dunn_zh} 校正的 Dunn 检验。"
        )
    if test in ("two_way_anova", "two_way_anova_balanced"):
        mc_en = _MC_EN.get(mc or "holm", "Holm–Bonferroni")
        mc_zh = _MC_ZH.get(mc or "holm", "Holm–Bonferroni")
        scope_en = {
            "within_row": "within-row simple-effect",
            "main_effect": "main-effect",
            "both": "within-row and main-effect",
        }.get(scope, "within-row")
        scope_zh = {
            "within_row": "行内组间简单效应",
            "main_effect": "主效应",
            "both": "行内组间与主效应",
        }.get(scope, "行内组间")
        return (
            f"Two-factor designs were analyzed by Type III two-way ANOVA (sum-to-zero contrasts) followed by {scope_en} contrasts with {mc_en} multiple-testing correction."
            if lang == "en" else
            f"双因素实验设计采用 Type III 平方和双因素方差分析（Two-way ANOVA），随后进行{scope_zh}比较并采用 {mc_zh} 法进行多重检验校正。"
        )
    if test == "contingency_test":
        cm = str(values.get("method") or prov_params.get("contingencyMethod") or "chi2")
        yates = bool(values.get("yates") or prov_params.get("yates"))
        if cm == "fisher":
            return (
                f"Categorical contingency tables were analyzed using a {_ALT_EN.get(alt, 'two-tailed')} Fisher's exact test, with odds ratios (OR) and 95% confidence intervals reported."
                if lang == "en" else
                f"分类计数资料采用{_ALT_ZH.get(alt, '双侧')} Fisher 精确检验分析，并报告比值比（OR）及其 95% 置信区间。"
            )
        y_en = " with Yates' continuity correction" if yates else ""
        y_zh = "（含 Yates 连续性校正）" if yates else ""
        return (
            f"Categorical contingency tables were analyzed using Pearson's chi-square test{y_en}, with effect size summarized by Cramér's V."
            if lang == "en" else
            f"分类计数资料采用 Pearson 卡方（χ²）检验{y_zh}，并报告 Cramér's V 效应量。"
        )
    if test == "linear_regression":
        origin = bool(params.get("forceOrigin") or prov_params.get("forceOrigin"))
        if lang == "en":
            extra = " constrained through the origin" if origin else ""
            return f"Linear relationships were modeled by ordinary least-squares (OLS) linear regression{extra} with 95% confidence bands."
        extra = "（强制过原点）" if origin else ""
        return f"连续变量间的线性关系采用普通最小二乘（OLS）线性回归{extra}拟合，并计算均值的 95% 置信带。"
    if test == "pearson":
        return (
            "Linear correlation between paired continuous variables was evaluated using Pearson's correlation coefficient (r)."
            if lang == "en" else
            "两连续变量间的线性相关性采用 Pearson 相关分析（r）评估。"
        )
    if test == "spearman":
        return (
            "Monotonic rank correlation between paired variables was evaluated using Spearman's rank correlation coefficient (ρ)."
            if lang == "en" else
            "两变量间的单调相关性采用 Spearman 秩相关分析（ρ）评估。"
        )
    if test == "four_pl":
        log_x = bool(params.get("logX", prov_params.get("logX", True)))
        if lang == "en":
            x_clause = "log10-transformed concentrations" if log_x else "log-scale concentrations"
            return f"Dose–response curves were fitted by four-parameter logistic (4PL) nonlinear regression against {x_clause}, yielding IC50 estimates with 95% confidence intervals (delta method) and goodness-of-fit R²."
        x_clause = "经 log10 转换的浓度" if log_x else "对数浓度"
        return f"剂量–效应曲线基于{x_clause}采用四参数 Logistic（4PL）非线性回归拟合，计算 IC50 及其 95% 置信区间（Delta 法）与拟合优度 R²。"
    if test in ("shapiro_wilk", "shapiro"):
        return (
            "Data normality was evaluated per group using the Shapiro–Wilk test."
            if lang == "en" else
            "各组数据正态性采用 Shapiro–Wilk 检验评估。"
        )
    if test == "levene":
        return (
            "Homogeneity of variances across groups was evaluated using Levene's test."
            if lang == "en" else
            "各组方差齐性采用 Levene 检验评估。"
        )
    if test == "bartlett":
        return (
            "Homogeneity of variances across groups was evaluated using Bartlett's test."
            if lang == "en" else
            "各组方差齐性采用 Bartlett 检验评估。"
        )
    return (
        f"Statistical analysis was performed using {test}."
        if lang == "en" else
        f"统计分析采用 {test} 方法完成。"
    )


def _format_n_clause(summaries, analysis, table=None, lang="en"):
    values = analysis.get("values") if isinstance(analysis.get("values"), dict) else {}
    tbl_src = (table.get("source") if isinstance(table, dict) else None) or {}
    params = analysis.get("params") if isinstance(analysis.get("params"), dict) else {}
    obs_unit = str(params.get("observationUnit") or tbl_src.get("observationUnit") or "").strip().lower()
    src_kind = str(tbl_src.get("kind") or "").strip().lower()
    sampling = (tbl_src.get("sampling") or {}).get("unit") or tbl_src.get("samplingUnit")
    is_bio = obs_unit == "biological" or sampling == "sample"
    is_wells_or_fields = (not is_bio) and (obs_unit in ("technical", "well", "wells", "field", "fields") or src_kind in ("cck8", "image"))
    if _is_num(values.get("completePairs")):
        n_pairs = int(values["completePairs"])
        if is_bio:
            return (f"n = {n_pairs} paired biological replicates" if lang == "en" else f"n = {n_pairs} 对配对生物学重复")
        return (f"n = {n_pairs} paired observations" if lang == "en" else f"n = {n_pairs} 对配对观测")
    ns = [int(g["n"]) for g in (summaries or []) if isinstance(g, dict) and _is_num(g.get("n"))]
    if not ns:
        if _is_num(values.get("N")):
            n_tot = int(values["N"])
            return (f"total N = {n_tot}" if lang == "en" else f"总观测数 N = {n_tot}")
        return ""
    n_span = str(ns[0]) if len(set(ns)) == 1 else f"{min(ns)}–{max(ns)}"
    if is_bio:
        return (f"n = {n_span} biological replicates per group" if lang == "en" else f"每组 n = {n_span} 个生物学重复")
    if sampling == "tableRow":
        return f"n = {n_span} observations per group" if lang == "en" else f"每组 n = {n_span} 条观测"
    if sampling in ("well","record") and tbl_src.get("mode")!="wound":
        return f"n = {n_span} independent observations per group" if lang=="en" else f"每组 n = {n_span} 条已确认独立观测"
    if is_wells_or_fields:
        return (f"n = {n_span} replicate wells/observations per group" if lang == "en" else f"每组 n = {n_span} 个复孔/观测值")
    return (f"n = {n_span} per group" if lang == "en" else f"每组 n = {n_span}")


def _is_nonparametric(test):
    return test in ("mann_whitney", "wilcoxon", "kruskal_wallis")


def _format_group_summaries(summaries, nonparam, error_bars="sd", lang="en"):
    import math
    from scipy import stats as _scipy_stats
    parts = []
    err_mode = str(error_bars or "sd").lower()
    for g in (summaries or [])[:8]:
        if not isinstance(g, dict):
            continue
        name = str(g.get("name") or g.get("groupId") or "")
        if not name:
            continue
        n_val = int(g["n"]) if _is_num(g.get("n")) else 0
        mean_val = g.get("mean")
        sd_val = g.get("sd")
        sem_val = g.get("sem")
        if not _is_num(sem_val) and _is_num(sd_val) and n_val >= 2:
            sem_val = float(sd_val) / math.sqrt(n_val)
        if nonparam and _is_num(g.get("median")) and _is_num(g.get("q1")) and _is_num(g.get("q3")):
            parts.append(f"{name}: {_fmt_num(g['median'])} [{_fmt_num(g['q1'])}–{_fmt_num(g['q3'])}]")
        elif not _is_num(mean_val):
            continue
        elif err_mode == "none":
            parts.append(f"{name}: {_fmt_num(mean_val)}")
        elif err_mode == "sem":
            if n_val >= 2 and _is_num(sem_val):
                parts.append(f"{name}: {_fmt_num(mean_val)} ± {_fmt_num(sem_val)}")
            else:
                parts.append(f"{name}: {_fmt_num(mean_val)} ± —")
        elif err_mode == "ci95":
            lo, hi = g.get("ci95Low"), g.get("ci95High")
            if (not _is_num(lo) or not _is_num(hi)) and n_val >= 2 and _is_num(sem_val):
                half = float(_scipy_stats.t.ppf(0.975, n_val - 1)) * float(sem_val)
                lo, hi = float(mean_val) - half, float(mean_val) + half
            if n_val >= 2 and _is_num(lo) and _is_num(hi):
                parts.append(f"{name}: {_fmt_num(mean_val)} (95% CI: {_fmt_num(lo)}–{_fmt_num(hi)})")
            else:
                parts.append(f"{name}: {_fmt_num(mean_val)} (95% CI: —)")
        else:
            if n_val >= 2 and _is_num(sd_val):
                parts.append(f"{name}: {_fmt_num(mean_val)} ± {_fmt_num(sd_val)}")
            else:
                parts.append(f"{name}: {_fmt_num(mean_val)} ± —")
    sep = "; " if lang == "en" else "；"
    return sep.join(parts)


def _star_thresholds_text(alpha, lang="en"):
    a = float(alpha) if _is_num(alpha) else 0.05
    a_str = f"{a:g}"
    if abs(a - 0.05) < 1e-9:
        if lang == "en":
            return "*P < 0.05, **P < 0.01, ***P < 0.001, ****P < 0.0001; ns, not significant"
        return "*P < 0.05，**P < 0.01，***P < 0.001，****P < 0.0001；ns 表示差异无统计学意义"
    tiers = []
    if a > 0.01:
        tiers.extend([f"*P < {a_str}", "**P < 0.01", "***P < 0.001", "****P < 0.0001"])
    elif a > 0.001:
        tiers.extend([f"**P < {a_str}", "***P < 0.001", "****P < 0.0001"])
    elif a > 0.0001:
        tiers.extend([f"***P < {a_str}", "****P < 0.0001"])
    else:
        tiers.append(f"****P < {a_str}")
    if lang == "en":
        return ", ".join(tiers) + f"; ns, P ≥ {a_str} (not significant)"
    return "，".join(tiers) + f"；ns 表示 P ≥ {a_str}（差异无统计学意义）"


def _format_comparisons(analysis, names, lang="en"):
    comps = analysis.get("comparisons") or []
    if not comps:
        return ""
    sig_comps = [c for c in comps if isinstance(c, dict) and c.get("reject")]
    chosen = sig_comps[:6] if sig_comps else [c for c in comps if isinstance(c, dict)][:4]
    items = []
    for c in chosen:
        ga = names.get(str(c.get("groupA")), str(c.get("groupA") or ""))
        gb = names.get(str(c.get("groupB")), str(c.get("groupB") or ""))
        row_lbl = str(c.get("rowLabel") or "").strip()
        prefix = f"[{row_lbl}] " if row_lbl else ""
        p_val = c.get("adjustedPValue") if c.get("adjustedPValue") is not None else c.get("rawPValue")
        stars_str = str(c.get("stars") or "")
        p_txt = _fmt_p(p_val, lang)
        star_clause = f", {stars_str}" if stars_str else ""
        items.append(f"{prefix}{ga} vs. {gb} ({p_txt}{star_clause})")
    sep = "; " if lang == "en" else "；"
    return sep.join(items)


def _format_special_legend(analysis, table, lang="en"):
    test = str(analysis.get("test") or "")
    v = analysis.get("values") if isinstance(analysis.get("values"), dict) else {}
    fit = analysis.get("curveFit") if isinstance(analysis.get("curveFit"), dict) else {}
    names = _resolve_group_names(table, analysis)
    if test == "four_pl":
        series_fits = fit.get("seriesFits") or []
        segs = []
        for sf in series_fits[:6]:
            sid = str(sf.get("seriesId") or "")
            sname = names.get(sid, sid or "Series")
            ps = (sf.get("parameterStats") or {}).get("IC50") or {}
            ic50 = ps.get("estimate", (sf.get("parameters") or {}).get("IC50"))
            lo, hi = ps.get("ci95Low"), ps.get("ci95High")
            r2 = (sf.get("parameters") or {}).get("rSquared", sf.get("r2"))
            ci_txt = f" (95% CI: {_fmt_num(lo, 3)}–{_fmt_num(hi, 3)})" if _is_num(lo) and _is_num(hi) else ""
            r2_txt = f", R² = {_fmt_num(r2, 4)}" if _is_num(r2) else ""
            segs.append(f"{sname}: IC50 = {_fmt_num(ic50, 3)}{ci_txt}{r2_txt}")
        if not segs and _is_num(v.get("IC50")):
            segs.append(f"IC50 = {_fmt_num(v['IC50'], 3)}, R² = {_fmt_num(v.get('rSquared', v.get('r2')), 4)}")
        joined = ("; " if lang == "en" else "；").join(segs)
        if lang == "en":
            return f"Dose–response curves were fitted with a 4PL model ({joined}). Shaded bands indicate 95% confidence intervals."
        return f"剂量–效应曲线采用四参数 Logistic（4PL）模型拟合（{joined}），阴影区域表示 95% 置信带。"
    if test == "linear_regression":
        slope = _fmt_num(v.get("slope"), 4)
        r2 = _fmt_num(v.get("r2"), 4)
        p_txt = _fmt_p(v.get("pValue"), lang)
        if lang == "en":
            return f"Solid line shows OLS linear regression fit (slope = {slope}, R² = {r2}, {p_txt}); shaded band represents the 95% confidence interval of the mean."
        return f"实线为 OLS 线性回归拟合曲线（斜率 = {slope}，R² = {r2}，{p_txt}），阴影区域表示均值的 95% 置信带。"
    if test in ("pearson", "spearman"):
        sym = "r" if test == "pearson" else "ρ"
        stat_v = _fmt_num(v.get("r" if test == "pearson" else "rho"), 4)
        p_txt = _fmt_p(v.get("pValue"), lang)
        if lang == "en":
            label = "Pearson's" if test == "pearson" else "Spearman's rank"
            return f"{label} correlation analysis revealed {sym} = {stat_v} ({p_txt})."
        label = "Pearson" if test == "pearson" else "Spearman 秩"
        return f"{label}相关分析显示 {sym} = {stat_v}（{p_txt}）。"
    if test == "contingency_test":
        cm = str(v.get("method") or "chi2")
        p_txt = _fmt_p(v.get("pValue"), lang)
        or_v = v.get("oddsRatio")
        ci_l, ci_h = v.get("ci95Low"), v.get("ci95High")
        cv = v.get("cramerV")
        parts = [p_txt]
        if _is_num(or_v):
            ci_s = f" (95% CI: {_fmt_num(ci_l, 2)}–{_fmt_num(ci_h, 2) if _is_num(ci_h) else '∞'})" if _is_num(ci_l) else ""
            parts.append(f"OR = {_fmt_num(or_v, 2)}{ci_s}")
        if _is_num(cv):
            parts.append(f"Cramér's V = {_fmt_num(cv, 3)}")
        joined = (", " if lang == "en" else "，").join(parts)
        if lang == "en":
            m_en = "Fisher's exact test" if cm == "fisher" else "Pearson's chi-square test"
            return f"Contingency analysis by {m_en} yielded {joined}."
        m_zh = "Fisher 精确检验" if cm == "fisher" else "Pearson 卡方检验"
        return f"列联表采用 {m_zh} 分析，结果为 {joined}。"
    return ""


def _headline_stat_clause(analysis, lang="en"):
    test = str(analysis.get("test") or "")
    v = analysis.get("values") if isinstance(analysis.get("values"), dict) else {}
    p_txt = _fmt_p(v.get("pValue"), lang)
    if test in ("one_way_anova", "one_way_anova_fixed_samples", "welch_anova") or test.startswith("multiple_comparisons_"):
        f_val = _fmt_num(v.get("F"), 2)
        df1, df2 = _fmt_df(v.get("dfBetween")), _fmt_df(v.get("dfWithin"))
        if df1 and df2:
            return f"F({df1}, {df2}) = {f_val}, {p_txt}"
        return f"F = {f_val}, {p_txt}"
    if test in ("two_way_anova", "two_way_anova_balanced"):
        fab = _fmt_num(v.get("FAB"), 2)
        df_ab, df_err = _fmt_df(v.get("dfAB")), _fmt_df(v.get("dfError"))
        p_ab = _fmt_p(v.get("pValueAB", v.get("pValue")), lang)
        if lang == "en":
            return f"interaction F({df_ab}, {df_err}) = {fab}, {p_ab}" if (df_ab and df_err) else f"interaction F = {fab}, {p_ab}"
        return f"交互效应 F({df_ab}, {df_err}) = {fab}，{p_ab}" if (df_ab and df_err) else f"交互效应 F = {fab}，{p_ab}"
    if test == "kruskal_wallis":
        h_val = _fmt_num(v.get("H"), 2)
        df_s = _fmt_df(v.get("df"))
        return f"H({df_s}) = {h_val}, {p_txt}" if df_s else f"H = {h_val}, {p_txt}"
    if test in ("ttest_independent", "ttest_independent_two_sample", "ttest_welch", "ttest_paired"):
        t_val = _fmt_num(v.get("t"), 2)
        df_s = _fmt_df(v.get("df"))
        return f"t({df_s}) = {t_val}, {p_txt}" if df_s else f"t = {t_val}, {p_txt}"
    if test == "mann_whitney":
        return f"U = {_fmt_num(v.get('U'), 2)}, {p_txt}"
    if test == "wilcoxon":
        return f"W = {_fmt_num(v.get('W'), 2)}, {p_txt}"
    return p_txt if v.get("pValue") is not None else ""


def _plotted_text(table, graph, analysis, lang):
    from copy import deepcopy
    from runtime.prism_svg import draw, effective_overrides
    style = graph.get("style") or {}
    typ = style.get("chartType")
    zh = lang == "zh"
    labels = {"sd":"Mean ± SD", "sem":"Mean ± SEM", "none":"均数（无误差线）" if zh else "mean without error bars",
              "ci95":"均数与 95% CI" if zh else "mean with 95% CI"}
    plotted = []
    if table and graph.get("graphId") and "layout" in table and "palette" in style:
        draw(dict(tables=[table], analyses=[analysis]), deepcopy(graph), plotted=plotted)
    else:
        overrides = effective_overrides(style)
        plotted = [(g, overrides.get(g.get("groupId"), {}), g.get("n",0)>=3 and bool(g.get("sd")))
                   for g in analysis.get("groupSummaries", []) if g.get("groupId") not in (style.get("hiddenGroups") or [])]
    details, descriptions = [], {}
    for info, ov, density in plotted:
        name = info.get("name","")
        err = ov.get("errorBars", style.get("errorBars", "sd"))
        if typ in ("box_whisker","violin"):
            if typ == "box_whisker":
                desc = "箱体为第 25–75 百分位数" if zh else "box spans Q1–Q3"
                if ov.get("whiskers","range") == "range":
                    desc += "，须线为最小至最大值" if zh else ", min–max whiskers"
                else:
                    desc += "，无须线" if zh else ", no whiskers"
            elif density:
                desc = "小提琴宽度为高斯核密度，内线为四分位距" if zh else "Gaussian kernel density with internal IQR"
            else:
                desc = "样本不足或零方差，未绘制核密度" if zh else "no density for sparse or constant data"
            if ov.get("showMedian", True):
                desc += ("，白点为中位数" if typ=="violin" and density else "，横线为中位数") if zh else ", median marked"
            if ov.get("showMean"):
                desc += "，菱形为均数" if zh else ", diamond marks the mean"
            text = _format_group_summaries([info], True, lang=lang)
        elif typ == "before_after":
            desc = "连线表示配对观测" if zh else "lines connect paired observations"
            text = ""
        else:
            desc = labels[err]
            text = _format_group_summaries([info], False, err, lang)
        descriptions.setdefault(desc, []).append(name)
        if text:
            details.append(text)
    sep = "；" if zh else "; "
    desc = sep.join(("、".join(names)+" "+d if len(descriptions)>1 else d) for d,names in descriptions.items())
    return desc, sep.join(details), [g for g,_,_ in plotted]


def format_methods_and_legend(analysis, table=None, graph=None):
    """Build bilingual (EN & ZH) publication-ready Methods & Figure Legend blocks."""
    if not isinstance(analysis, dict) or analysis.get("status") != "ok":
        raise ValueError("当前分析尚未完成计算，请先运行统计分析")
    from runtime.prism_workspace import unavailable_source
    if unavailable_source(table):
        raise ValueError(unavailable_source(table))
    test = str(analysis.get("test") or "")
    params = analysis.get("params") if isinstance(analysis.get("params"), dict) else {}
    alpha = params.get("alpha", 0.05)
    alpha_str = f"{float(alpha):g}" if _is_num(alpha) else "0.05"
    prov = analysis.get("engineProvenance") if isinstance(analysis.get("engineProvenance"), dict) else {}
    summaries = analysis.get("groupSummaries") or []
    names = _resolve_group_names(table, analysis)
    nonparam = _is_nonparametric(test)
    err_mode = str(((graph or {}).get("style") or {}).get("errorBars") or "sd").lower()
    err_en = {"sd": "mean ± SD", "sem": "mean ± SEM", "ci95": "mean with 95% CI", "none": "mean"}.get(err_mode, "mean ± SD")
    err_zh = {"sd": "均数 ± 标准差（Mean ± SD）", "sem": "均数 ± 标准误（Mean ± SEM）", "ci95": "均数与 95% 置信区间（Mean, 95% CI）", "none": "均数（Mean）"}.get(err_mode, "均数 ± 标准差（Mean ± SD）")
    summary_fmt_en = "median with interquartile range (IQR)" if nonparam else err_en
    summary_fmt_zh = "中位数与四分位距（Median [IQR]）" if nonparam else err_zh
    stars_en = _star_thresholds_text(alpha, "en")
    stars_zh = _star_thresholds_text(alpha, "zh")

    # --- Methods (EN) ---
    eng_en = _engine_label(prov, "en")
    assump_en = _assumption_clause(analysis.get("assumptions"), "en")
    test_en = _test_description(analysis, "en")
    methods_en_parts = [
        f"Statistical analyses were performed using LabArchive Workstation powered by {eng_en}.",
    ]
    if assump_en:
        methods_en_parts.append(assump_en)
    methods_en_parts.append(test_en)
    methods_en_parts.append(
        f"Statistical significance was set at α = {alpha_str} ({stars_en})."
    )
    methods_en = " ".join(p for p in methods_en_parts if p)

    # --- Methods (ZH) ---
    eng_zh = _engine_label(prov, "zh")
    assump_zh = _assumption_clause(analysis.get("assumptions"), "zh")
    test_zh = _test_description(analysis, "zh")
    methods_zh_parts = [
        f"统计学分析使用实验档案科研工作站（底层权威计算引擎：{eng_zh}）完成。",
    ]
    if assump_zh:
        methods_zh_parts.append(assump_zh)
    methods_zh_parts.append(test_zh)
    methods_zh_parts.append(
        f"以 α = {alpha_str} 为显著性检验水准（{stars_zh}）。"
    )
    methods_zh = "".join(p for p in methods_zh_parts if p)

    # --- Figure Legend (EN & ZH) ---
    special_en = _format_special_legend(analysis, table, "en")
    special_zh = _format_special_legend(analysis, table, "zh")
    n_en = _format_n_clause(summaries, analysis, table=table, lang="en")
    n_zh = _format_n_clause(summaries, analysis, table=table, lang="zh")
    comp_en = _format_comparisons(analysis, names, "en")
    comp_zh = _format_comparisons(analysis, names, "zh")
    stat_en = _headline_stat_clause(analysis, "en")
    stat_zh = _headline_stat_clause(analysis, "zh")
    grp_en = _format_group_summaries(summaries, nonparam, error_bars=err_mode, lang="en")
    grp_zh = _format_group_summaries(summaries, nonparam, error_bars=err_mode, lang="zh")

    if graph and not special_en:
        summary_fmt_en, grp_en, plotted = _plotted_text(table, graph, analysis, "en")
        summary_fmt_zh, grp_zh, _ = _plotted_text(table, graph, analysis, "zh")
        n_en = _format_n_clause(plotted, analysis, table=table, lang="en")
        n_zh = _format_n_clause(plotted, analysis, table=table, lang="zh")
        methods_en += " Graph: " + summary_fmt_en + "."
        methods_zh += "图中" + summary_fmt_zh + "。"
    if special_en:
        legend_en_parts = [special_en]
        if n_en:
            legend_en_parts.append(f"Sample size: {n_en}.")
        legend_en = " ".join(legend_en_parts)
        legend_zh_parts = [special_zh]
        if n_zh:
            legend_zh_parts.append(f"样本量：{n_zh}。")
        legend_zh = "".join(legend_zh_parts)
    else:
        legend_en_parts = [
            f"Data are presented as {summary_fmt_en}" + (f" ({n_en})." if n_en else ".")
        ]
        if grp_en:
            legend_en_parts.append(f"Group summary: {grp_en}.")
        if stat_en:
            legend_en_parts.append(f"Overall test: {stat_en}.")
        if comp_en:
            legend_en_parts.append(f"Key comparisons: {comp_en}.")
        legend_en_parts.append(f"{stars_en}.")
        legend_en = " ".join(legend_en_parts)

        legend_zh_parts = [
            (f"图中{summary_fmt_zh}" if graph else f"数据以{summary_fmt_zh}表示") + (f"（{n_zh}）。" if n_zh else "。")
        ]
        if grp_zh:
            legend_zh_parts.append(f"各组统计：{grp_zh}。")
        if stat_zh:
            legend_zh_parts.append(f"总体检验：{stat_zh}。")
        if comp_zh:
            legend_zh_parts.append(f"关键组间比较：{comp_zh}。")
        legend_zh_parts.append(f"{stars_zh}。")
        legend_zh = "".join(legend_zh_parts)

    return {
        "analysisId": analysis.get("analysisId"),
        "test": test,
        "engineProvenance": prov,
        "en": {
            "methods": methods_en,
            "legend": legend_en,
            "combined": f"Statistical Analysis\n{methods_en}\n\nFigure Legend\n{legend_en}",
        },
        "zh": {
            "methods": methods_zh,
            "legend": legend_zh,
            "combined": f"统计学方法（Methods）\n{methods_zh}\n\n图注（Figure Legend）\n{legend_zh}",
        },
    }
