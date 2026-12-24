"""Independent small-sample references, exercised through the sealed JSONL bridge."""
import hashlib
import json
import math
import subprocess
import re
from pathlib import Path


def student_tail(t,df):
    # x=sqrt(df) tan(theta) in the normalized Student density.
    a=math.atan(abs(t)/math.sqrt(df))
    h=(math.pi/2-a)/40000
    return 2*math.gamma((df+1)/2)/math.gamma(df/2)/math.sqrt(math.pi)*h*math.fsum(
        math.cos(a+(i+.5)*h)**(df-1) for i in range(40000))


def angular_tail(k):
    # For three equal groups the standardized contrasts are projections
    # of an isotropic 2D normal onto axes 60 degrees apart. Marginalize
    # squared radius analytically, then integrate direction independently.
    def survival(theta):
        m=max(math.cos(theta-j*math.pi/3)**2 for j in range(k))
        return (1+13.5/(6*m))**-3
    return math.fsum(survival(math.pi*(i+.5)/60000) for i in range(60000))/60000


def check_prism(client,root,require):
    numbers=[]
    xml=[]
    errors=[]
    methods=set()
    def call(m,**p):
        methods.add(m)
        return client.call("prism."+m,p)
    def reject(m,reason,**p):
        r=client.raw("prism."+m,p)
        require(not r["ok"] and reason in str(r["error"]),m+" expected "+reason+" got "+str(r.get("error")))
        errors.append(reason)
    def near(test,key,value,expected,source,tol=1e-8):
        delta=abs(value-expected)
        require(delta<=tol,"%s %s expected %r got %r"%(test,key,expected,value))
        numbers.append(dict(method=test,key=key,actual=value,reference=expected,absoluteError=delta,tolerance=tol,derivation=source))
    def make(kind,text):
        t=call("table.create",kind=kind)["table"]
        return call("table.paste",tableId=t["tableId"],text=text,mode="replace")["table"]
    def run(table,test,**p):
        a=call("analysis.run",tableId=table,test=test,params=p)["analysis"]
        source=a["engineProvenance"]
        require(source["method"]==test and source["parameters"]["alpha"]==p.get("alpha",.05) and
                all(source["versions"].get(k) for k in ("scipy","numpy","statsmodels","scikit-posthocs")), "analysis provenance")
        if test in ("ttest_paired","mann_whitney","kruskal_wallis","linear_regression","four_pl",
                    "multiple_comparisons_tukey","multiple_comparisons_dunnett"):
            require(a["unverifiedExternal"] and a["unverifiedNote"],"missing phase two diagnostic")
        return a
    def validate(r,label):
        blob=r["svg"].encode()
        doc=dict(re.findall(r'(width|height)="([^"]+)"',r["svg"].split(">")[0]))
        namespace=subprocess.check_output(["/usr/bin/xmllint","--xpath","namespace-uri(/*)","-"],input=blob)
        require(namespace.strip()==b"http://www.w3.org/2000/svg","SVG namespace")
        require(set(re.findall(r"<([a-zA-Z]+)",r["svg"]))<=set("svg rect line path circle polygon text tspan g title desc metadata clipPath defs pattern".split()),"non-vector element")
        sanitized=re.sub(rb'\sxmlns="http://www\.w3\.org/2000/svg"',b'',blob)
        lower=sanitized.lower()
        require(not any(x in lower for x in (b'http://',b'https://',b'base64',b'<script',b'<image',b'href=',b'src=')),"unsafe SVG")
        bad_urls=[u for u in re.findall(rb'url\(([^)]+)\)',lower) if not u.strip().strip(b'\'"').startswith(b'#')]
        require(not bad_urls,"unsafe SVG external url(): "+repr(bad_urls))
        require(hashlib.sha256(blob).hexdigest()==r["svgSha256"],"SVG digest")
        check=subprocess.run(["/usr/bin/xmllint","--noout","-"],input=blob,capture_output=True)
        require(check.returncode==0 and not check.stderr,"xmllint "+str(check.stderr))
        xml.append(dict(label=label,bytes=len(blob),width=doc.get("width"),height=doc.get("height"),layers=re.findall(r'data-layer="([0-9]+)"',r["svg"]),sha256=r["svgSha256"],xmllint=check.returncode))
        return doc

    project=client.call("project.create_demo",dict(parent=str(root)))
    directory=Path(project["projectPath"])
    frozen=client.call("document.view")["frozen"]["display"]
    unbound=call("workspace")["paperBinding"]
    require(unbound["analysisId"] is None and not unbound["stale"] and unbound["pValue"] is None and
            client.call("stats.view")["available"],"unbound workspace must use legacy result")
    t=make("column","1\t3\n2\t5\n3\t7")
    tid=t["tableId"]
    require(t["validCount"]==6,"Column TSV")
    for test,df in [("ttest_independent",4),("ttest_welch",50/17),("ttest_paired",2)]:
        a=run(tid,test)
        v=a["values"]
        stat=-3*math.sqrt(3 if test=="ttest_paired" else .6)
        why="X=1,2,3 Y=3,5,7 var=1,4 diff=-3 SD(diff)=1 · tan substitution Student density"
        for key,ref in [("t",stat),("df",df),("pValue",student_tail(stat,df))]:
            near(test,key,v[key],ref,why)
        if test=="ttest_paired":
            near(test,"dz",v["dz"],-3,why)
            near(test,"ciLow",v["ciLow"],-3-math.sqrt(2*.95**2/(1-.95**2)/3),"df=2 closed quantile")
    aid=a["analysisId"]
    from runtime.authoritative_stats import stats
    for method,ref in (("shapiro",stats.shapiro([1,2,3])), ("levene",stats.levene([1,2,3],[3,5,7])),
                       ("bartlett",stats.bartlett([1,2,3],[3,5,7])), ("pearson",stats.pearsonr([1,2,3],[3,5,7])),
                       ("spearman",stats.spearmanr([1,2,3],[3,5,7])), ("wilcoxon",stats.wilcoxon([-2,-3,-4]))):
        opts=dict(selectedGroups=["group-0001"]) if method=="shapiro" else {}
        near(method,"pValue",run(tid,method,**opts)["values"]["pValue"],ref.pvalue,"SciPy reference")

    bind=call("analysis.select_for_paper",analysisId=aid)
    require(bind["documentDynamicUpdated"] and bind["frozenUnchanged"],"binding")
    def check_paper(stale):
        b=call("workspace")["paperBinding"]
        d=client.call("document.view")
        stats=client.call("stats.view")
        require(b["stale"]==stale and b["analysisId"]==aid and d["frozen"]["display"]==frozen,"binding or frozen changed")
        if stale:
            require(b["pValue"] is None and not stats["available"] and "待刷新" in d["dynamic"]["display"],"stale P")
        else:
            require(stats["result"]["values"]["pValue"]==b["pValue"] and ("%.11f"%b["pValue"]) in d["dynamic"]["display"],"wrong paper P")
        return b["pValue"]
    original=check_paper(False)
    g=call("graph.render",tableId=tid,analysisId=aid)["graph"]
    require(call("analysis.select_for_paper",analysisId=aid)["paperBinding"]["pValue"]==original,
            "binding with existing graphs")
    cell=dict(row=1,columnId=t["columns"][0][0])
    call("table.edit",tableId=tid,edits=[dict(cell,value=1.5)])
    require(check_paper(False)!=original and call("graph.render",graphId=g["graphId"])["svgSha256"]!=g["svgSha256"],"edit did not refresh graph and P")
    # V0.6.2 paired tolerance skips 1 incomplete pair (2 remain); excluding 2 rows drops below minimum and turns stale.
    pair_cells=[cell,dict(row=2,columnId=t["columns"][0][0])]
    call("table.exclude",tableId=tid,action="exclude",cells=pair_cells,reason="复核")
    check_paper(True)
    client.call("history.undo",dict(role="data"))
    check_paper(False)
    client.call("history.redo",dict(role="prism"))
    check_paper(True)
    client.call("project.create_demo",dict(parent=str(root)))
    require(not call("workspace")["tables"],"project state leaked")
    client.call("project.open",dict(path=str(directory)))
    check_paper(True)
    require(call("workspace")["tables"][0]["excludedCount"]==2,"exclusion lost")
    private=directory/".labarchive_workstation"/"prism_workspace.json"
    def corrupt_cache():
        snapshot=json.loads(private.read_text())
        snapshot["paperBinding"]={"analysisId":aid,"pValue":.98765}
        analysis=next(item for item in snapshot["analyses"] if item["analysisId"]==aid)
        analysis["values"]={"pValue":.98765}
        analysis.pop("resultVersion",None)
        private.write_text(json.dumps(snapshot))
        client.call("project.open",dict(path=str(directory)))
    corrupt_cache()
    check_paper(True)
    call("table.exclude",tableId=tid,action="include",cells=pair_cells)
    check_paper(False)
    call("table.edit",tableId=tid,edits=[dict(cell,value=1)])
    require(check_paper(False)==original,"restore mismatch")
    corrupt_cache()
    require(check_paper(False)==original,"reopen trusted stale cached P")
    call("table.edit",tableId=tid,edits=[dict(cell,value=1.5)],recomputeLinked=False)
    check_paper(True)
    call("table.edit",tableId=tid,edits=[dict(cell,value=1)])
    check_paper(False)
    tied=run(tid,"mann_whitney")["values"]
    near("mann_whitney","U tied",tied["U"],.5,"one half tie")
    near("mann_whitney","P tied",tied["pValue"],math.erfc(3.5/math.sqrt(10.2)),"U=.5 corrected variance 5.1 continuity .5")
    t3=make("column","1\t4\t7\n2\t5\t8\n3\t6\t9")["tableId"]
    ids=["group-0001","group-0002"]
    mw=run(t3,"mann_whitney",selectedGroups=ids)["values"]
    near("mann_whitney","exact P",mw["pValue"],.1,"two extreme partitions of C(6,3)")
    near("mann_whitney","HL",mw["difference"],-3,"median of nine differences")
    one=run(t3,"one_way_anova")
    near("one_way_anova","F",one["values"]["F"],27,"SS between 54/2 divided by SS within 6/6")
    near("one_way_anova","pValue",one["values"]["pValue"],.001,"F(2,6) survival (1+27/3)^-3")
    for method in ["holm","bonferroni","tukey","dunnett"]:
        test="multiple_comparisons_"+method
        a=run(t3,test,controlGroupId=ids[0])
        item=a["comparisons"][0]
        if method in ("holm","bonferroni"):
            ref=student_tail(math.sqrt(13.5),6)*(2 if method=="holm" else 3)
            why="pooled MSE=1 t²=13.5 df6 · tan integral times rank multiplier"
        else:
            ref=angular_tail(3 if method=="tukey" else 2)
            why="3 equal groups · independent angular integral of max absolute contrast, 3 or 2 axes spaced pi/3"
            near(test,"stat",item["stat"],math.sqrt(27 if method=="tukey" else 13.5),"MSE=1 equal n=3")
        if method=="dunnett":
            direct=stats.dunnett([4,5,6],[7,8,9],control=[1,2,3],random_state=42)
            for i,c in enumerate(a["comparisons"]):
                near(test,"seededP",c["adjustedPValue"],float(direct.pvalue[i]),"SciPy random_state=42",1e-14)
        near(test,"adjustedPValue",item["adjustedPValue"],ref,why,2e-4 if method=="dunnett" else 2e-6)
        if method=="dunnett":
            require(len(a["comparisons"])==2 and all(c["groupB"]==ids[0] for c in a["comparisons"]),"Dunnett control")
    reject("analysis.run","missing_control_group",tableId=t3,test="multiple_comparisons_dunnett")
    kw=run(t3,"kruskal_wallis")
    near("kruskal_wallis","H",kw["values"]["H"],7.2,"mean ranks 2,5,8")
    near("kruskal_wallis","pValue",kw["values"]["pValue"],math.exp(-3.6),"chi-square df2")
    near("kruskal_wallis","Dunn Holm",kw["comparisons"][0]["adjustedPValue"],3*math.erfc(6/math.sqrt(10)),"rank diff 6 variance 5 family size 3")
    tied_kw=run(tid,"kruskal_wallis",dunnCorrection="bonferroni")
    near("kruskal_wallis","tie correction",tied_kw["values"]["tieCorrection"],1-6/210,"one tie of length two among six ranks")
    near("kruskal_wallis","Dunn Bonferroni",run(t3,"kruskal_wallis",dunnCorrection="bonferroni")["comparisons"][-1]["adjustedPValue"],
         3*math.erfc(3/math.sqrt(10)),"rank diff 3 variance 5 family size 3")
    tg=make("grouped","1\t3\t5\t7\n3\t5\t9\t11")
    gid=tg["tableId"]
    two=run(gid,"two_way_anova")["values"]
    for key,ref in dict(FA=25,FB=9,FAB=1,partialEtaSquaredAB=.2,pValueAB=student_tail(1,4)).items():
        near("two_way_anova",key,two[key],ref,"SS A,B,AB,E=50,18,2,8 MSE=2 F(1,4)=t4²")
    sub=dict(row=2,groupId="group-0001",subcolumnId="sub-0002")
    call("table.edit",tableId=gid,edits=[dict(sub,value=None)])
    unbal=run(gid,"two_way_anova")["values"]
    require(unbal["dfError"]==3 and math.isfinite(unbal["FAB"]) and 0<=unbal["pValueAB"]<=1,"unbalanced two_way_anova Type III SS")
    call("table.edit",tableId=gid,edits=[dict(sub,value=5)])
    require(run(gid,"ttest_paired")["values"]["df"]==3,"aligned grouped pairs")
    reject("analysis.run","paired_alignment_mismatch",tableId=gid,test="ttest_paired",params={"pairing":{"subcolumnPairs":[[1,1],[2,1]]}})
    def structure(op,**q):
        return call("table.structure",tableId=gid,op=op,payload=q)["table"]
    expanded=structure("add_subcolumn",groupId=ids[1],name="C")
    newsub=expanded["columns"][-1][0]
    require(len(expanded["columns"])==5,"add subcolumn")
    structure("rename_subcolumn",groupId=ids[1],subcolumnId=newsub,name="D")
    structure("remove_subcolumn",groupId=ids[1],subcolumnId=newsub)
    structure("add_rows",count=1)
    structure("remove_row",row=3)
    require(structure("reorder_groups",groupIds=ids[::-1])["columns"][0][0]=="sub-0003","stable IDs on reorder")
    require(structure("reorder_groups",groupIds=ids)["layout"]["cells"]==tg["layout"]["cells"],"group structure changed unrelated cells")
    xy=make("xy","1\t3\n2\t5\n3\t7")
    xid=xy["tableId"]
    line=run(xid,"linear_regression")
    near("linear_regression","R²",line["curveFit"]["r2"],1,"y=2x+1")
    run(xid,"ttest_paired")
    call("table.edit",tableId=xid,edits=[dict(seriesId="y-0001",row=2,value=None)])
    xy_skip=run(xid,"ttest_paired")
    require(xy_skip["values"]["skippedPairs"]==1 and xy_skip["values"]["completePairs"]==2,"xy paired tolerance skips 1 incomplete pair")
    call("table.edit",tableId=xid,edits=[dict(seriesId="y-0001",row=1,value=None)])
    reject("analysis.run","至少需要 2 对",tableId=xid,test="ttest_paired")
    call("table.paste",tableId=xid,text="1\t3\n2\t5\n3\t8\n4\t9\n5\t11")
    line=run(xid,"linear_regression")
    for key,ref in dict(slope=2,intercept=1.2,slopeSE=math.sqrt(.8/30),r2=40/40.8,F=150,pValue=student_tail(math.sqrt(150),3)).items():
        near("linear_regression",key,line["values"][key],ref,"x=1..5 y=3,5,8,9,11 Sxx=10 SSE=.8 df3")
    require(len(line["curveFit"]["ci95"])==101 and line["curveFit"]["ci95"][50]["low"]<7.2,"CI band")
    text="\n".join("%s\t%s"%(x,2+8/(1+(x/5)**1.3)) for x in [.1,.3,1,2,3,5,7,10,20,50,100])
    dose=make("xy",text)["tableId"]
    fit=run(dose,"four_pl")
    for key,ref in dict(Bottom=2,Top=10,HillSlope=-1.3,IC50=5,r2=1).items():
        near("four_pl",key,fit["values"][key],ref,"synthetic y=2+8/(1+(x/5)^1.3)",1e-6)
    reject("analysis.run","fit_not_converged",tableId=dose,test="four_pl",params=dict(maxIter=1))
    flat=make("xy","1\t3\n2\t3\n3\t3\n4\t3\n5\t3")["tableId"]
    reject("analysis.run","fit_not_converged",tableId=flat,test="four_pl")
    zero=make("column","1\t2\n1\t2")["tableId"]
    reject("analysis.run","zero_within_variance",tableId=zero,test="ttest_paired")
    reject("analysis.run","invalid_alpha",tableId=tid,test="ttest_welch",params=dict(alpha=0))
    graphids=[]
    plots=[("bar_scatter",t3,one),("scatter_mean",t3,one),("box_whisker",t3,one),
           ("grouped_bar_scatter",gid,None),("xy_line_fit",xid,line),("xy_line_fit",dose,fit)]
    for typ,table,analysis in plots:
        graph=call("graph.render",tableId=table,analysisId=analysis["analysisId"] if analysis else None)["graph"]
        graphid=graph["graphId"]
        graphids.append(graphid)
        for i,palette in enumerate(["nature","science","cell","grayscale","okabe_ito"]):
            style=dict(chartType=typ,palette=palette,title='μm & <X> "OD₄₅₀"',errorBars=["sd","sem","ci95","none","sd"][i])
            r=call("graph.update_style",graphId=graphid,style=style)
            doc=validate(r,typ+" "+palette)
            require("&amp;" in r["svg"] and "&lt;X&gt;" in r["svg"],"escape text")
            require(r["svgSha256"]==call("graph.render",graphId=graphid)["svgSha256"],"unstable SVG")
            if table==t3:
                require(sorted(xml[-1]["layers"])==["0","1","2"],"bracket collision")
            if table==xid:
                require('data-role="ci-band"' in r["svg"] or "<polygon" in r["svg"],"missing confidence band")
    reject("graph.update_style","y_range_does_not_cover_data",graphId=graphids[0],style=dict(yAxis=dict(mode="manual",min=0,max=1)))
    manual=call("graph.update_style",graphId=graphids[1],style=dict(yAxis=dict(mode="manual",min=-3,max=15,step=3)))
    require(">15</text>" in manual["svg"] and ">-3</text>" in manual["svg"],"manual axis range")
    reject("graph.export_svg","invalid_export_width",graphId=graphids[0],widthMm=0)
    f=call("figure.create",title="A & B",preset="2x2",slots=[dict(row=i//2+1,col=i%2+1,graphId=graphids[j]) for i,j in enumerate([0,2,3,5])])
    fid=f["figure"]["figureId"]
    doc=validate(f,"Figure 2x2")
    require(f["panelCount"]==4 and set("ABCD")<=set(re.findall(r'>([A-D])</text>',f["svg"])),"panel labels")
    require(f["svgSha256"]==call("figure.export_svg",figureId=fid,writeToProject=False)["svgSha256"],"unstable Figure")
    for preset in ["1x2","2x1","1x3","2x3"]:
        layout=call("figure.create",title=preset,preset=preset,slots=[dict(row=1,col=1,graphId=graphids[0])])
        require(len(layout["figure"]["slots"])==int(preset[0])*int(preset[2]),"slot count")
        validate(layout,"Figure "+preset)
    client.call("project.open",dict(path=str(directory)))
    saved=call("workspace")
    require(saved["figures"][0]["figureId"]==fid and saved["graphs"][-1]["style"]["palette"]=="okabe_ito","reopen styles")
    check_paper(False)
    exports=directory/"exports"
    exports.symlink_to(root,target_is_directory=True)
    reject("figure.export_svg","symlink_not_allowed",figureId=fid)
    exports.unlink()
    exports.mkdir()
    original_file=exports/"plot.svg"
    original_file.write_bytes(b"user file")
    for i,(k,opts) in enumerate([("graph",dict(graphId=graphids[0],widthMm=85)),("figure",dict(figureId=fid,widthMm=175)),("graph",dict(graphId=graphids[3],widthPx=930))],2):
        r=call(k+".export_svg",filename="plot.svg",**opts)
        doc=validate(r,"export "+k)
        require(doc.get("width")=={2:"85mm",3:"175mm",4:"930px"}[i],"wrong physical width")
        require(Path(r["savedPath"])==exports/("plot-%d.svg"%i) and Path(r["savedPath"]).read_text()==r["svg"],"overwrite")
    require(original_file.read_bytes()==b"user file","original overwritten")
    private=directory/".labarchive_workstation"/"prism_workspace.json"
    intact=private.read_bytes()
    private.rename(private.with_suffix(".bak"))
    private.symlink_to(original_file)
    reject("table.create","symlink_not_allowed",kind="xy")
    private.unlink()
    private.with_suffix(".bak").rename(private)
    require(private.read_bytes()==intact and original_file.read_bytes()==b"user file","private path isolation")
    require(client.call("document.upgrade_frozen")["frozen"]["value"]==original,"upgrade explicit frozen")
    client.call("project.open",dict(path=str(directory)))
    require(client.call("document.view")["frozen"]["value"]==original,"upgraded frozen lost on reopen")
    legacy=client.call("stats.configure",dict(source="workbook"))
    require(legacy["prismSummary"]["analysisId"] is None and not any(a["isPaperSource"] for a in call("workspace")["analyses"]),
            "legacy source did not clear cached binding marker")
    # A separate demo workbook exercises repeated imports through production grid edits.
    demo=client.call("project.create_demo",dict(parent=str(root)))
    book=Path(demo["projectPath"])/demo["roles"]["grayRecords"]
    initial_book=book.read_bytes()
    def grid(addr,value):
        client.call("grid.edit",dict(role="wb",cell=addr,value=str(value)))
    for i,value in enumerate([1,2,3,5,6,8],2):
        for col,item in dict(A="test-%d"%i,F="wb",G="L" if i<5 else "R",J="gray",T="units",U="yes",V="netIntDen",W=value).items():
            grid(col+str(i),item)
    def resync():
        return call("table.import_image",mode="wb",metric="netIntDen",channel="gray")
    table=resync()["table"]
    sync_id=table["tableId"]
    sw=run(sync_id,"ttest_independent")
    sync_aid=sw["analysisId"]
    sg=call("graph.render",tableId=sync_id,analysisId=sync_aid)
    call("analysis.select_for_paper",analysisId=sync_aid)
    snap=client.call("document.view")["frozen"]["display"]
    grid("W2",4)
    updated=resync()
    require(updated["table"]["tableId"]==sync_id and updated["table"]["columns"]==table["columns"] and
            updated["paperBinding"]["analysisId"]==sync_aid and updated["paperBinding"]["pValue"]!=sw["values"]["pValue"] and
            client.call("document.view")["dynamic"]["value"]==updated["paperBinding"]["pValue"] and
            call("graph.render",graphId=sg["graph"]["graphId"])["svgSha256"]!=sg["svgSha256"],"resync propagation")
    grid("T3","other")
    reject("table.import_image","mixed_units",mode="wb")
    grid("T3","units")
    grid("U3","no")
    grid("U4","no")
    invalid=resync()
    require(invalid["skippedExcludedCount"]==2 and invalid["paperBinding"]["stale"] and invalid["paperBinding"]["pValue"] is None,
            "insufficient resync did not invalidate old P")
    client.call("project.open",dict(path=demo["projectPath"]))
    require(client.call("document.view")["frozen"]["display"]==snap and not client.call("stats.view")["available"] and
            book.read_bytes()==initial_book,"workbook source or binding corrupted on reopen")
    grid("U4","yes")
    require(not resync()["paperBinding"]["stale"],"binding did not recover after corrected reimport")
    added=call("table.create",kind="column")["table"]["tableId"]
    csv=call("table.paste",tableId=added,mode="replace",hasHeaderRow=True,text="Ctrl,Drug,Notes\n1,2,编号\n3,,x")
    require(csv["textCellsKept"]==2 and csv["table"]["validCount"]==3 and csv["table"]["columns"][0][1]=="Ctrl",
            "CSV header, text and empty state")
    reject("table.exclude","cell_empty",tableId=added,cells=[dict(row=2,columnId="group-0002")],action="exclude")
    appended=call("table.paste",tableId=added,text="6\t7",mode="append")
    require(appended["table"]["rowCount"]==3 and appended["table"]["layout"]["cells"]["group-0002"]["3"]["value"]==7,
            "append shifted data")
    return dict(resync=dict(updated=True,staleAfterExclusions=True,reopen=True,recovered=True,originalUnchanged=True),
                bindingCases=["unbound legacy","explicit select after graph","edit refresh","exclude stale","undo redo",
                "switch projects","invalid reopen missing stale and version","valid reopen corrupted cache","deferred recompute",
                "frozen unchanged","explicit frozen upgrade and reopen","legacy reselect"],
                numeric=numbers,methods=sorted(set(n["method"] for n in numbers)),xml=xml,refusals=errors,
                iterations=fit["values"]["iterations"],bindingUndoReopen=True,symlinksRejected=True,uniqueExports=3)
