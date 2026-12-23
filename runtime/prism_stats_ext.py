"""Statistics adapters. All inference uses unrounded observations."""
from itertools import combinations
from math import sqrt, exp, log, log10, isfinite
import numpy as np
from scipy import stats, optimize
from runtime.authoritative_stats import summary, provenance, ttest, one_way, factorial, sp, multipletests
from editors.prism.layouts import validate_grouped_pairing, validate_xy_pairing
from runtime.prism_workspace import KINDS, digest


def stars(p):
    return next((s for x,s in [(1e-4,'****'),(.001,'***'),(.01,'**'),(.05,'*')] if p<x),'ns')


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
                rawPValue=raw,adjustedPValue=adj,stars=stars(adj),reject=adj<alpha,method=method,visibleOnGraph=adj<alpha)


def compute(t,a):
    test,p=a['test'],a['params']
    alpha=p.get("alpha",.05)
    if not 0<alpha<1:
        raise ValueError("invalid_alpha")
    k=t['kind']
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
    if test in ("linear_regression","four_pl"):
        if k!="xy":
            raise ValueError("unsupported_table_kind_for_test")
        fit,v,note=fit_series(t,data,p,test)
        label="IC50" if test=="four_pl" else "t"
        effect="R² = %.6g"%fit["r2"]
        rows=[dict(rowLabel=key,stat=value) for key,value in v.items()]
    else:
        if ((k=="xy" and test not in ("ttest_paired","wilcoxon","pearson","spearman")) or (test in ("ttest_independent","ttest_welch","mann_whitney") and k!="column")
                or (test=="two_way_anova" and k!="grouped")):
            raise ValueError("unsupported_table_kind_for_test")
        if test in ("ttest_paired","wilcoxon","pearson","spearman"):
            left,right=paired_samples(t,p,gs)
            differences=np.subtract(left,right)
        for g in gs:
            if len(g["values"])<2:
                raise ValueError("insufficient_samples · %s 有效 n=%d"%(g['name'],len(g["values"])))
        if len(gs)<2 and test!="shapiro":
            raise ValueError("insufficient_samples")
        xs=[g["values"] for g in gs]
        if test in ("shapiro","levene","bartlett","pearson","spearman","wilcoxon"):
            label={"shapiro":"W","levene":"W","bartlett":"T","pearson":"r","spearman":"rho","wilcoxon":"W"}[test]
            if test=="shapiro":
                if len(xs)!=1 or len(xs[0])<3 or not np.ptp(xs[0]):
                    raise ValueError("请选择一组至少三个有变异的样本")
                result=stats.shapiro(xs[0])
            elif test=="wilcoxon":
                result=stats.wilcoxon(differences)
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
                result=stats.ttest_rel(left,right)
                ci=result.confidence_interval(1-alpha)
                dz=float(np.mean(d)/np.std(d,ddof=1))
                v=dict(t=float(result.statistic),df=int(result.df),difference=float(np.mean(d)),
                       pValue=float(result.pvalue),dz=dz,ciLow=float(ci.low),ciHigh=float(ci.high))
                effect="Cohen’s dz = %.6g"%dz
                note="按位置对齐差值，配对双尾 Student t"
            elif test=="mann_whitney":
                v,note=mann(gs,p)
                label="U"
                effect="HL = %.6g"%v["difference"]
            else:
                v=ttest(*xs,test=="ttest_independent" and p.get("equalVariance",True),alpha)
                effect="Δ = %.6g"%v["difference"]
            comp=[pair(*ids,v["difference"],v[label],v.get("df"),v["pValue"],v["pValue"],test,alpha)]
        elif test=="two_way_anova":
            v,rows=two_way(gs,p,t)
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
    sig=stars(pv) if pv is not None else None
    msg=("拟合收敛" if pv is None else ("达到显著性阈值" if pv<alpha else "未达到显著性阈值"))
    headline=dict(summary=("交互作用 · " if label=="FAB" else "")+msg,statLabel=label+" = "+("%.7g"%v[label] if v.get(label)!=None else "∞"),
                  pValue=pv,pFormatted="—" if pv is None else "%.10g"%pv,stars=sig,
                  tone="ns" if sig in ("ns",None) else "highsig" if len(sig)>2 else "sig",effectSizeLabel=effect)
    a.update(values=v,status="ok",headline=headline,curveFit=fit,comparisons=comp,
             groupSummaries=[dict(summary(g["values"]),groupId=g["groupId"],name=g["name"],excludedN=g["excludedN"]) for g in gs if g["values"]],
             summaryTable=rows or [dict(rowLabel=key,stat=value) for key,value in v.items()],
             unverifiedExternal=bool(note),unverifiedNote=note,diagnostics=[note] if note else [],
             inputDigest=t["inputDigest"],tableVersion=t["documentVersion"])
    params=dict(p,alpha=alpha)
    params.pop("method",None)
    if test=="one_way_anova":
        params.setdefault("multipleComparison","holm")
    if test=="kruskal_wallis":
        params.setdefault("dunnCorrection","holm")
    if test.startswith("ttest_") and test!="ttest_paired":
        params["equalVariance"]=test=="ttest_independent" and p.get("equalVariance",True)
    if test=="linear_regression":
        params.update(forceOrigin=p.get("forceOrigin",False),confidence=.95)
    if test=="four_pl":
        params.update(logX=p.get("logX",True),solver="lm")
    if test=="mann_whitney":
        params["algorithm"]=note.split()[-1]
    if test.endswith("dunnett") or p.get("multipleComparison")=="dunnett":
        params["seed"]=42
    a["engineProvenance"]=provenance(test,**params)
    a["resultDigest"]=digest([test,a["engineProvenance"],t["inputDigest"],v,comp,fit])
    a["resultVersion"]="r"+a["resultDigest"][:16]


def paired_samples(t,p,gs):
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
            validate_xy_pairing(table,spec)
    except ValueError as exc:
        raise ValueError("paired_alignment_mismatch · "+str(exc))
    mismatch=sorted(left.keys() ^ right.keys())
    if mismatch:
        raise ValueError("paired_alignment_mismatch · 行 %d 重复 %d"%mismatch[0])
    return list(left.values()),[right[i] for i in left]


def mann(gs,p):
    x,y=[g["values"] for g in gs]
    if not np.ptp(x+y):
        raise ValueError("zero_rank_variance")
    method="exact" if len(set(x+y))==len(x+y)<=min(20,p.get("exactThreshold",20)) else "asymptotic"
    u,pv=stats.mannwhitneyu(x,y,method=method)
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
            if not vals or len(vals)<2 or (cells and len(vals)!=len(cells[0]["values"])):
                raise ValueError(("unequal_replicates" if vals else "missing_cell")+" · "+g["name"]+" × "+label)
            cells.append(dict(a=g["name"],b=label,values=vals))
    if len(set(labels))!=len(labels) or len(set(g["name"] for g in gs))!=len(gs):
        raise ValueError("duplicate_factor_level")
    v=factorial(cells)
    rows=[dict(rowLabel=x,ss=v["ss"+x],df=v["df"+x],ms=v["ms"+x],stat=v.get("F"+x),
               pValue=v.get("pValue"+x),effectSize=v.get("partialEtaSquared"+x)) for x in ("A","B","AB","Error")]
    return dict({k:x for k,x in v.items() if isinstance(x,(int,float))},pValue=v["pValueAB"]),rows


def anova(gs,p,alpha,test):
    method=p.get("multipleComparison","holm") if test=="one_way_anova" else test.partition("multiple_comparisons_")[2]
    if test!="one_way_anova" and test!="multiple_comparisons_"+method:
        raise ValueError("invalid_analysis")
    if method not in ("holm","bonferroni","none","tukey","dunnett"):
        raise ValueError("invalid_correction")
    v,items=one_way(gs,method,p.get("controlGroupId"),p.get("pairs"))
    rows=[dict(rowLabel=x,ss=v["ss"+x],df=v["df"+x],ms=v.get("ms"+x),stat=v["F"] if x=="Between" else None,
               pValue=v["pValue"] if x=="Between" else None) for x in ("Between","Within","Total")]
    cm=[pair(*item,method,alpha) for item in items]
    return v,cm,rows,("SciPy · "+method if method in ("dunnett","tukey") else None)


def fit_series(t,data,p,test):
    x,*ys=data
    ids=p.get("selectedYSeriesIds") or p.get("seriesIds") or ys
    if not ids or not set(ids)<=set(ys) or len(set(ids))!=len(ids):
        raise ValueError("unknown_y_series")
    fits=[]
    omitted=0
    for sid in ids:
        xp,yp=data[x]["points"],data[sid]["points"]
        omitted+=len(xp.keys() ^ yp.keys())
        points=sorted((xp[r],yp[r]) for r in xp.keys() & yp.keys())
        if len(points)<3 or len(set(z[0] for z in points))<2:
            raise ValueError("insufficient_samples")
        xs,y=map(list,zip(*points))
        if test=="linear_regression":
            fit,v=ols(xs,y,p.get("forceOrigin",False))
            note="OLS 最小二乘，Student t 双尾斜率检验，均值的 95% 置信带"
        else:
            fit,v=logistic(xs,y,p)
            note="Levenberg-Marquardt · 解析雅可比，浓度 X 取 log10（关闭时输入已为 log10），AICc 在自由度不足或零残差时不报告"
        fits.append(dict(fit,seriesId=sid,parameters=v,converged=True))
    if omitted:
        note+=" · 未参与拟合的孤立 X 或 Y 值 %d 个"%omitted
    if len(fits)>1:
        note+=" · 结论与论文取首个所选系列，其余逐系列独立拟合"
    return dict(fits[0],seriesFits=fits),fits[0]["parameters"],note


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
    return dict(model="linear_regression",equation="Y = intercept + slope × X",r2=v["r2"],adjR2=v["adjR2"],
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

    try:
        args,_,info,_,_=optimize.curve_fit(response,u,y,p0=[theta[i] for i in free],
            jac=jac,full_output=True,method="lm",maxfev=max(1,min(p.get("maxIter",300),2000)))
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
    curve=[]
    for i in range(151):
        z=min(u)+(max(u)-min(u))*i/150
        curve.append(dict(x=10**z if raw else z,y=model(z,theta)[0]))
    return dict(model="four_pl",equation="Bottom + (Top−Bottom)/(1+10^((logIC50−logX)×HillSlope))",
                ic50=v["IC50"],r2=v["r2"],iterations=iteration,curvePoints=curve,
                residuals=[v-model(z,theta)[0] for z,v in zip(u,y)]),v
