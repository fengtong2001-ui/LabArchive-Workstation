"""Statistics adapters. All inference uses unrounded observations."""
from itertools import combinations
from math import sqrt, exp, log, log10, erfc, lgamma, pi, comb, fsum, isfinite
from statistics import mean, stdev, median, quantiles
from functools import lru_cache

from editors.prism import PrismSession, ColumnTable
from editors.prism.anova import one_way_anova, two_way_anova, compare_means
from editors.prism.layouts import validate_grouped_pairing, validate_xy_pairing
from workers.stats import StatsEngine
from workers.stats.ttest import t_critical, p_two_sided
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


@lru_cache(maxsize=512)
def critical(df):
    return t_critical(df,.05)


def summary(v):
    n=len(v)
    m=mean(v)
    sd=stdev(v) if n>1 else None
    sem=sd/sqrt(n) if n>1 else None
    q=quantiles(v,method="inclusive") if n>1 else v*3
    h=critical(n-1)*sem if n>1 else None
    return dict(n=n,mean=m,sd=sd,sem=sem,median=median(v),q1=q[0],q3=q[2],
                ci95Low=m-h if n>1 else None,ci95High=m+h if n>1 else None)


def unwrap(res):
    if not res.get('ok'):
        e=res.get('error') or {}
        raise ValueError(e.get("reason") or e.get("message") or "invalid_analysis")
    return res["result"]


def pair(a,b,d,stat,df,raw,adj,method,alpha):
    return dict(comparisonId=':'.join(sorted([a,b])),groupA=a,groupB=b,difference=d,stat=stat,df=df,
                rawPValue=raw,adjustedPValue=adj,stars=stars(adj),reject=adj<alpha,method=method,visibleOnGraph=adj<alpha)


def independent(t,ids,equal,alpha):
    session=PrismSession("prism:"+t["tableId"],table=ColumnTable.from_snapshot(t["layout"]),
                         stats_engine=StatsEngine(),analysis_columns=ids)
    session.run_analysis(equal_variance=equal,alternative="two-sided",alpha=alpha)
    r=session.result_public()
    if not r or not r.get("ok"):
        raise ValueError("zero_within_variance")
    return r["values"]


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
        if ((k=="xy" and test!="ttest_paired") or (test in ("ttest_independent","ttest_welch","mann_whitney") and k!="column")
                or (test=="two_way_anova" and k!="grouped")):
            raise ValueError("unsupported_table_kind_for_test")
        if test=="ttest_paired":
            differences=paired_differences(t,p,gs)
        for g in gs:
            if len(g["values"])<2:
                raise ValueError("insufficient_samples · %s 有效 n=%d"%(g['name'],len(g["values"])))
        if len(gs)<2:
            raise ValueError("insufficient_samples")
        if test in ("ttest_independent","ttest_welch","ttest_paired","mann_whitney"):
            if len(ids)!=2:
                raise ValueError("必须选择两组")
            label='t'
            if test=="ttest_paired":
                d=differences
                df=len(d)-1
                if not stdev(d):
                    raise ValueError("zero_within_variance")
                dz=mean(d)/stdev(d)
                stat=dz*sqrt(len(d))
                h=critical(df)*stdev(d)/sqrt(len(d))
                v=dict(t=stat,df=df,difference=mean(d),pValue=p_two_sided(stat,df),dz=dz,ciLow=mean(d)-h,ciHigh=mean(d)+h)
                effect="Cohen’s dz = %.6g"%dz
                note="按位置对齐差值，单样本双尾 Student t，95% CI"
            elif test=="mann_whitney":
                v,note=mann(gs,p)
                label="U"
                effect="HL = %.6g"%v["difference"]
            else:
                v=independent(t,ids,test=="ttest_independent" and p.get("equalVariance",True),alpha)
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
    a["resultDigest"]=digest([test,p,t["inputDigest"],v,comp,fit])
    a["resultVersion"]="r"+a["resultDigest"][:16]


def paired_differences(t,p,gs):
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
    return [x-right[i] for i,x in left.items()]


def ranks(gs):
    x=sorted(v for g in gs for v in g["values"])
    i=ties=0
    lookup={}
    while i<len(x):
        j=i+1
        while j<len(x) and x[j]==x[i]:
            j+=1
        lookup[x[i]]=(i+1+j)/2
        ties+=(j-i)**3-(j-i)
        i=j
    return [[lookup[v] for v in g["values"]] for g in gs],ties,len(x)


def mann(gs,p):
    r,ties,n=ranks(gs)
    m=len(r[0])
    total=m*(n-m)
    u=sum(r[0])-m*(m+1)/2
    var=total/12*(n+1-ties/(n*(n-1)))
    if var<=0:
        raise ValueError("zero_rank_variance")
    if not ties and n<=p.get("exactThreshold",20) and comb(n,m)<=300000:
        tail=sum(abs(sum(c)-m*(n+1)/2)>=abs(u-total/2) for c in combinations(range(1,n+1),m))
        pv=tail/comb(n,m)
        note="无并列，枚举全部秩组合的双尾概率"
    else:
        pv=erfc(max(abs(u-total/2)-.5,0)/sqrt(2*var))
        note="平均秩，并列校正方差与 0.5 连续性校正，双尾正态近似"
    diff=median(x-y for x in gs[0]["values"] for y in gs[1]["values"])
    return dict(U=u,U2=total-u,pValue=pv,difference=diff,hodgesLehmann=diff),note


def chi_tail(h,df):
    # Q(df/2,h/2) by upward recurrence from 1 or 1/2.
    z=h/2
    if not z:
        return 1.
    a=.5 if df%2 else 1.
    q=erfc(sqrt(z)) if df%2 else exp(-z)
    while a<df/2:
        q+=exp(a*log(z)-z-lgamma(a+1))
        a+=1
    return min(q,1.)


def kruskal(gs,p,alpha):
    r,ties,n=ranks(gs)
    c=1-ties/(n**3-n)
    if not c:
        raise ValueError("zero_rank_variance")
    h=12/(n*(n+1)*c)*sum(len(g)*(mean(g)-(n+1)/2)**2 for g in r)
    df=len(gs)-1
    method=p.get("dunnCorrection","holm")
    if method not in ("holm","bonferroni"):
        raise ValueError("invalid_correction")
    pairs=[]
    for i,j in combinations(range(len(r)),2):
        d=mean(r[i])-mean(r[j])
        z=d/sqrt(n*(n+1)/12*c*(1/len(r[i])+1/len(r[j])))
        pairs.append((erfc(abs(z)/sqrt(2)),gs[i]["groupId"],gs[j]["groupId"],d,z))
    result=[]
    adj=0
    for rank,(raw,a,b,d,z) in enumerate(sorted(pairs)):
        adj=min(1,max(adj,raw*(len(pairs)-rank))) if method=="holm" else min(1,raw*len(pairs))
        result.append(pair(a,b,d,z,None,raw,adj,"Dunn "+method,alpha))
    return dict(H=h,df=df,pValue=chi_tail(h,df),tieCorrection=c),result,"并列校正 H，χ² 近似与 Dunn 双尾正态比较 · "+method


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
    v=unwrap(two_way_anova(dict(factorA=dict(name=p.get("factorAName","组"),levels=[g["name"] for g in gs]),
                                factorB=dict(name=p.get("factorBName","行"),levels=labels),cells=cells)))
    rows=[dict(rowLabel=x,ss=v["ss"+x],df=v["df"+x],ms=v["ms"+x],stat=v.get("F"+x),
               pValue=v.get("pValue"+x),effectSize=v.get("partialEtaSquared"+x)) for x in ("A","B","AB","Error")]
    return dict({k:x for k,x in v.items() if isinstance(x,(int,float))},pValue=v["pValueAB"]),rows


def simpson(lo,hi,n):
    dx=(hi-lo)/n
    return [(lo+i*dx,dx/3*(1 if i in (0,n) else 2 if i%2==0 else 4)) for i in range(n+1)]


@lru_cache(maxsize=256)
def family_tail(t,df,ns,method):
    # Condition on common chi scale and either minimum normal or control mean.
    # Integrate survival directly to avoid cancellation at small p.
    if len(ns)==2:
        return p_two_sided(t,df)
    if not t:
        return 1.
    normal=[(x,w*exp(-x*x/2)/sqrt(2*pi),erfc(x/sqrt(2))/2) for x,w in simpson(-9,9,144)]
    center=sqrt(df)
    ratio=[sqrt(n/ns[0]) for n in ns[1:]]
    def tail(a):
        total=0
        if method=="tukey":
            for x,w,s in normal:
                high=erfc(x/sqrt(2)+a)/2
                mass=max(0,s-high)
                # s^(k-1) - mass^(k-1)
                total+=w*len(ns)*high*sum(s**j*mass**(len(ns)-2-j) for j in range(len(ns)-1))
        else:
            for x,w,_ in normal:
                union=0
                for r in ratio:
                    z=a*sqrt(1+r*r)
                    prob=(erfc((z-r*x)/sqrt(2))+erfc((z+r*x)/sqrt(2)))/2
                    union+=(1-union)*prob
                total+=w*union
        return total
    lo=max(0,center-9)
    hi=min(center+9,(center+9)*center*12/t)
    if hi<=lo:
        return 0.
    weights=[(x,w*exp((df-1)*log(x)-x*x/2-(df/2-1)*log(2)-lgamma(df/2)))
             for x,w in simpson(lo,hi,192) if x>0]
    return min(1,fsum(w*tail(t*x/center) for x,w in weights if w>1e-24))


def anova(gs,p,alpha,test):
    method=p.get("multipleComparison","holm") if test=="one_way_anova" else test.partition("multiple_comparisons_")[2]
    if test!="one_way_anova" and test!="multiple_comparisons_"+method:
        raise ValueError("invalid_analysis")
    if method not in ("holm","bonferroni","none","tukey","dunnett"):
        raise ValueError("invalid_correction")
    raw=one_way_anova(groups=[{k:g[k] for k in ("groupId","name","values")} for g in gs])
    v=unwrap(raw)
    rows=[dict(rowLabel=x,ss=v["ss"+x],df=v["df"+x],ms=v.get("ms"+x),stat=v["F"] if x=="Between" else None,
               pValue=v["pValue"] if x=="Between" else None) for x in ("Between","Within","Total")]
    cm=[]
    note=None
    if method in ("holm","bonferroni"):
        for r in unwrap(compare_means(source=raw,method=method,alpha=alpha,pairs=p.get("pairs")))["comparisons"]:
            cm.append(pair(r["groupA"]["groupId"],r["groupB"]["groupId"],r["meanDifference"],r["t"],r["df"],
                           r["rawPValue"],r["adjustedPValue"],method,alpha))
    elif method!="none":
        items=list(v["groups"])
        if method=="dunnett":
            ctrl=p.get("controlGroupId")
            if ctrl not in v["groupIds"]:
                raise ValueError("missing_control_group")
            items.sort(key=lambda g:g["groupId"]!=ctrl)
            pairs=[(g,items[0]) for g in items[1:]]
            note="Dunnett · 共享对照条件多元 t 双尾积分"
        else:
            pairs=combinations(items,2)
            note="Tukey-Kramer · pooled MSE，Studentized range 积分"
        note+=" · χ 尺度与正态变量 Simpson 数值近似，极端尾部精度有限"
        df=v["dfWithin"]
        for a,b in pairs:
            d=a["mean"]-b["mean"]
            t=d/sqrt(v["msWithin"]*(1/a["n"]+1/b["n"]))
            stat=abs(t)*sqrt(2) if method=="tukey" else t
            adj=family_tail(abs(t),df,tuple(g["n"] for g in items),method)
            cm.append(pair(a["groupId"],b["groupId"],d,stat,df,p_two_sided(t,df),adj,method,alpha))
    return {k:x for k,x in v.items() if isinstance(x,(float,int))},cm,rows,note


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
    n=len(x)
    xm,ym=(0,0) if origin else (mean(x),mean(y))
    xx=sum((u-xm)**2 for u in x)
    yy=sum((v-ym)**2 for v in y)
    if yy==0 or xx==0:
        raise ValueError("zero_response_variance")
    b=sum((u-xm)*(v-ym) for u,v in zip(x,y))/xx
    a=ym-xm*b
    residuals=[v-(a+b*u) for u,v in zip(x,y)]
    sse=sum(r*r for r in residuals)
    df=n-(1 if origin else 2)
    mse=sse/df
    se=sqrt(mse/xx)
    t=b/se if se else None
    pv=p_two_sided(t,df) if se else 0.
    r2=1-sse/yy
    adj=1-(1-r2)*(df+1)/df
    base=0 if origin else 1/n
    v=dict(slope=b,intercept=a,slopeSE=se,interceptSE=sqrt(mse*(base+xm*xm/xx)),
           r2=r2,adjR2=adj,t=t,F=t*t if se else None,pValue=pv,df=df)
    curve=[]
    for i in range(101):
        u=min(x)+(max(x)-min(x))*i/100
        z=a+b*u
        h=critical(df)*sqrt(mse*(base+(u-xm)**2/xx))
        curve.append(dict(x=u,y=z,low=z-h,high=z+h))
    return dict(model="linear_regression",equation="Y = intercept + slope × X",r2=r2,adjR2=adj,
                residuals=residuals,curvePoints=curve,ci95=curve),v


def solve(matrix,b):
    m=[r+[v] for r,v in zip(matrix,b)]
    for i in range(len(b)):
        j=max(range(i,len(b)),key=lambda j:abs(m[j][i]))
        m[i],m[j]=m[j],m[i]
        pivot=m[i][i]
        if abs(pivot)<1e-24:
            raise ValueError("fit_not_converged · 雅可比矩阵奇异")
        m[i]=[z/pivot for z in m[i]]
        for j,row in enumerate(m):
            if j!=i:
                m[j]=[x-row[i]*y for x,y in zip(row,m[i])]
    return [row[-1] for row in m]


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
    theta=[min(y),max(y),median(u),1 if y[-1]>y[0] else -1]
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

    def cost(params):
        return sum((v-model(z,params)[0])**2 for z,v in zip(u,y))
    loss=cost(theta)
    damping=.001
    for iteration in range(1,min(p.get("maxIter",300),2000)+1):
        f,jac=zip(*(model(z,theta) for z in u))
        cols=[[row[i] for row in jac] for i in free]
        gram=[[sum(x*y for x,y in zip(a,b)) for b in cols] for a in cols]
        rhs=[sum(d*(v-w) for d,v,w in zip(col,y,f)) for col in cols]
        for i,row in enumerate(gram):
            row[i]*=1+damping
        delta=solve(gram,rhs)
        trial=theta[:]
        for i,d in zip(free,delta):
            trial[i]+=d
        updated=cost(trial)
        if updated<=loss and trial[1]>trial[0]:
            change=loss-updated
            loss,theta=updated,trial
            if loss<1e-24*n*span**2 or (change<=1e-11*loss and damping<.1):
                break
            damping=max(1e-12,damping/3)
        else:
            damping*=10
            if damping>1e12:
                raise ValueError(failure)
    else:
        raise ValueError(failure)
    lo,hi,mid,hill=theta
    if not all(map(isfinite,theta)) or not min(u)<=mid<=max(u) or not .001<abs(hill)<100 or not -300<mid<300:
        raise ValueError(failure)
    # Check identifiability of the final *undamped* Jacobian.
    derivatives=[model(z,theta)[1] for z in u]
    columns=[[row[i] for row in derivatives] for i in free]
    lengths=[sqrt(sum(v*v for v in c)) for c in columns]
    if not min(lengths):
        raise ValueError(failure)
    unit=[[v/norm for v in c] for c,norm in zip(columns,lengths)]
    gram=[[sum(v*w for v,w in zip(a,b)) for b in unit] for a in unit]
    for i in range(len(free)):
        if solve(gram,[int(i==j) for j in range(len(free))])[i]>1e12:
            raise ValueError(failure)
    k=len(free)+1
    aicc=n*log(loss/n)+2*k+2*k*(k+1)/(n-k-1) if n>k+1 and loss>0 else None
    v=dict(Bottom=lo,Top=hi,logIC50=mid,IC50=10**mid,HillSlope=hill,
           r2=1-loss/sum((z-mean(y))**2 for z in y),AICc=aicc,iterations=iteration)
    curve=[]
    for i in range(151):
        z=min(u)+(max(u)-min(u))*i/150
        curve.append(dict(x=10**z if raw else z,y=model(z,theta)[0]))
    return dict(model="four_pl",equation="Bottom + (Top−Bottom)/(1+10^((logIC50−logX)×HillSlope))",
                ic50=v["IC50"],r2=v["r2"],iterations=iteration,curvePoints=curve,
                residuals=[v-model(z,theta)[0] for z,v in zip(u,y)]),v
