"""Statistics adapters. All inference uses unrounded observations."""
from itertools import combinations
from math import sqrt, exp, log, log10, isfinite
import numpy as np
from scipy import stats, optimize
from runtime.authoritative_stats import summary, provenance, ttest, one_way, factorial, sp, multipletests, has_range_table
from runtime.authoritative_stats import assumptions, contingency, summary_input, anova_generic, anova_oneway
from editors.prism.layouts import validate_grouped_pairing, validate_xy_pairing
from runtime.prism_workspace import KINDS, digest


def stars(p,alpha=.05):
    if p >= alpha:
        return "ns"
    return next((s for x,s in [(1e-4,'****'),(.001,'***'),(.01,'**'),(alpha,'*')] if p<x),'ns')


def groups(t):
    data={}
    for cid,_,gid,name in t["columns"]:
        g=data.setdefault(gid,dict(groupId=gid,name=name,values=[],points={},excludedN=0,ids=[]))
        g["ids"].append(cid)
        for r,c in sorted(t["layout"]["cells"][cid].items(),key=lambda x:int(x[0])):
            if c["excluded"]:
                g["excludedN"]+=1
            elif isinstance(c["value"],(float,int)):
                g["points"][int(r),len(g["ids"])]=c["value"]
                g["values"].append(c["value"])
    return data


def pair(a,b,d,stat,df,raw,adj,method,alpha):
    return dict(comparisonId=':'.join(sorted([a,b])),groupA=a,groupB=b,difference=d,stat=stat,df=df,
                rawPValue=raw,adjustedPValue=adj,stars=stars(adj,alpha),reject=adj<alpha,method=method,visibleOnGraph=adj<alpha)


def compute(t,a):
    import warnings
    from runtime.prism_workspace import unavailable_source
    if unavailable_source(t):
        raise ValueError(unavailable_source(t))
    source = t.get("source") or {}
    sampling = source.get("sampling") or {}
    if (sampling.get("unit")=="sample" or source.get("samplingUnit")=="sample") and a["test"]!="four_pl":
        if any(len(g["values"])<2 for g in groups(t).values()):
            raise ValueError("独立样本不足 2，仅作描述，不输出推断 P 值")
        if t["kind"]=="grouped" and any(
                sum(pos[0]==row for pos in g["points"])<2 for g in groups(t).values()
                for row in range(1, t["rowCount"]+1)):
            raise ValueError("部分时间点独立样本不足 2，仅作描述")
    pair = source.get("wbPair") or {}
    if not pair:
        return _compute(t, a)
    fold = pair.get("normalizationMode")=="fold_change_per_blot"
    guidance = "同胶观测应按配对或区组设计，建议用原始比值做 SciPy 配对 t 检验或 statsmodels 区组分析。"
    if fold:
        guidance += "按胶归一化共享分母，处理组可用 SciPy 单样本 t 检验与 1 比较。"
    constant = [g["name"] for g in groups(t).values() if g["values"] and np.ptp(g["values"]) == 0]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        try:
            _compute(t, a)
        except ValueError as exc:
            if not constant:
                raise
            from runtime.prism_workspace import invalidate
            invalidate(a, t, str(exc))
    precision = any("precision loss" in str(w.message).lower() for w in caught)
    notes = [guidance]
    if constant:
        notes.append("零方差组 " + "、".join(constant) + ("。单个对照除以自身恒为 1。" if fold else ""))
    if precision:
        notes.append("SciPy 报告精度损失（Precision loss），结果可能不可靠。")
    if precision or constant and a["test"] in ("ttest_independent","ttest_welch","one_way_anova","welch_anova"):
        a.update(status="warning", values={}, comparisons=[], summaryTable=[], resultVersion=None, resultDigest=None,
                 headline=dict(summary="仅作描述，暂停推断", pValue=None, pFormatted="—", stars=None, tone="ns"))
    a["notices"] = list(dict.fromkeys(notes + list(a.get("notices") or [])))
    a["diagnostics"] = a["notices"]


def _compute(t,a):
    test,p=a['test'],a['params']
    alpha=p.get("alpha",.05)
    if not 0<alpha<1:
        raise ValueError("invalid_alpha")
    k=t['kind']
    if k=="grouped" and test in ("one_way_anova","welch_anova"):
        raise ValueError("unsupported_table_kind_for_test · 分组表请使用双因素方差分析 two_way_anova")
    method = "ttest_welch" if test=="ttest_independent" and not p.get("equalVariance",True) else test
    data=groups(t)
    ids=p.get('selectedGroups')
    if ids is None:
        ids=list(data)
    if not ids:
        raise ValueError("insufficient_samples")
    if len(set(ids))!=len(ids) or not set(ids)<=data.keys():
        raise ValueError("unknown_group")
    gs=[data[i] for i in ids]
    comp=[]
    fit=None
    rows=[]
    note=None
    effect=None
    notices=[]
    checks=None
    summaries=None
    alternative=p.get("alternative","two-sided")
    sides={"two-sided":"双侧","less":"单侧（小于）","greater":"单侧（大于）"}
    if alternative not in sides:
        raise ValueError("无效的检验方向")
    directional=test in ("ttest_independent","ttest_welch","ttest_paired","wilcoxon","mann_whitney","contingency_test")
    if k=="contingency" or test=="contingency_test":
        if k!="contingency" or test!="contingency_test":
            raise ValueError("列联表请使用列联表检验")
        try:
            matrix=[[g["points"][i,1] for g in gs] for i in range(1,t["rowCount"]+1)]
        except KeyError:
            raise ValueError("列联表请填完整，零频数请输入 0") from None
        v,notices=contingency(matrix,p.get("method","auto"),alternative,p.get("yates",p.get("correction",False)))
        label="oddsRatio" if v["method"]=="fisher" else "chi2"
        effect="Cramér V = %.6g"%v["cramerV"]
        summaries=[]
    elif t.get("entryFormat")=="mean_sd_n":
        summaries=[summary_input(g) for g in gs]
        v,comp=aggregate_test(summaries,test,p,alpha,alternative)
        label="t" if "t" in v else "F"
        checks=dict(normality=[],levene=None,passed=None,recommendation="汇总数据无法检验正态性和方差齐性")
    elif test=="shapiro_wilk" or (test=="shapiro" and len(gs)>1):
        checks=assumptions(gs,alpha)
        rows=[dict(r,rowLabel=r["name"],stat=r["W"]) for r in checks["normality"]]
        v=dict(W=rows[0]["W"],pValue=rows[0]["pValue"]) if len(rows)==1 else {}
        label="W"
    elif test in ("linear_regression","four_pl"):
        if k!="xy":
            raise ValueError("unsupported_table_kind_for_test")
        fit,v,note=fit_series(t,data,p,test)
        if fit.get("omittedNonPositive"):
            notices.append("对数拟合已跳过 X ≤ 0 的数据点 %d 个"%fit["omittedNonPositive"])
        label="IC50" if test=="four_pl" else "t"
        effect="R² = %.6g"%fit["r2"]
        rows=[dict(rowLabel=key,stat=value,**fit.get("parameterStats",{}).get(key,{})) for key,value in v.items()]
    else:
        if ((k=="xy" and test not in ("ttest_paired","wilcoxon","pearson","spearman")) or (test in ("ttest_independent","ttest_welch","mann_whitney") and k!="column")
                or (test=="two_way_anova" and k!="grouped")):
            raise ValueError("unsupported_table_kind_for_test")
        if test in ("ttest_paired","wilcoxon","pearson","spearman"):
            left,right,skipped=paired_samples(t,p,gs,test in ("ttest_paired","wilcoxon"))
            if skipped:
                notices.append("已跳过 %d 个不完整配对，保留 %d 对"%(skipped,len(left)))
            if test in ("ttest_paired","wilcoxon"):
                gs=[dict(g,values=x) for g,x in zip(gs,(left,right))]
            differences=np.subtract(left,right)
        for g in gs:
            if len(g["values"])<2 and test!="two_way_anova":
                raise ValueError("insufficient_samples · %s 有效 n=%d"%(g['name'],len(g["values"])))
        if len(gs)<2 and test!="shapiro":
            raise ValueError("insufficient_samples")
        xs=[g["values"] for g in gs]
        if test in ("ttest_independent","ttest_welch","one_way_anova","welch_anova","kruskal_wallis"):
            checks=assumptions(gs,alpha)
        if test=="welch_anova":
            if k!="column":
                raise ValueError("Welch 单因素分析需要列式表")
            v,comp=aggregate_test(gs,test,p,alpha,alternative)
            label="F"
        elif test in ("shapiro","levene","bartlett","pearson","spearman","wilcoxon"):
            label={"shapiro":"W","levene":"W","bartlett":"T","pearson":"r","spearman":"rho","wilcoxon":"W"}[test]
            if test=="shapiro":
                if len(xs)!=1 or len(xs[0])<3 or not np.ptp(xs[0]):
                    raise ValueError("请选择一组至少三个有变异的样本")
                result=stats.shapiro(xs[0])
            elif test=="wilcoxon":
                if not np.any(differences):
                    raise ValueError("wilcoxon_failed · 配对差值全为零，无法进行 Wilcoxon 检验")
                try:
                    result=stats.wilcoxon(differences,alternative=alternative)
                    if not np.isfinite(result.pvalue):
                        raise ValueError
                except (ValueError, ArithmeticError) as exc:
                    raise ValueError("wilcoxon_failed · 请检查非零配对差值及有效样本数") from exc
            elif test in ("pearson","spearman"):
                result=(stats.pearsonr if test=="pearson" else stats.spearmanr)(left,right)
            else:
                result=(stats.levene if test=="levene" else stats.bartlett)(*xs)
            v={label:float(result.statistic),"pValue":float(result.pvalue)}
            if not all(map(isfinite,v.values())):
                raise ValueError("undefined_statistic")
        elif test in ("ttest_independent","ttest_welch","ttest_paired","mann_whitney"):
            if len(ids)!=2:
                raise ValueError("必须选择两组")
            label='t'
            if test=="ttest_paired":
                d=differences
                if not np.std(d):
                    raise ValueError("zero_within_variance")
                result=stats.ttest_rel(left,right,alternative=alternative)
                ci=result.confidence_interval(1-alpha)
                dz=float(np.mean(d)/np.std(d,ddof=1))
                v=dict(t=float(result.statistic),df=int(result.df),difference=float(np.mean(d)),
                       pValue=float(result.pvalue),dz=dz,ciLow=float(ci.low) if isfinite(ci.low) else None,ciHigh=float(ci.high) if isfinite(ci.high) else None)
                effect="Cohen’s dz = %.6g"%dz
                note="按位置对齐差值，配对 Student t"
            elif test=="mann_whitney":
                v,note=mann(gs,p)
                label="U"
                effect="HL = %.6g"%v["difference"]
            else:
                v=ttest(*xs,test=="ttest_independent" and p.get("equalVariance",True),alpha,alternative)
                effect="Δ = %.6g"%v["difference"]
            comp=[pair(*ids,v["difference"],v[label],v.get("df"),v["pValue"],v["pValue"],method,alpha)]
        elif test=="two_way_anova":
            v,rows,comp,checks=two_way(gs,p,t)
            label="FAB"
            effect="交互 partial η² = %.6g"%v["partialEtaSquaredAB"]
        elif test=="kruskal_wallis":
            v,comp,note=kruskal(gs,p,alpha)
            label="H"
            effect="ε² = %.5g"%(v["H"]/(sum(len(g["values"]) for g in gs)-1))
        else:
            v,comp,rows,note=anova(gs,p,alpha,test)
            label="F"
            effect="η² = %.6g"%v["etaSquared"]
    pv=v.get("pValue")
    sig=stars(pv,alpha) if pv is not None else None
    msg=("拟合收敛" if pv is None else ("达到显著性阈值" if pv<alpha else "未达到显著性阈值"))
    headline=dict(summary=("交互作用 · " if label=="FAB" else "")+msg,statLabel=label+" = "+("%.7g"%v[label] if v.get(label)!=None else "∞"),
                  pValue=pv,pFormatted="—" if pv is None else "%.10g"%pv,stars=sig,
                  tone="ns" if sig in ("ns",None) else "highsig" if len(sig)>2 else "sig",effectSizeLabel=effect)
    if directional:
        headline["summary"]+=" · "+sides[alternative]
        if test=="contingency_test":
            headline["summary"]+=" · "+("Fisher" if v["method"]=="fisher" else "χ²")
    if label=="W" and rows:
        v["normality"]=checks["normality"]
        headline.update(summary="逐组 Shapiro–Wilk 检验",statLabel="%d 组"%len(rows))
    if test in ("ttest_paired","wilcoxon"):
        v.update(completePairs=len(left),skippedPairs=skipped)
    a.update(assumptions=checks,notices=notices,values=v,status="ok",headline=headline,curveFit=fit,comparisons=comp,
             groupSummaries=summaries if summaries is not None else [dict(summary(g["values"]),groupId=g["groupId"],name=g["name"],excludedN=g["excludedN"]) for g in gs if g["values"]],
             summaryTable=rows or [dict(rowLabel=key,stat=value) for key,value in v.items()],
             unverifiedExternal=bool(note),unverifiedNote=note,diagnostics=notices+([note] if note else []),
             inputDigest=t["inputDigest"],tableVersion=t["documentVersion"])
    params=dict(p,alpha=alpha)
    params.pop("method",None)
    if directional:
        params["alternative"]=alternative
    if test=="contingency_test":
        params.update(contingencyMethod=v["method"],yates=v["yates"])
    if test=="two_way_anova":
        params.update(typ=3,formula="y ~ C(row, Sum) * C(col, Sum)",factorA="col",factorB="row")
    if summaries and t.get("entryFormat")=="mean_sd_n":
        params["entryFormat"]="mean_sd_n"
    if test in ("one_way_anova","two_way_anova","welch_anova"):
        params.setdefault("multipleComparison","holm")
    if test=="kruskal_wallis":
        params.setdefault("dunnCorrection","holm")
    if test.startswith("ttest_") and test!="ttest_paired":
        params["equalVariance"]=test=="ttest_independent" and p.get("equalVariance",True)
    if test=="linear_regression":
        params.update(forceOrigin=p.get("forceOrigin",False),confidence=.95)
    if test=="four_pl":
        params.update(logX=p.get("logX",True),solver=fit["solver"],confidence=.95,
                      ic50Uncertainty="delta method from logIC50")
    if test=="mann_whitney":
        params["algorithm"]=note.split()[-1]
    if test.endswith("dunnett") or p.get("multipleComparison")=="dunnett":
        params["seed"]=42
    if test=="two_way_anova":
        params.setdefault("comparisonScope","within_row")
    if (test=="multiple_comparisons_tukey" or params.get("multipleComparison")=="tukey") and has_range_table(v.get("k"),v.get("dfWithin")):
        params["tukeySF"]="scipy.stats.studentized_range.sf + scipy.interpolate.make_interp_spline (degree 9, step 0.04)"
    a["engineProvenance"]=provenance(method,**params)
    a["resultDigest"]=digest([test,a["engineProvenance"],t["inputDigest"],v,comp,fit])
    a["resultVersion"]="r"+a["resultDigest"][:16]


def paired_samples(t,p,gs,omit=False):
    if len(gs)!=2:
        raise ValueError("paired_alignment_mismatch · 必须选择两列")
    spec=dict(p.get("pairing") or {})
    kind=t["kind"]
    ids=[g["groupId"] for g in gs]
    left,right=(g["points"] for g in gs)
    if spec.get("groupIds",ids)!=ids:
        raise ValueError("paired_alignment_mismatch")
    table=KINDS[kind].from_snapshot(t["layout"])
    try:
        if kind=="grouped":
            spec.setdefault("groupIds",ids)
            mapping=validate_grouped_pairing(table,spec)
            # Explicit subcolumn pairs may reorder the right-hand repeats.
            indices={z["right"]["subcolumnIndex"]:z["left"]["subcolumnIndex"]
                     for z in mapping["subcolumnPairs"]}
            right={(r,indices[j]):v for (r,j),v in right.items()}
        elif kind=="xy":
            series=[i for i in ids if i!=table.x_column["columnId"]]
            if spec.setdefault("ySeriesIds",series)!=series:
                raise ValueError("selected_series_mismatch")
            if omit:
                common={r for r,j in left.keys() & right.keys()}
                if "rowIndices" in spec and sorted(spec["rowIndices"])==sorted(table.rows):
                    spec["rowIndices"]=sorted(common)
                table.rows=sorted(common)
            if table.rows:
                validate_xy_pairing(table,spec)
    except ValueError as exc:
        raise ValueError("paired_alignment_mismatch · "+str(exc))
    mismatch=sorted(left.keys() ^ right.keys())
    if mismatch and not omit:
        raise ValueError("paired_alignment_mismatch · 行 %d 重复 %d"%mismatch[0])
    keys=sorted(left.keys() & right.keys())
    if len(keys)<2:
        raise ValueError("完整配对不足，至少需要 2 对有效数据")
    return [left[i] for i in keys],[right[i] for i in keys],len(mismatch)


def mann(gs,p):
    x,y=[g["values"] for g in gs]
    if not np.ptp(x+y):
        raise ValueError("zero_rank_variance")
    method="exact" if len(set(x+y))==len(x+y)<=min(20,p.get("exactThreshold",20)) else "asymptotic"
    u,pv=stats.mannwhitneyu(x,y,method=method,alternative=p.get("alternative","two-sided"))
    diff=float(np.median(np.subtract.outer(x,y)))
    return dict(U=float(u),U2=float(len(x)*len(y)-u),pValue=float(pv),difference=diff,hodgesLehmann=diff),"SciPy · "+method


def kruskal(gs,p,alpha):
    xs=[g["values"] for g in gs]
    h,pv=stats.kruskal(*xs)
    method=p.get("dunnCorrection","holm")
    if method not in ("holm","bonferroni"):
        raise ValueError("invalid_correction")
    raw=sp.posthoc_dunn(xs,sort=False).to_numpy()
    ranks=stats.rankdata(np.concatenate(xs))
    means=list(map(np.mean,np.split(ranks,np.cumsum(list(map(len,xs)))[:-1])))
    pairs=list(combinations(range(len(xs)),2))
    adj=multipletests([raw[i,j] for i,j in pairs],method=method)[1]
    result=[]
    for (i,j),value in zip(pairs,adj):
        d=float(means[i]-means[j])
        z=float(d/sqrt(np.var(ranks,ddof=1)*(1/len(xs[i])+1/len(xs[j]))))
        result.append(pair(gs[i]["groupId"],gs[j]["groupId"],d,z,None,float(raw[i,j]),float(value),"Dunn "+method,alpha))
    return dict(H=float(h),df=len(gs)-1,pValue=float(pv),tieCorrection=float(stats.tiecorrect(ranks))),sorted(result,key=lambda r:r["rawPValue"]),"Dunn · "+method


def two_way(gs,p,t):
    rs=sorted(t["layout"]["rows"])
    labels=[t.get("rowLabels",{}).get(str(i),str(i)) for i in rs]
    cells=[]
    for g in gs:
        for i,label in zip(rs,labels):
            vals=[v for (r,j),v in g["points"].items() if r==i]
            if not vals:
                raise ValueError("missing_cell · 空单元格"+" · "+g["name"]+" × "+label)
            cells.append(dict(a=g["name"],b=label,values=vals,groupId=g["groupId"]+":"+str(i),
                              name=g["name"]+" × "+label))
    if len(set(labels))!=len(labels) or len(set(g["name"] for g in gs))!=len(gs):
        raise ValueError("duplicate_factor_level")
    v,model=factorial(cells,return_model=True)
    rows=[dict(rowLabel=x,ss=v["ss"+x],df=v["df"+x],ms=v["ms"+x],stat=v.get("F"+x),
               pValue=v.get("pValue"+x),effectSize=v.get("partialEtaSquared"+x)) for x in ("A","B","AB","Error")]
    comp = factorial_comparisons(gs, p, rs, labels, model, v)
    return dict(v,pValue=v["pValueAB"]),rows,comp,assumptions(cells,p.get("alpha",.05))


def factorial_comparisons(gs, p, rs, labels, model, v):
    """OLS contrasts use equal row weights for marginal means."""
    scope = p.get("comparisonScope", "within_row")
    correction = p.get("multipleComparison", "holm")
    if scope not in ("within_row","main_effect","both"):
        raise ValueError("invalid_comparison_scope")
    if correction not in ("holm","bonferroni","sidak","fdr_bh","none","tukey"):
        raise ValueError("invalid_correction")
    # Keep first occurrences in fitted order (group, then row), independent of cell size.
    _,first=np.unique(model.model.exog,axis=0,return_index=True)
    matrix=model.model.exog[np.sort(first)].reshape(len(gs),len(rs),-1)
    df,alpha=v["dfError"],p.get("alpha",.05)
    families=[]
    if scope!="main_effect":
        families.extend((r,label,matrix[:,i,:]) for i,(r,label) in enumerate(zip(rs,labels)))
    if scope!="within_row":
        families.append((None,"主效应",matrix.mean(axis=1)))
    result=[]
    for row,label,design_rows in families:
        i,j=np.triu_indices(len(gs),1)
        contrast=model.t_test(design_rows[i]-design_rows[j])
        differences,ts,raw=[np.atleast_1d(x).ravel() for x in (contrast.effect,contrast.tvalue,contrast.pvalue)]
        if correction=="tukey":
            adj = stats.studentized_range.sf(np.abs(ts)*np.sqrt(2),len(gs),df)
        elif correction=="none":
            adj = raw
        else:
            adj = multipletests(raw, alpha=alpha, method=correction)[1]
        for left,right,d,t,pv,av in zip(i,j,differences,ts,raw,adj):
            c = pair(gs[left]["groupId"],gs[right]["groupId"],float(d),float(t),df,
                     float(pv),float(av),correction,alpha)
            c.update(rowIndex=row,rowLabel=label,scope="within_row" if row is not None else "main_effect",
                     comparisonId=("row:"+str(row) if row is not None else "main")+":"+c["comparisonId"])
            result.append(c)
    return result


def anova(gs,p,alpha,test):
    method=p.get("multipleComparison","holm") if test=="one_way_anova" else test.partition("multiple_comparisons_")[2]
    if test!="one_way_anova" and test!="multiple_comparisons_"+method:
        raise ValueError("invalid_analysis")
    if method not in ("holm","bonferroni","sidak","none","tukey","dunnett"):
        raise ValueError("invalid_correction")
    v,items=one_way(gs,method,p.get("controlGroupId"),p.get("pairs"))
    rows=[dict(rowLabel=x,ss=v["ss"+x],df=v["df"+x],ms=v.get("ms"+x),stat=v["F"] if x=="Between" else None,
               pValue=v["pValue"] if x=="Between" else None) for x in ("Between","Within","Total")]
    if method=="tukey" and has_range_table(v["k"],v["dfWithin"]):
        # Use the actual SF at any decision boundary touched by interpolation.
        for index,item in enumerate(items):
            if any(abs(item[-1]-cutoff)<1e-12 for cutoff in (alpha,.05,.01,.001,.0001)):
                items[index] = (*item[:-1],float(stats.studentized_range.sf(item[3],v["k"],v["dfWithin"])))
    cm=[pair(*item,method,alpha) for item in items]
    return v,cm,rows,("SciPy · "+method if method in ("dunnett","tukey") else None)


def fit_series(t,data,p,test):
    x,*ys=data
    ids=p.get("selectedYSeriesIds") or p.get("seriesIds") or ys
    if not ids or not set(ids)<=set(ys) or len(set(ids))!=len(ids):
        raise ValueError("unknown_y_series")
    fits=[]
    omitted=nonpositive=0
    for sid in ids:
        xp,yp=data[x]["points"],data[sid]["points"]
        omitted+=len(xp.keys() ^ yp.keys())
        points=sorted((xp[r],yp[r]) for r in xp.keys() & yp.keys())
        if test=="four_pl" and p.get("logX",True):
            nonpositive+=sum(x<=0 for x,y in points)
            points=[(x,y) for x,y in points if x>0]
        if len(points)<3 or len(set(z[0] for z in points))<2:
            raise ValueError("insufficient_samples")
        xs,y=map(list,zip(*points))
        if test=="linear_regression":
            fit,v=ols(xs,y,p.get("forceOrigin",False))
            note="OLS 最小二乘，Student t 双尾斜率检验，均值的 95% 置信带"
        else:
            fit,v=logistic(xs,y,p)
            note=fit["solver"]+" · 解析雅可比，浓度 X 取 log10（关闭时输入已为 log10），AICc 在自由度不足或零残差时不报告"
        fits.append(dict(fit,seriesId=sid,parameters=v,converged=True))
    if omitted:
        note+=" · 未参与拟合的孤立 X 或 Y 值 %d 个"%omitted
    if len(fits)>1:
        note+=" · 结论与论文取首个所选系列，其余逐系列独立拟合"
    return dict(fits[0],seriesFits=fits,omittedNonPositive=nonpositive),fits[0]["parameters"],note


def ols(x,y,origin):
    from statsmodels.api import OLS, add_constant
    if not np.ptp(y):
        raise ValueError("zero_response_variance")
    def design(z):
        return np.asarray(z)[:,None] if origin else add_constant(z)
    fit=OLS(y,design(x)).fit()
    grid=np.linspace(min(x),max(x),101)
    pred=fit.get_prediction(design(grid))
    curve=[dict(x=u,y=z,low=l,high=h) for u,z,(l,h) in zip(grid.tolist(),pred.predicted_mean.tolist(),pred.conf_int().tolist())]
    v=dict(slope=float(fit.params[-1]),intercept=0 if origin else float(fit.params[0]),
           slopeSE=float(fit.bse[-1]),interceptSE=0 if origin else float(fit.bse[0]),
           r2=float(fit.rsquared),adjR2=float(fit.rsquared_adj),df=int(fit.df_resid),
           t=float(fit.tvalues[-1]) if fit.ssr else None,F=float(fit.fvalue) if fit.ssr else None,
           pValue=float(fit.pvalues[-1]) if fit.ssr else 0.)
    return dict(model="linear_regression",equation="Y = slope × X" if origin else "Y = intercept + slope × X",r2=v["r2"],adjR2=v["adjR2"],
                residuals=fit.resid.tolist(),curvePoints=curve,ci95=curve),v


def logistic(x,y,p):
    raw=p.get("logX",True)
    failure="fit_not_converged · 拟合未收敛，请检查剂量跨度、平台和初值"
    if raw and min(x)<=0:
        raise ValueError("logX 要求正浓度")
    u=list(map(log10,x)) if raw else x
    n=len(y)
    span=max(y)-min(y)
    if len(set(x))<4 or n<5 or span==0:
        raise ValueError(failure)
    theta=[min(y),max(y),float(np.median(u)),1 if y[-1]>y[0] else -1]
    free=list(range(4))
    for i,key in enumerate(("bottomFixed","topFixed")):
        if p.get(key)!=None:
            theta[i]=p[key]
            free.remove(i)

    def model(z,params):
        lo,hi,mid,hill=params
        r=1/(1+exp(max(-700,min(700,(mid-z)*hill*log(10)))))
        d=(hi-lo)*log(10)*r*(1-r)
        return lo+(hi-lo)*r,[1-r,r,-d*hill,d*(z-mid)]

    def unpack(args):
        params=theta.copy()
        for i,val in zip(free,args):
            params[i]=float(val)
        return params

    def response(z,*args):
        params=unpack(args)
        return np.array([model(t,params)[0] for t in z])

    def jac(z,*args):
        params=unpack(args)
        return np.array([model(t,params)[1] for t in z])[:,free]

    bounds=p.get("constraints") or {}
    low,high=[],[]
    for i,key in enumerate(("bottom","top",None,"hill")):
        lower,upper=(bounds.get(key+"Min"),bounds.get(key+"Max")) if key else (None,None)
        lower=-np.inf if lower is None else float(lower)
        upper=np.inf if upper is None else float(upper)
        if lower>=upper or (i not in free and not lower<=theta[i]<=upper):
            raise ValueError("4PL 参数约束范围无效或与固定值冲突")
        if i in free:
            low.append(lower)
            high.append(upper)
    solver="trf" if np.isfinite(low+high).any() else "lm"
    initial=np.clip([theta[i] for i in free],low,high)
    try:
        args,pcov,info,_,_=optimize.curve_fit(response,u,y,p0=initial,bounds=(low,high),
            jac=jac,full_output=True,method=solver,maxfev=max(1,min(p.get("maxIter",300),2000)))
    except (RuntimeError,ValueError,TypeError) as exc:
        raise ValueError(failure) from exc
    theta=unpack(args)
    loss=float(np.sum(info["fvec"]**2))
    iteration=info["nfev"]
    lo,hi,mid,hill=theta
    if not all(map(isfinite,theta)) or not min(u)<=mid<=max(u) or not .001<abs(hill)<100 or not -300<mid<300:
        raise ValueError(failure)
    if hi<=lo or np.linalg.cond(jac(u,*args))>1e6:
        raise ValueError(failure)
    k=len(free)+1
    aicc=n*log(loss/n)+2*k+2*k*(k+1)/(n-k-1) if n>k+1 and loss>0 else None
    v=dict(Bottom=lo,Top=hi,logIC50=mid,IC50=10**mid,HillSlope=hill,
           r2=1-loss/float(np.var(y)*n),AICc=aicc,iterations=iteration)
    if not np.isfinite(pcov).all():
        raise ValueError(failure)
    df=n-len(free)
    critical=float(stats.t.ppf(.975,df))
    se=np.zeros(4)
    se[free]=np.sqrt(np.diag(pcov))
    uncertainty={}
    for key,error in zip(("Bottom","Top","logIC50","HillSlope","IC50"),[*se,se[2]*log(10)*v["IC50"]]):
        radius=critical*float(error)
        uncertainty[key]=dict(estimate=v[key],se=float(error),ci95Low=v[key]-radius,ci95High=v[key]+radius)
    v.update(rSquared=v["r2"],syx=float(np.sqrt(loss/df)),df=df)
    grid=np.linspace(min(u),max(u),151)
    J=jac(grid,*args)
    half=critical*np.sqrt(np.maximum(0,np.einsum("ij,jk,ik->i",J,pcov,J)))
    curve=[]
    band=[]
    for z,value,h in zip(grid,response(grid,*args),half):
        point=dict(x=float(10**z if raw else z),y=float(value))
        band.append(dict(point,yLow=float(value-h),yHigh=float(value+h)))
        curve.append(dict(point,low=float(value-h),high=float(value+h)))
    return dict(model="four_pl",equation="Bottom + (Top−Bottom)/(1+10^((logIC50−logX)×HillSlope))",
                solver=solver,pcov=pcov.tolist(),parameterStats=uncertainty,ciBand=band,
                covarianceOrder=[("Bottom","Top","logIC50","HillSlope")[i] for i in free],
                rSquared=v["r2"],syx=v["syx"],df=df,
                ic50=v["IC50"],r2=v["r2"],iterations=iteration,curvePoints=curve,
                residuals=[v-model(z,theta)[0] for z,v in zip(u,y)]),v


def aggregate_test(groups, test, p, alpha, alternative):
    from statsmodels.sandbox.stats.multicomp import tukeyhsd
    ids=[g["groupId"] for g in groups]
    k=len(ids)
    if k<2:
        raise ValueError("至少需要两组")
    welch=test=="welch_anova"
    means=sd=n=None
    if welch and "values" in groups[0]:
        result=anova_oneway([g["values"] for g in groups],use_var="unequal",welch_correction=True)
    else:
        means,sd,n=(np.array([g[key] for g in groups],dtype=float) for key in ("mean","sd","n"))
        if test in ("ttest_independent","ttest_welch"):
            if k!=2:
                raise ValueError("必须选择两组")
            equal=test=="ttest_independent" and p.get("equalVariance",True)
            t,pv=stats.ttest_ind_from_stats(means[0],sd[0],n[0],means[1],sd[1],n[1],
                                             equal_var=equal,alternative=alternative)
            if not np.isfinite(t):
                raise ValueError("组内变异不足")
            if equal:
                df_t=float(n[0]+n[1]-2)
            else:
                v0,v1=(sd[0]**2)/n[0],(sd[1]**2)/n[1]
                denom=(v0**2)/(n[0]-1)+(v1**2)/(n[1]-1)
                df_t=float(((v0+v1)**2)/denom) if denom>0 else None
            d=float(means[0]-means[1])
            return dict(t=float(t),df=df_t,difference=d,pValue=float(pv)),[pair(*ids,d,float(t),df_t,float(pv),float(pv),test,alpha)]
        if test not in ("one_way_anova","multiple_comparisons_tukey","welch_anova"):
            raise ValueError("该检验需要个体数据，无法使用汇总表")
        result=anova_generic(means,sd**2,n,use_var="unequal" if welch else "equal",welch_correction=True)
    if not np.isfinite(result.statistic):
        raise ValueError("组内变异不足，无法进行方差分析")
    v=dict(F=float(result.statistic),pValue=float(result.pvalue),dfBetween=float(result.df_num),
           dfWithin=float(result.df_denom),k=k,N=int(result.nobs_t))
    if not welch:
        v["pValue"]=float(stats.f.sf(v["F"],v["dfBetween"],v["dfWithin"]))
        if sd is not None and n is not None and v["dfWithin"]>0:
            v["msWithin"]=float(np.sum((n-1)*(sd**2))/v["dfWithin"])
            v["ssWithin"]=float(v["msWithin"]*v["dfWithin"])
    correction="tukey" if test=="multiple_comparisons_tukey" else p.get("multipleComparison","holm")
    if correction=="none":
        return v,[]
    indices=list(combinations(range(k),2))
    if correction=="tukey" and not welch:
        mse=float(np.sum((n-1)*(sd**2))/v["dfWithin"])
        tukey=tukeyhsd(means,n,mse,alpha=alpha)
        q=np.abs(tukey[2])/tukey[3]
        adj=stats.studentized_range.sf(q,k,v["dfWithin"])
        raw=2*stats.t.sf(q/np.sqrt(2),v["dfWithin"])
        return v,[pair(ids[i],ids[j],float(means[i]-means[j]),float(q[z]),v["dfWithin"],
                       float(raw[z]),float(adj[z]),correction,alpha) for z,(i,j) in enumerate(indices)]
    if correction not in ("holm","bonferroni","sidak"):
        raise ValueError("请选择 Holm、Bonferroni 或 Sidak 校正")
    if not welch:
        # Unify ordinary one-way ANOVA post-hoc with raw one_way():
        # pooled residual MS_within and df_within = N_total - k!
        df_within=float(v["dfWithin"])
        mse=float(np.sum((n-1)*(sd**2))/df_within) if df_within>0 else 0.0
        if not np.isfinite(mse) or mse<=0:
            raise ValueError("组内变异不足，无法事后比较")
        if p.get("pairs") is not None:
            def _resolve(ref):
                key=ref.strip() if isinstance(ref,str) else ""
                if key in ids:
                    return ids.index(key)
                for idx_g,grp in enumerate(groups):
                    if str(grp.get("name") or "").casefold()==key.casefold():
                        return idx_g
                raise ValueError("unknown_group")
            indices=[]
            for item in p["pairs"]:
                if isinstance(item,dict):
                    item=(item.get("groupA"),item.get("groupB"))
                if not isinstance(item,(list,tuple)) or len(item)!=2:
                    raise ValueError("invalid_comparison_pair")
                indices.append(tuple(map(_resolve,item)))
            if not indices or any(i==j for i,j in indices) or len(set(map(frozenset,indices)))!=len(indices):
                raise ValueError("invalid_pairs")
        t_stats=[]
        diffs=[]
        for i,j in indices:
            d=float(means[i]-means[j])
            t_val=d/sqrt(mse*(1.0/float(n[i])+1.0/float(n[j])))
            diffs.append(d)
            t_stats.append(float(t_val))
        raw_ps=[float(2.0*stats.t.sf(abs(tv),df_within)) for tv in t_stats]
        adj=multipletests(raw_ps,method=correction,alpha=alpha)[1]
        return v,[pair(ids[i],ids[j],d,tv,df_within,rp,float(av),correction,alpha)
                  for (i,j),d,tv,rp,av in zip(indices,diffs,t_stats,raw_ps,adj)]
    # Welch ANOVA: pairwise unequal-variance Welch t-test with Welch-Satterthwaite df
    tests=[]
    dfs=[]
    for i,j in indices:
        if "values" in groups[0]:
            res=stats.ttest_ind(groups[i]["values"],groups[j]["values"],equal_var=False)
            df_w=float(res.df) if hasattr(res,"df") else None
        else:
            res=stats.ttest_ind_from_stats(means[i],sd[i],n[i],means[j],sd[j],n[j],equal_var=False)
            v_i,v_j=(sd[i]**2)/n[i],(sd[j]**2)/n[j]
            denom=(v_i**2)/(n[i]-1)+(v_j**2)/(n[j]-1)
            df_w=float(res.df) if hasattr(res,"df") else (float(((v_i+v_j)**2)/denom) if denom>0 else None)
        if not np.isfinite(res.statistic):
            raise ValueError("两组变异不足，无法事后比较")
        tests.append(res)
        dfs.append(df_w)
    adj=multipletests([r.pvalue for r in tests],method=correction,alpha=alpha)[1]
    return v,[pair(ids[i],ids[j],float(result.means[i]-result.means[j]),float(r.statistic),
                   df_w,float(r.pvalue),float(av),correction,alpha)
              for (i,j),r,df_w,av in zip(indices,tests,dfs,adj)]
