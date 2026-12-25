"""Scientific runtime adapters. Return ordinary finite JSON numbers at RPC boundaries."""
import gc
from functools import lru_cache
from itertools import combinations
from math import sqrt
import numpy as np
import scipy
from scipy import stats
import statsmodels
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.oneway import anova_generic, anova_oneway
from statsmodels.formula.api import ols
from statsmodels.stats.anova import anova_lm
import scikit_posthocs as sp

# Move immutable scientific module objects out of cyclic GC traversal so
# statsmodels' internal gc.collect() in multipletests(method='holm') stays O(1).
gc.freeze()

VERSIONS = {"numpy": np.__version__, "scipy": scipy.__version__,
            "statsmodels": statsmodels.__version__, "scikit-posthocs": sp.__version__}


def provenance(method, **parameters):
    return dict(versions=VERSIONS.copy(), method=method, parameters=parameters)


def summary(values):
    x = np.asarray(values, dtype=float)
    if not x.size or not np.isfinite(x).all():
        raise ValueError("invalid_observations")
    n, m = len(x), float(np.mean(x))
    q1, med, q3 = np.percentile(x, [25, 50, 75]).tolist()
    sd = float(np.std(x, ddof=1)) if n > 1 else None
    sem = float(stats.sem(x)) if n > 1 else None
    h = float(stats.t.ppf(.975, n-1))*sem if n > 1 else None
    return dict(n=n, mean=m, sd=sd, sem=sem, median=med, q1=q1, q3=q3,
                ci95Low=m-h if n>1 else None, ci95High=m+h if n>1 else None)


def selection_stats(values):
    x = [v for v in values if type(v) in (int, float) and np.isfinite(v)]
    return dict(count=len(x), sum=float(np.sum(x)), mean=float(np.mean(x)) if x else 0,
                engineProvenance=provenance("numpy.sum/mean", missing="omit"))


def notebook(rows, controlGroup="", useFold=False):
    rows = [dict(r) for r in rows]
    for row in rows:
        d = row.get("internalValue")
        v = row["targetValue"]
        if not np.isfinite(v) or (d is not None and (not np.isfinite(d) or d <= 0)):
            raise ValueError("invalid_intensity")
        row["rawRatio"] = row["normalizedValue"] = v if d is None else v/d
    error = ""
    if useFold:
        controls = {}
        for key in dict.fromkeys(r["blotId"] for r in rows):
            vals = [r["rawRatio"] for r in rows if r["blotId"] == key and
                    not r.get("excluded") and r["group"] == controlGroup]
            if not vals:
                error = f"{key} 缺少未排除的对照组「{controlGroup}」样本，无法归 1"
                break
            controls[key] = float(np.mean(vals))
            if controls[key] <= 0:
                error = f"{key} 对照组「{controlGroup}」均值为 0，无法归 1"
                break
        if not error:
            for r in rows:
                r["normalizedValue"] /= controls[r["blotId"]]
    grouped = {}
    for r in rows:
        if not r.get("excluded"):
            grouped.setdefault(r["group"], []).append(r["normalizedValue"])
    groups = [dict(name=k, values=v, **summary(v)) for k,v in grouped.items()]
    for g in groups:
        g["sdUpper"] = g["mean"] + (g["sd"] or 0)
    return dict(rows=rows, groups=groups, error=error,
                engineProvenance=provenance("numpy.mean/std", ddof=1, useFold=useFold, controlGroup=controlGroup))


def ttest(x, y, equal=True, alpha=.05, alternative="two-sided"):
    result = stats.ttest_ind(x, y, equal_var=equal, alternative=alternative)
    if not np.isfinite(result.statistic):
        raise ValueError("zero_within_variance")
    ci = result.confidence_interval(1-alpha)
    return dict(mean1=float(np.mean(x)), mean2=float(np.mean(y)),
                variance1=float(np.var(x, ddof=1)), variance2=float(np.var(y, ddof=1)),
                difference=float(np.mean(x)-np.mean(y)), t=float(result.statistic),
                df=float(result.df), pValue=float(result.pvalue), ciLow=float(ci.low) if np.isfinite(ci.low) else None,
                ciHigh=float(ci.high) if np.isfinite(ci.high) else None, tCritical=float(stats.t.ppf(1-alpha/2 if alternative=="two-sided" else 1-alpha, result.df)))


@lru_cache(maxsize=1)
def _range_table(k, df):
    """Cache a SciPy SF spline only for the validated distribution and domain."""
    from scipy.interpolate import make_interp_spline
    grid = np.linspace(0., 12., 301)
    sf = stats.studentized_range.sf(grid, k, df)
    return make_interp_spline(grid, sf, k=9), sf[-1]


def has_range_table(k, df):
    # Restrict reuse to the verified SciPy quadrature implementation.
    return (k, df, scipy.__version__) == (8, 392, "1.13.1")


def range_probabilities(q, k, df):
    q = np.asarray(q, dtype=float)
    if not has_range_table(k,df):
        return stats.studentized_range.sf(q, k, df)
    # SciPy 1.13 adaptive quadrature has local discontinuities around
    # 2.1 and 6.233. Do not interpolate there or extrapolate past the grid.
    spline, endpoint = _range_table(k, df)
    direct = ((q >= 2.04) & (q <= 2.16)) | ((q >= 6.2) & (q <= 6.26))
    # SF is non-increasing. Once the library returns zero at the endpoint
    # all larger arguments are below its precision. Never extrapolate.
    if endpoint > 0:
        direct |= q > 12
    inside = ~direct & (q <= 12)
    values = np.zeros_like(q)
    values[inside] = np.clip(spline(q[inside]), 0, 1)
    if np.any(direct):
        values[direct] = stats.studentized_range.sf(q[direct], k, df)
    return values


@lru_cache(maxsize=128)
def tukey(samples):
    # Same pooled MSE and Tukey-Kramer standard errors as scipy.stats.tukey_hsd.
    k = len(samples)
    sizes = np.array(list(map(len, samples)))
    df = int(sizes.sum() - k)
    means = np.array([np.mean(x) for x in samples])
    mse = np.sum([np.var(x, ddof=1) for x in samples] * (sizes-1)) / df
    i,j = np.triu_indices(k,1)
    se = np.sqrt((1/sizes[i] + 1/sizes[j]) * mse / 2)
    q, inverse = np.unique(np.abs(means[i]-means[j])/se, return_inverse=True)
    matrix = np.ones((k,k))
    matrix[i,j] = matrix[j,i] = range_probabilities(q,k,df)[inverse]
    return matrix


def one_way(groups, method, control=None, pairs=None):
    xs = tuple(tuple(g["values"]) for g in groups)
    ids = [g["groupId"] for g in groups]
    f, pv = stats.f_oneway(*xs)
    if not np.isfinite(f):
        raise ValueError("zero_within_variance")
    df1, df2 = len(xs)-1, sum(map(len,xs))-len(xs)
    within = float(sum(np.var(x)*len(x) for x in xs))
    total = float(np.var(np.concatenate(xs))*(df1+df2+1))
    between = total-within
    v = dict(N=df1+df2+1, k=df1+1, F=float(f), pValue=float(pv), dfBetween=df1, dfWithin=df2, dfTotal=df1+df2,
             ssWithin=within, ssTotal=total, ssBetween=between, msWithin=within/df2,
             msBetween=between/df1, etaSquared=between/total)
    if method == "none":
        return v, []
    indices = list(combinations(range(len(xs)), 2))
    if method == "dunnett":
        if control not in ids:
            raise ValueError("missing_control_group")
        j = ids.index(control)
        indices = [(i,j) for i in range(len(xs)) if i != j]
        adj = stats.dunnett(*(xs[i] for i,_ in indices), control=xs[j], random_state=42).pvalue
    elif method == "tukey":
        matrix = tukey(xs)
        adj = [matrix[i,j] for i,j in indices]
    elif pairs is not None:
        def resolve(ref):
            key = ref.strip() if isinstance(ref, str) else ""
            if key in ids:
                return ids.index(key)
            for i, group in enumerate(groups):
                if group["name"].casefold() == key.casefold():
                    return i
            raise ValueError("unknown_group")
        indices = []
        for item in pairs:
            if isinstance(item, dict):
                item = (item.get("groupA"), item.get("groupB"))
            if not isinstance(item, (list,tuple)) or len(item)!=2:
                raise ValueError("invalid_comparison_pair")
            indices.append(tuple(map(resolve,item)))
        if not indices or any(i==j for i,j in indices) or len(set(map(frozenset,indices)))!=len(indices):
            raise ValueError("invalid_pairs")
    rows = []
    means = [np.mean(x) for x in xs]
    for i,j in indices:
        d = float(means[i]-means[j])
        t = d/sqrt(v["msWithin"]*(1/len(xs[i])+1/len(xs[j])))
        rows.append((ids[i],ids[j],d,abs(t)*sqrt(2) if method=="tukey" else t,
                     df2))
    raw = 2*stats.t.sf(np.abs([r[3] for r in rows]) / (sqrt(2) if method=="tukey" else 1), df2)
    rows = [(*r,float(p)) for r,p in zip(rows,raw)]
    if method not in ("dunnett","tukey"):
        adj = multipletests([r[-1] for r in rows], method=method)[1]
    return v, [(*r,float(p)) for r,p in zip(rows,adj)]


def factorial(cells, return_model=False):
    data = {key:[c[key] for c in cells for _ in c["values"]] for key in ("a","b")}
    data["y"] = [z for c in cells for z in c["values"]]
    if len(set(data["a"]))<2 or len(set(data["b"]))<2:
        raise ValueError("insufficient_factor_levels")
    if len(data["y"])<=len(cells):
        raise ValueError("残差自由度不足，请增加重复观测")
    if all(np.ptp(c["values"])==0 for c in cells):
        raise ValueError("zero_within_variance")
    data["row"],data["col"]=data["b"],data["a"]
    model = ols("y ~ C(row, Sum) * C(col, Sum)", data=data).fit()
    if model.df_resid<=0:
        raise ValueError("残差自由度不足，请增加重复观测")
    table = anova_lm(model, typ=3)
    v = {}
    for k, name in zip(("A","B","AB","Error"), ("C(col, Sum)","C(row, Sum)","C(row, Sum):C(col, Sum)","Residual")):
        row = table.loc[name]
        ss, df = float(row.sum_sq), int(row.df)
        v["ss"+k], v["df"+k], v["ms"+k] = ss, df, ss/df
        if k != "Error":
            v["F"+k], v["pValue"+k] = float(row.F), float(row["PR(>F)"])
            v["partialEtaSquared"+k] = float(ss/(ss+model.ssr))
    return (v,model) if return_model else v


def assumptions(samples, alpha):
    normality=[]
    for g in samples:
        x=g["values"]
        row=dict(groupId=g["groupId"],name=g["name"],n=len(x),W=None,pValue=None,passed=None)
        if len(x)<3 or not np.ptp(x):
            row["notice"]="样本不足（至少 3 个）" if len(x)<3 else "样本无变异"
        else:
            w,p=stats.shapiro(x)
            row.update(W=float(w),pValue=float(p),passed=bool(p>=alpha))
        normality.append(row)
    lev=dict(method="Brown–Forsythe",center="median",statistic=None,pValue=None,passed=None)
    if len(samples)>1 and all(len(g["values"])>=2 for g in samples):
        with np.errstate(invalid="ignore",divide="ignore"):
            w,p=stats.levene(*(g["values"] for g in samples),center="median")
        if np.isfinite(p):
            lev.update(statistic=float(w) if np.isfinite(w) else None,pValue=float(p),passed=bool(p>=alpha))
    flags=[r["passed"] for r in normality]+[lev["passed"]]
    passed=False if False in flags else None if None in flags else True
    advice=("正态性检验未通过，建议检查分布或考虑非参数检验" if False in flags[:-1] else
            "方差不齐，建议使用 Welch 检验" if lev["passed"] is False else
            "样本或变异不足，无法完整判断检验前提" if passed is None else
            "未发现明显偏离正态或方差不齐，请结合实验设计判断")
    return dict(normality=normality,levene=lev,passed=passed,recommendation=advice)


def contingency(matrix, method, alternative, yates):
    x=np.asarray(matrix,dtype=np.int64)
    small=x.shape==(2,2)
    if min(x.shape)<2 or not x.sum(axis=0).all() or not x.sum(axis=1).all():
        raise ValueError("列联表至少需要两行两列，每行每列合计须大于零")
    if method not in ("auto","fisher","chi2") or (not small and method=="fisher"):
        raise ValueError("Fisher 精确检验仅支持 2×2 列联表，请检查检验方法")
    pearson=stats.chi2_contingency(x,correction=False)
    chi=stats.chi2_contingency(x,correction=True) if small and yates else pearson
    minimum=float(chi.expected_freq.min())
    if method=="auto":
        method="fisher" if small and (minimum<5 or alternative!="two-sided") else "chi2"
    if method=="chi2" and alternative!="two-sided":
        raise ValueError("卡方检验不支持单侧假设，请选择 2×2 Fisher 检验")
    v=dict(method=method,chi2=float(chi.statistic),chi2PValue=float(chi.pvalue),
           pearsonChi2=float(pearson.statistic),pearsonPValue=float(pearson.pvalue),
           df=int(chi.dof),minExpected=minimum,yates=bool(small and yates),
           cramerV=float(stats.contingency.association(x,method="cramer")))
    notices=[]
    if small:
        fisher=stats.fisher_exact(x,alternative=alternative)
        odds=stats.contingency.odds_ratio(x,kind="conditional")
        ci=odds.confidence_interval(confidence_level=.95)
        def finite(z):
            return float(z) if np.isfinite(z) else None
        v.update(fisherPValue=float(fisher.pvalue),oddsRatio=finite(odds.statistic),
                 ci95Low=finite(ci.low),ci95High=finite(ci.high))
        if v["ci95High"] is None:
            notices.append("OR 的 95% 置信区间上限为正无穷")
    if minimum<5:
        notices.append("最小期望频数小于 5，建议使用 Fisher 精确检验" if small else
                       "最小期望频数小于 5，卡方近似可能不可靠")
    v["pValue"]=v[method+"PValue"]
    return v,notices


def summary_input(g):
    try:
        m,sd,n=(g["points"][r,1] for r in (1,2,3))
    except KeyError:
        raise ValueError(g["name"]+" 缺少均值、SD 或 N") from None
    sem=float(sd/np.sqrt(n))
    h=float(stats.t.ppf(.975,n-1)*sem)
    return dict(mean=m,sd=sd,n=int(n),sem=sem,ci95Low=m-h,ci95High=m+h,
                name=g["name"],groupId=g["groupId"],excludedN=g["excludedN"])
