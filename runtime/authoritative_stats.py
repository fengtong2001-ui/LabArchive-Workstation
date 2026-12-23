"""Scientific runtime adapters. Return ordinary finite JSON numbers at RPC boundaries."""
from functools import lru_cache
from itertools import combinations
from math import sqrt
import numpy as np
import scipy
from scipy import stats
import statsmodels
from statsmodels.stats.multitest import multipletests
import scikit_posthocs as sp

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


def ttest(x, y, equal=True, alpha=.05):
    result = stats.ttest_ind(x, y, equal_var=equal)
    if not np.isfinite(result.statistic):
        raise ValueError("zero_within_variance")
    ci = result.confidence_interval(1-alpha)
    return dict(mean1=float(np.mean(x)), mean2=float(np.mean(y)),
                variance1=float(np.var(x, ddof=1)), variance2=float(np.var(y, ddof=1)),
                difference=float(np.mean(x)-np.mean(y)), t=float(result.statistic),
                df=float(result.df), pValue=float(result.pvalue), ciLow=float(ci.low),
                ciHigh=float(ci.high), tCritical=float(stats.t.ppf(1-alpha/2, result.df)))


@lru_cache(maxsize=128)
def tukey(samples):
    return stats.tukey_hsd(*samples).pvalue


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
    for i,j in indices:
        d = float(np.mean(xs[i])-np.mean(xs[j]))
        t = d/sqrt(v["msWithin"]*(1/len(xs[i])+1/len(xs[j])))
        rows.append((ids[i],ids[j],d,abs(t)*sqrt(2) if method=="tukey" else t,
                     df2,float(2*stats.t.sf(abs(t),df2))))
    if method not in ("dunnett","tukey"):
        adj = multipletests([r[-1] for r in rows], method=method)[1]
    return v, [(*r,float(p)) for r,p in zip(rows,adj)]


def factorial(cells):
    from statsmodels.formula.api import ols
    from statsmodels.stats.anova import anova_lm
    data = {key:[c[key] for c in cells for _ in c["values"]] for key in ("a","b")}
    data["y"] = [z for c in cells for z in c["values"]]
    if len(set(data["a"]))<2 or len(set(data["b"]))<2:
        raise ValueError("insufficient_factor_levels")
    if all(np.ptp(c["values"])==0 for c in cells):
        raise ValueError("zero_within_variance")
    model = ols("y ~ C(a)*C(b)", data=data).fit()
    table = anova_lm(model, typ=2)
    v = {}
    for k, name in zip(("A","B","AB","Error"), ("C(a)","C(b)","C(a):C(b)","Residual")):
        row = table.loc[name]
        ss, df = float(row.sum_sq), int(row.df)
        v["ss"+k], v["df"+k], v["ms"+k] = ss, df, ss/df
        if k != "Error":
            v["F"+k], v["pValue"+k] = float(row.F), float(row["PR(>F)"])
            v["partialEtaSquared"+k] = float(ss/(ss+model.ssr))
    return v
