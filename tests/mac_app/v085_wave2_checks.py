"""Build 61. Synthetic files, real project persistence and ImageJ measurements."""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.cck8_multisource import write_xlsx_sheets
from runtime.sample_images import encode_png

checks=[]
metrics={}
grid=[["Ctrl","Test"],[1,2],[2,5],[4,9],[6,10]]


def check(ok, label):
    assert ok,label
    checks.append(label)


def rejects(job,label):
    try:
        job()
    except (RuntimeErrorResponse,ValueError):
        checks.append(label)
        return
    raise AssertionError(label)


def ids(result):
    return tuple(result[k+"Id"] for k in ("table","analysis","graph"))


def imports(rt,d,root):
    f=d/"plate.xlsx"
    g=d/"renamed.xlsx"
    write_xlsx_sheets(f,{"24h":grid})
    shutil.copyfile(f,g)
    counts=[]
    for path in [f,f,g]:
        x=rt.data_import_files(dict(paths=[str(path)],addToCck8=True))
        counts.append(len(x["cck8"]["session"]["sources"]))
    check(counts==[1,1,1],"06 same file and renamed")
    metrics["sources"]=counts
    check(len(list((root/"data/imports").glob("*.xlsx")))==1,"single backing asset")
    drop=rt.data_import_files(dict(paths=[str(f)]))["sources"]
    check(len(rt.cck8_update(dict(addSources=drop))["session"]["sources"])==1,"drop dedup")
    rt.cck8_update(dict(mode="viability",metric="viability_pct"))
    def send(**kw):
        return rt.cck8_send_to_prism(kw)
    def separate(**kw):
        return rt.table_import_spreadsheets(dict(paths=[str(g)],strategy="separate",**kw))["tables"][0]
    for job in (send,separate):
        out=job()
        tid,aid,gid=ids(out)
        check(all(ids(out)),job.__name__+" linked")
        call=rt.prism_call
        call("prism.analysis.run",dict(tableId=tid,analysisId=aid,test="ttest_paired",params=dict(alpha=.01)))
        call("prism.graph.update_style",dict(graphId=gid,style=dict(palette="cell",chartType="box_whisker",title="Paper")))
        table=next(t for t in rt.workbench.state["tables"] if t["tableId"]==tid)
        cid=table["columns"][0][0]
        call("prism.table.edit",dict(tableId=tid,edits=[dict(columnId=cid,row=1,value=99)]))
        call("prism.table.exclude",dict(tableId=tid,cells=[dict(columnId=cid,row=2)],action="exclude",reason="QC"))
        check(job(duplicatePolicy="skip")["skipped"],"skip live")
        check(ids(job())==(tid,aid,gid),"reuse triple")
        ws=rt.workbench.state
        t=next(t for t in ws["tables"] if t["tableId"]==tid)
        a=next(a for a in ws["analyses"] if a["analysisId"]==aid)
        style=next(g["style"] for g in ws["graphs"] if g["graphId"]==gid)
        check(style["palette"]=="cell" and style["title"]=="Paper" and style["chartType"]=="box_whisker","keep style")
        check(a["test"]=="ttest_paired" and a["params"]["alpha"]==.01 and a["inputDigest"]==t["inputDigest"],"custom recompute")
        check(t["layout"]["cells"][cid]["2"]["excludedReason"]=="QC","retain exclusion")
        check(t["layout"]["cells"][cid]["1"]["value"]!=99,"restore source")
        snap=ws["tables"][-1]
        check(snap["source"]["readOnly"] and snap["layout"]["cells"][cid]["1"]["value"]==99,"protect edited data")
        rejects(lambda:call("prism.table.edit",dict(tableId=snap["tableId"],edits=[])),"read only")
        saved=job(saveAsNew=True)
        check(saved["tableId"]!=tid,"independent snapshot")
        rt.project_flush()
        rt.project_open(str(root))
        check(ids(job())==(tid,aid,gid),"reopen original")
        call("prism.graph.update_style",dict(graphId=gid,action="delete"))
        call("prism.analysis.run",dict(analysisId=aid,action="delete"))
        call("prism.table.structure",dict(tableId=tid,op="delete_table"))
        fresh=job()
        check(fresh["tableId"] not in (tid,saved["tableId"],snap["tableId"]) and ids(job())==ids(fresh),"delete and retry")
    check(ids(send())!=ids(separate()),"isolate use")
    check(ids(separate(batchId="B"))!=ids(separate()),"isolate batch")
    check(ids(separate(timepoints={"0":"12h"}))!=ids(separate()),"isolate mapping")
    rt.cck8_update(dict(resetAll=True))
    csv=dict(name="set.csv",text="Ctrl,Test\n1,2\n2,5\n4,8\n")
    rt.data_import_files(dict(files=[csv],addToCck8=True))
    rt.cck8_update(dict(mode="viability"))
    check(ids(send())==ids(send()),"CSV send reuse")
    for strategy in ("separate","row_append","timepoint_merge"):
        def export():
            return rt.table_import_spreadsheets(dict(files=[csv,dict(csv,name="copy.csv")],strategy=strategy))
        one=export()
        check(one["sourceCount"]==1 and ids(one["tables"][0])==ids(export()["tables"][0]),"CSV "+strategy)
    multi=d/"multi.xlsx"
    write_xlsx_sheets(multi,{"24h":grid,"48h":grid})
    def merge():
        return rt.table_import_spreadsheets(dict(paths=[str(multi),str(multi)],strategy="separate"))
    tables=merge()
    check(len(set(tables["tableIds"]))==2 and tables["tableIds"]==merge()["tableIds"],"two sheets")
    rt.cck8_update(dict(resetAll=True))
    for batch in ("A","A","B"):
        rt.data_import_files(dict(paths=[str(multi)],addToCck8=True,batchId=batch))
    check(len(rt.cck8_state()["session"]["sources"])==4,"two sheets and batches")
    bad=d/"bad.xlsx"
    write_xlsx_sheets(bad,{"24h":[["C","T"],[1,"=2+1"]]})
    rejects(lambda:rt.table_import_spreadsheets(dict(paths=[str(bad)])),"formula still blocked")
    with patch.object(rt,"prism_call",wraps=rt.prism_call) as mock:
        real=mock._mock_wraps
        def fail(m,p):
            if m=="prism.graph.render":
                raise ValueError("test")
            return real(m,p)
        mock.side_effect=fail
        partial=separate(batchId="retry")
    repaired=separate(batchId="retry")
    check(partial["partialFailure"] and repaired["graphId"] and ids(partial)[:2]==ids(repaired)[:2],"retry graph")


def names(rt,d,root):
    call=rt.prism_call
    tid=call("prism.table.create",dict(kind="column",name="长"*54))["table"]["tableId"]
    call("prism.table.paste",dict(tableId=tid,text="1\t2\n2\t5\n4\t8\n6\t9",mode="replace",hasHeaderRow=False))
    aid=call("prism.analysis.run",dict(tableId=tid,test="ttest_welch"))["analysis"]["analysisId"]
    gid=call("prism.graph.render",dict(tableId=tid,analysisId=aid))["graph"]["graphId"]
    def style(**kw):
        return call("prism.graph.update_style",dict(graphId=gid,style=kw))["graph"]
    for chart,label in [("box_whisker","箱线图"),("violin","小提琴图"),("scatter_mean","均值散点图"),("before_after","配对图")]:
        g=style(chartType=chart)
        check(len(g["name"])<30 and label in g["name"]==g["style"]["title"],"09 auto "+chart)
    def rename(n):
        call("prism.table.structure",dict(tableId=tid,op="rename_table",payload=dict(name=n)))
    rename("new")
    check("new" in rt.workbench.state["graphs"][0]["style"]["title"] and "new" in rt.workbench.state["analyses"][0]["name"],"auto source")
    rt.workbench.call("undo",{},[])
    check("new" not in rt.workbench.state["graphs"][0]["name"],"undo names")
    rt.workbench.call("redo",{},[])
    call("prism.graph.update_style",dict(graphId=gid,action="rename",name="Manual-Graph"))
    style(title="NewTitle")
    call("prism.analysis.run",dict(action="rename",analysisId=aid,name="mine"))
    a=call("prism.analysis.run",dict(tableId=tid,analysisId=aid,test="ttest_paired"))["analysis"]
    check(a["name"]=="mine" and a["test"]=="ttest_paired","manual method")
    rename("changed")
    rt.project_flush()
    for legacy in (False,True):
        if legacy:
            file=rt.workbench.path
            data=json.loads(file.read_text())
            for obj in data["graphs"]+data["analyses"]+data["tables"]:
                obj.pop("nameMode",None)
                obj.pop("titleMode",None)
            file.write_text(json.dumps(data))
        rt.project_open(str(root))
        g=style(chartType="box_whisker")
        check(g["name"]=="Manual-Graph" and g["style"]["title"]=="NewTitle" and
              rt.workbench.state["analyses"][0]["name"]=="mine","manual reopen legacy="+str(legacy))


def wound(rt,d,root):
    (root/"images/shape.png").write_bytes(encode_png(800,600,bytes([150])*480000))
    rt.image_open("images/shape.png")
    def add(t):
        for g in ("A","B"):
            for i in ([2,0,1] if t==48 else [0,1,2]):
                if t==48 and g=="B" and i==1:
                    continue
                width=100 if not t else (80 if t==24 else 60)-i*5-(10 if g=="B" else 0)
                rt.image_measure(dict(mode="wound",group=g,sample=f"S{i}",timepoint=f"{t}h",
                    woundMethod="polygon",polygonClosed=True,points=[[10,10],[10+width,10],[10+width,110],[10,110]]))
    def send():
        return rt.image_send_to_prism(dict(mode="wound"))
    add(0)
    rejects(send,"07 baseline only")
    add(24)
    first=send()
    check(all(ids(first)) and ids(send())==ids(first),"24 h reuse")
    rt.prism_call("prism.analysis.select_for_paper",dict(analysisId=first["analysisId"]))
    check(bool(rt.workbench.paper()),"24 h bound")
    add(48)
    for i in range(3):
        if i==2:
            rt.project_flush()
            rt.project_open(str(root))
        out=send()
        check(ids(out)==ids(first) and len(out["workspace"]["tables"])==1,"migration links")
        t=out["workspace"]["tables"][0]
        check(t["kind"]=="grouped" and t["rowLabels"]=={"1":"24h","2":"48h"},"0h excluded")
        grid=[[t["layout"]["cells"][c[0]].get(row,{}).get("value") for c in t["columns"]] for row in ("1","2")]
        metrics["wound"]=grid
        check(grid==[[20,25,30,30,35,40],[40,45,50,50,None,60]],"sample slots")
        a=out["workspace"]["analyses"][0]
        check(a["status"]=="stale" and not a["values"] and not rt.workbench.paper(),"no old P")
        check("grouped" in out["workspace"]["graphs"][0]["style"]["chartType"],"linked chart")
    rows=rt._measurement_rows()
    for bad in [rows+[dict(rows[-1],rowId="ambiguous")],rows[:-1]+[dict(rows[-1],sample="")]]:
        rejects(lambda:rt.workbench.call("prism.table.import_image",dict(mode="wound"),bad),"ambiguous sample")
    check(len(rt.workbench.state["tables"])==1,"atomic rejection")


def geometry(rt,d,root):
    (root/"images/shape.png").write_bytes(encode_png(800,600,bytes([150])*480000))
    im=rt.image_open("images/shape.png",rotation_deg=.5)
    check(im["previewRotation"]==.5,"10 rotated source")
    for mode in ("wound","transwell","if_ihc"):
        roi=rt.image_roi(77,147,71,54)["roi"]
        check([roi[k] for k in ("x","y","width","height")]==[77,147,71,54],"10 "+mode+" pixel bounds")
    for x in (95,112):
        out=rt.measurement_manual_point("add",x,170)
        check(out["markers"][-1]["x"]==x,"point x")
    for i,x in enumerate((95,112)):
        check(rt.measurement_manual_point("delete",x,170)["netCount"]==1-i,"delete point")
    old=dict(version=im["imageVersion"],sha=im["originalSha256"],angle=0,channel="gray")
    rejects(lambda:rt.dispatch("image.roi",dict(x=77,y=147,width=71,height=54,imageGeometry=old)),"stale rotation")


if __name__=="__main__":
    if len(sys.argv)>1:
        write_xlsx_sheets(Path(sys.argv[1]),{"24h":grid})
    else:
        with tempfile.TemporaryDirectory() as tmp:
            for job in (imports,names,wound,geometry):
                d=Path(tmp)/job.__name__
                d.mkdir()
                rt=MacRuntime()
                try:
                    job(rt,d,Path(rt.project_create_demo(str(d))["projectPath"]))
                finally:
                    rt.close()
        print(json.dumps(dict(passed=True,checks=checks,metrics=metrics),ensure_ascii=False))
