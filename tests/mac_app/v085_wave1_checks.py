"""Build 60. Synthetic projects, real MacRuntime, ImageJ 1.54p and scientific adapters."""
import json
import math
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.cck8_multisource import parse_spreadsheet_file, write_xlsx_sheets
from runtime.sample_images import encode_png

checks = []
metrics = {}


def check(ok, label):
    if not ok:
        raise AssertionError(label)
    checks.append(label)


def rejects(job, label):
    try:
        job()
    except (RuntimeErrorResponse, ValueError):
        checks.append(label)
        return
    raise AssertionError(label)


def fixtures(d):
    write_xlsx_sheets(d/"formula.xlsx", {"结果":[["对照","处理"],[1,2],["=2+3",4],[4,5],[5,7],[None,8]]})
    wells = {"A1":.1,"B1":1.1}
    layout = {"A1":"blank","B1":"ctrl"}
    groups = [dict(id="blank",name="空白",role="blank"),dict(id="ctrl",name="对照",role="control")]
    for letter, mid in [("C",1),("D",100)]:
        for i, dose in enumerate([.01,.1,1,10,100,1000],1):
            key = letter+str(i)
            layout[key] = key
            wells[key] = .1 + 1/(1+dose/mid)
            groups.append(dict(id=key,name=key,role="treatment",dose=dose,drug="处理 "+letter,doseUnit="μM"))
    rows = [[""]+list(range(1,13))]+[[c]+[wells.get(c+str(i),.1) for i in range(1,13)] for c in "ABCDEFGH"]
    write_xlsx_sheets(d/"plate.xlsx", {"24h":rows})
    return dict(groups=groups,sharedWells=layout,mode="ic50",metric="viability_pct")


def data(rt,d,root):
    f=d/"wide.csv"
    f.write_text("Ctrl,Test\n"+"1,1.25\n2,2.25\n"*2000+"1,0\n2,1\n"*500)
    rt.data_import_files(dict(paths=[str(f)],addToCck8=True))
    rt.cck8_update(dict(mode="viability",metric="viability_pct"))
    for i in range(2):
        if i:
            rt.project_open(str(root))
        out=rt.cck8_send_to_prism()
        a=out["workspace"]["analyses"][-1]
        metrics["wideP"]=a["values"]["pValue"]
        check([g["n"] for g in a["groupSummaries"]]==[5000,5000] and abs(metrics["wideP"]-1)<1e-12,
              "P0-01 full Welch "+str(i))
        meta=out["workspace"]["tables"][-1]["source"]["importedFiles"][0]
        check(meta["originalRows"]==5001 and meta["originalCols"]==2 and not meta["truncated"],"full provenance")
    rt.table_import_spreadsheets(dict(paths=[str(f)],strategy="separate"))
    check(rt.workbench.state["tables"][-1]["rowCount"]==5000,"separate n5000")
    rt.prism_call("prism.analysis.select_for_paper",dict(analysisId=a["analysisId"]))
    ws=rt.workbench.state
    next(t for t in ws["tables"] if t["tableId"]==a["tableId"])["source"]["importedFiles"][0]["truncated"]=True
    legacy=ws["tables"][-1]
    legacy["source"]["importedFiles"]=[dict(rowCount=3999,filename="wide.csv")]
    rt.workbench.save(ws)
    rt.project_open(str(root))
    rejects(lambda:rt.prism_call("prism.analysis.run",dict(tableId=legacy["tableId"],test="ttest_welch")),
            "legacy separate ambiguous boundary")
    check(not rt.workbench.paper() and not next(item for item in rt.workbench.state["analyses"] if item["analysisId"]==a["analysisId"])["values"],"legacy truncated stale")
    rejects(lambda:rt.reports_methods_text(dict(analysisId=a["analysisId"])),"no truncated legend")
    rejects(lambda:rt.prism_call("prism.analysis.select_for_paper",dict(analysisId=a["analysisId"])),"no truncated binding")
    fx=d/"formula.xlsx"
    check("A3" in parse_spreadsheet_file(fx)["warnings"][0],"P1-05 formula reference")
    big=d/"large.csv"
    big.write_text(("1,"*64+"1\n")*4001)
    for path,msg in [(fx,"A3"),(big,"截断")]:
        rt.cck8_update({"resetAll":True})
        rt.data_import_files(dict(paths=[str(path)],addToCck8=True))
        rt.project_open(str(root))
        state=rt.cck8_state()
        sh=state["session"]["sources"][0]["sheets"][0]
        check(not state["computed"]["ready"] and msg in sh["unavailable"],"persistent blocker "+msg)
        if path==fx:
            check(sh["formulaMissing"]==1 and "结果" in sh["unavailable"] and "Excel/WPS" in sh["unavailable"],"cache vs blank")
        else:
            check((sh["originalRows"],sh["originalCols"])==(4001,65),"full oversized dimensions")
        rejects(rt.cck8_send_to_prism,"blocked send "+msg)
        rejects(lambda:rt.table_import_spreadsheets(dict(paths=[str(path)])),"blocked merge "+msg)
    raw=d/"wrong.xlsx"
    write_xlsx_sheets(raw,{"Data":[["Ctrl","Test"]]+[[1,2]]*5000})
    with zipfile.ZipFile(raw) as src,zipfile.ZipFile(d/"dim.xlsx","w") as dest:
        for name in src.namelist():
            dest.writestr(name,src.read(name).replace(b'A1:B5001',b'A1'))
    check(parse_spreadsheet_file(d/"dim.xlsx")["sheets"][0]["rowCount"]==5000,"openpyxl wrong dimensions")
    rt.cck8_update({"resetAll":True})
    rt.data_import_files(dict(paths=[str(f)],addToCck8=True))
    src=rt.cck8_state()["session"]["sources"][0]
    (root/src["relPath"]).write_text("Ctrl,Test\n3,4")
    rejects(rt.cck8_send_to_prism,"digest changed")


def plate(rt,d,root,options):
    rt.data_import_files(dict(paths=[str(d/"plate.xlsx")],addToCck8=True))
    res=rt.cck8_update(options)
    fits=res["computed"]["ic50Fits"]
    metrics["fits"]=[[x["ic50"],x["rSquared"]] for x in fits]
    check(len(fits)==2 and all(abs(f["ic50"]-mid)<1e-5 and f["rSquared"]>.9999 for f,mid in zip(fits,[1,100])),"P1-04 dual fit")
    out=rt.cck8_send_to_prism()
    actual=out["workspace"]["analyses"][-1]["curveFit"]["seriesFits"]
    check(len(actual)==2 and all(abs(f["ic50"]-mid)<1e-4 for f,mid in zip(actual,[1,100])) and
          out["svg"].count("IC50 =")>=2,"two Prism curves")
    sid=res["session"]["sources"][0]["sourceId"]
    labels=dict(B1="S1",B2="S1",B3="S1",C1="S2",C2="S2",C3="S2")
    rt.cck8_update(dict(mode="viability",groups=options["groups"][:3],wellSamples={sid:labels},
                        sharedWells=dict(A1="blank",B1="ctrl",B2="ctrl",B3="ctrl",C1="C1",C2="C1",C3="C1")))
    rt.project_open(str(root))
    sent=rt.cck8_send_to_prism()
    t=sent["workspace"]["tables"][-1]
    check(not sent["analysisId"] and t["rowCount"]==1 and len(t["source"]["sampling"]["observations"])==2,"P1-02 grouped wells")
    rejects(lambda:rt.prism_call("prism.analysis.run",dict(tableId=t["tableId"],test="ttest_welch")),"no well pseudo-n")
    rt.cck8_update(dict(independentWells=True))
    check(rt.cck8_send_to_prism()["workspace"]["tables"][-1]["rowCount"]==3,"confirmed independent wells")
    path=rt._cck8_session_path()
    path.write_bytes(b'brokenJson')
    with patch("runtime.mac_bridge.tempfile.mkstemp",side_effect=OSError("full")):
        failed=rt.cck8_update(dict(resetAll=True))
        check(failed["backupFailed"] and not failed["saved"] and path.read_bytes()==b'brokenJson',"P1-08 failed backup")
    check(not rt.cck8_update(dict(mode="ic50"))["saved"] and path.read_bytes()==b'brokenJson',"no fake save")
    check(rt.cck8_update(dict(resetAll=True))["recovered"] and not rt.cck8_state().get("warning"),"explicit recovery")


def images(rt,root):
    (root/"images/shape.png").write_bytes(encode_png(800,600,bytes([150])*480000))
    image=rt.image_open("images/shape.png")
    p=dict(mode="wound",timepoint="0h",woundMethod="polygon",polygonClosed=True,points=[[135,113],[407,113],[135,318]])
    for bad in (dict(p,x=135,y=113,width=137,height=115),dict(p,points=[]),dict(p,polygonClosed=False),dict(mode="wound")):
        rejects(lambda:rt.image_measure(bad),"P0-02 invalid geometry")
    m=rt.image_measure(p)["measurement"]
    check(m["areaPx"]==27880 and m["roiType"]=="polygon","ImageJ triangle 27880")
    rt.history(True,"wb")
    check(not rt._measurement_rows(),"undo polygon")
    rt.history(False,"wb")
    rt.project_flush()
    rt.project_open(str(root))
    check(rt._measurement_rows()[0]["areaPx"]==27880,"reopen polygon")
    rt.image_open("images/shape.png")
    stale=dict(version=image["imageVersion"],sha=image["originalSha256"],angle=0,channel="gray")
    rejects(lambda:rt.image_measure(dict(p,imageGeometry=stale)),"P0-05 stale image version")
    for mode,metric in [("wound","healingRatePct"),("transwell","cellCount"),("if_ihc","positiveAreaPct")]:
        rows=[dict(rowId=f"r{i}",mode=mode,group="AB"[i//3],sample=f"S{i//3}",imageFile=f"{i}.png",
                   primaryMetric=metric,primaryValue=v,unit="%",channel="gray",timepoint="24h")
              for i,v in enumerate([10,11,14,19,26,35])]
        with patch.object(rt,"_measurement_rows",return_value=rows):
            if mode!="wound":
                sent=rt.image_send_to_prism(dict(mode=mode,metric=metric))
                t=sent["workspace"]["tables"][-1]
                check(not sent["analysisId"] and t["rowCount"]==1 and len(t["source"]["members"])==6,"sample mean "+mode)
                rejects(lambda:rt.prism_call("prism.analysis.run",dict(tableId=t["tableId"],test="ttest_welch")),"field pseudo-n "+mode)
                independent=rt.image_send_to_prism(dict(mode=mode,metric=metric,independentFields=True,saveAsNew=True))
                check(abs(independent["workspace"]["analyses"][-1]["values"]["pValue"]-.0752216353521)<1e-10,"confirmed fields "+mode)
            def send(**kw):
                return rt.prism_call("prism.table.import_image",dict(mode=mode,metric=metric,independentFields=True,**kw))["table"]
            t=send()
            tid=t["tableId"]
            cid=t["columns"][0][0]
            def cell(table):return table["layout"]["cells"][cid]["1"]["value"]
            rt.prism_call("prism.table.edit",dict(tableId=tid,edits=[dict(columnId=cid,row=1,value=99)]))
            rt.prism_call("prism.table.exclude",dict(tableId=tid,cells=[dict(columnId=cid,row=2)],action="exclude",reason="QC"))
            rows[0]["primaryValue"]=27
            t=send()
            check(cell(t)==27 and t["layout"]["cells"][cid]["2"]["excludedReason"]=="QC","P0-04 resync "+mode)
            saved=rt.workbench.state["tables"][-1]
            check(saved["source"]["readOnly"] and cell(saved)==99,"manual protection "+mode)
            rejects(lambda:rt.prism_call("prism.table.edit",dict(tableId=saved["tableId"],edits=[dict(columnId=cid,row=1,value=0)])),"read-only "+mode)
            snap=send(replaceExisting=False)
            dup=rt.prism_call("prism.table.structure",dict(tableId=tid,op="duplicate_table"))["table"]
            rt.prism_call("prism.table.structure",dict(tableId=tid,op="delete_table"))
            rows[0]["primaryValue"]=31
            live=send()
            check(live["tableId"] not in (snap["tableId"],dup["tableId"]) and cell(live)==31,"independent copies "+mode)
            rejects(lambda:send(targetTableId=snap["tableId"]),"reject snapshot "+mode)
            rejects(lambda:send(targetTableId=live["tableId"],parameters={"threshold":1}),"parameter conflict "+mode)
            check(send(rowIds=["r0","r3"])["tableId"]!=live["tableId"],"subset "+mode)


def wb(rt,root):
    for i,blot in enumerate("ABC"):
        rt._append_rows([dict(mode="wb",blotId=blot,laneIndex=j+1,group="Ctrl" if j==0 else "Drug",
            proteinName=name,proteinRole=role,peakAUC=val,primaryMetric="peakAUC",primaryValue=val,
            unit="intensity",included=True,channel="gray",roiType="wb-uniform-box",quantMethod="uniform_box",
            imageFile=name+".png",roiId=blot+name+str(j)) for j in range(2)
            for name,role,val in (("MockA","target",100+i if j==0 else 200+16*i),("Ref-1","internal",100))])
    rt._mark_grid_draft("wb")
    for mode in ("ratio","fold_change_per_blot"):
        rt.wb_slot_send_to_prism(dict(normalizationMode=mode,controlGroup="Ctrl",
            targets=[dict(targetProtein="MockA",internalProtein="Ref-1",blotIds=list("ABC"))]))
        a=rt.workbench.state["analyses"][-1]
        if mode=="ratio":
            check(abs(a["values"]["pValue"]-.006230216)<1e-8 and "区组" in str(a["notices"]),"ratio and pairing")
        else:
            check(a["status"]!="ok" and not a["values"] and all(k in str(a["notices"]) for k in ("恒为 1","精度损失","单样本")),"P1-03 fold")
    old=rt.project_summary()
    now=rt.project_open(str(root))
    check(old["projectId"]==now["projectId"] and old["projectSessionId"]!=now["projectSessionId"],"P0-03 same ID new session")
    for method in ("prism.table.create","wb_notebook.save","cck8.update","project.flush"):
        rejects(lambda:rt.dispatch(method,dict(projectId=old["projectId"],projectSessionId=old["projectSessionId"])),"late "+method)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        options=fixtures(d)
        for job in (data,plate,images,wb):
            rt=MacRuntime()
            try:
                root=Path(rt.project_create_demo(str(d))["projectPath"])
                if job==data: data(rt,d,root)
                if job==plate: plate(rt,d,root,options)
                if job==images: images(rt,root)
                if job==wb: wb(rt,root)
            finally:
                rt.close()
    print(json.dumps(dict(checks=checks,metrics=metrics,passed=True),ensure_ascii=False))


if __name__=="__main__":
    if len(sys.argv)>1:
        print(json.dumps(fixtures(Path(sys.argv[1]))))
    else:
        main()
