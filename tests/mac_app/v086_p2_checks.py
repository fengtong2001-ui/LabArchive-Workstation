"""Build 62. Real offline project, failure injection only on the private copy."""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.sample_images import encode_png
from runtime.prism_svg import ET
from runtime.cck8_multisource import write_xlsx_sheets

checks = []


def check(ok, name):
    assert ok, name
    checks.append(name)


def rejected(fn, name):
    try:
        fn()
    except RuntimeErrorResponse:
        checks.append(name)
        return
    raise AssertionError(name)


def verify(runtime, tmp):
    project = runtime.project_create_demo(str(tmp))
    root = Path(project["projectPath"])
    lease = {k: project[k] for k in ("projectId", "projectSessionId")}

    def call(method, **p):
        return runtime.dispatch(method, {**lease, **p})

    def prism(method, **p):
        return call("prism." + method, **p)

    def table(kind, text, **kwargs):
        tid = prism("table.create", kind=kind, **kwargs)["table"]["tableId"]
        prism("table.paste", tableId=tid, mode="replace", text=text)
        return tid

    def ready(method, **params):
        result = call(method, prepareCommit=True, **params)
        check("pendingTicket" in result, method+" reached write boundary")
        return result["pendingTicket"]

    def cancel(ticket):
        check(call("operation.finish", ticket=ticket, commit=False)["cancelled"], "discard")
        rejected(lambda: call("operation.finish", ticket=ticket, commit=True), "no ticket replay")

    tid = table("column", "1\t8\n2\t9\n3\t10\n4\t11")
    aid = prism("analysis.run", tableId=tid, test="ttest_welch")["analysis"]["analysisId"]
    result = prism("graph.render", tableId=tid, analysisId=aid,
                   style=dict(chartType="bar_scatter", plotHeight=282, barOrientation="horizontal"))
    gid = result["graph"]["graphId"]
    path = ET.fromstring(result["svg"]).find(".//*[@data-role='sig-bracket-path']")
    check(path.get("data-axis") == "x" and "h-6" in path.get("d"), "01 horizontal axis")
    pk = path.get("data-pair-key")
    for offset in (160, -16, 0):
        chart = prism("graph.update_style", graphId=gid, style={"sigOverrides":{pk:{"dy":offset}}})
        path = ET.fromstring(chart["svg"]).find(".//*[@data-role='sig-bracket-path']")
        check(float(path.get("data-sig-dy")) == min(offset,float(path.get("data-max"))), "01 clamp "+str(offset))
    prism("analysis.select_for_paper", analysisId=aid)
    contingency = table("contingency", "12\t5\n6\t13")
    for percent in (True, False):
        style = dict(chartType="contingency_bar", stackedPercent=percent, stackedFrequency=not percent,
                     seriesOverrides={"group-0001":{"fillColor":"#148A56"}, "row:1":{"fillColor":"#A54499"}})
        chart = prism("graph.render", tableId=contingency, style=style)
        cg = chart["graph"]["graphId"]
        svg = ET.fromstring(prism("graph.export_svg", graphId=cg, writeToProject=False)["svg"])
        marks = svg.findall(".//*[@data-outcome-id]")
        check(len(marks)==4 and [x.get("data-group-id") for x in marks[:2]]==["row:1","row:2"], "02 row metadata")
        check([m.get("fill")=="#148A56" for m in marks]==[True,True,False,False], "02 isolated")
        check(marks[0].get("x")==marks[2].get("x"), "02 stacked")
        check(abs(float(marks[0].get("data-value"))-(1200/17 if percent else 12))<1e-8, "02 values")
        check(svg.find(".//*[@data-role='legend']//*[@fill='#148A56']") is not None, "02 legend")
    fid = prism("figure.create",preset="2x2",slots=[dict(row=1,col=1,graphId=gid),dict(row=1,col=2,graphId=cg)])["figure"]["figureId"]
    before = len(runtime.workbench.undo)
    fig = prism("figure.update",figureId=fid,op="swap_slots",payload=dict(slotA="A",slotB="D"))
    check(fig["figure"]["slots"][3]["graphId"]==gid and len(runtime.workbench.undo)==before+1,"03 single entry")
    rejected(lambda: prism("figure.update",figureId=fid,op="set_preset",payload=dict(preset="1x2")), "03 shrink protection")
    rejected(lambda: prism("graph.render",graphId=gid,action="delete"), "03 legacy delete guard")
    xy = table("xy", "0.1\t1\n1\t8\n10\t14")
    refs = [dict(axis="x",value=v) for v in (0,-1,1,1e9)]+[dict(axis="y",value=4)]
    style = dict(chartType="xy_line_fit",xAxis=dict(logScale=True),
                 yAxis=dict(breakEnabled=True,breakFrom=3,breakTo=6),referenceLines=refs)
    gxy = prism("graph.render",tableId=xy,style=style)["graph"]["graphId"]
    for method in ("graph.render","graph.export_svg"):
        svg = ET.fromstring(prism(method,graphId=gxy,writeToProject=False)["svg"])
        meta = svg.find(".//*[@data-role='reference-lines']")
        check([meta.get("data-filter-"+str(i)) for i in range(5)]==["log","log",None,"range","break"],"04 reasons "+method)
        check([x.get("data-ref-index") for x in meta if x.get("data-role")=="ref-line"]==["2"],"04 drawn "+method)
    for name in ("a","b"):
        (root/("images/"+name+".png")).write_bytes(encode_png(240,160,bytes([150])*38400))
    im = call("image.open",path="images/a.png")
    ticket = ready("image.open",path="images/b.png")
    rejected(lambda: call("image.open",path="images/b.png"), "07 duplicate blocked")
    cancel(ticket)
    check(runtime.image_version==im["imageVersion"] and runtime.image_rel=="images/a.png","07 decode not adopted")
    cancel(ready("wb_slot.open",slotId="provisional",path="images/a.png",initialEmpty=True))
    check("provisional" not in runtime.wb_slots, "07 WB decode discarded")
    point = call("measurement.point",action="add",x=100,y=80)["markers"][0]
    call("measurement.point",action="move",pointId=point["id"],x=110,y=81)
    for act,expected in (("undo",100),("redo",110),("undo",100)):
        check(call("measurement.point",action=act)["markers"][0]["x"]==expected,"05 "+act)
    call("measurement.point",action="delete",x=100,y=80)
    rejected(lambda: call("measurement.point",action="redo"),"05 new branch")
    rejected(lambda: call("measurement.point",action="add",x=-1,y=0),"05 bounds")
    call("image.open",path="images/b.png")
    rejected(lambda: call("measurement.point",action="undo"),"05 new image")
    size = len(runtime._measurement_rows())
    count = len(runtime.image.results)
    cancel(ready("image.measure",mode="if_ihc",x=10,y=10,width=70,height=60,thresholdLow=140,thresholdHigh=180))
    check(len(runtime._measurement_rows())==size and len(runtime.image.results)==count, "07 no measured row")
    path = runtime.workbench.path
    old = path.read_bytes()
    cancel(ready("prism.analysis.run",tableId=xy,test="linear_regression"))
    check(path.read_bytes()==old,"07 fit not applied")
    fit = prism("analysis.run",tableId=xy,test="linear_regression")["analysis"]
    check(fit["status"]=="ok","07 regression ready")
    old = path.read_bytes()
    cancel(ready("prism.table.edit",tableId=xy,edits=[dict(row=1,columnId="x-0001",value="0.3")]))
    check(path.read_bytes()==old,"07 linked refit cancelled with edit")
    book = tmp/"batch.xlsx"
    write_xlsx_sheets(book,{"data":[["A","B"]]+[[i,i+1] for i in range(650)]})
    cancel(ready("data.import_files", paths=[str(book)]))
    cancel(ready("table.import_spreadsheets",paths=[str(book)]))
    check(path.read_bytes()==old and not (root/"data/imports/batch.xlsx").exists(), "07 no imported files")
    ticket = ready("table.import_spreadsheets",paths=[str(book)],saveAsNew=True,autoAnalyze=False,autoGraph=False)
    snap = call("operation.finish",ticket=ticket,commit=True)["tables"][0]["tableId"]
    free = prism("table.create",kind="column")["table"]["tableId"]
    plan = prism("cleanup.preview")
    nodes = {o["id"]:o for o in plan["items"]}
    check(nodes[snap]["snapshot"] and nodes[free]["safe"], "06 independent and orphan")
    check(aid in nodes[tid]["refs"] and gid in nodes[aid]["refs"] and "论文绑定" in nodes[aid]["links"] and
          any("拼版" in label for label in nodes[gid]["links"]), "06 full tree")
    def apply(*ids, **p):
        return prism("cleanup.apply",ids=list(ids),version=plan["version"],fingerprint=plan["fingerprint"],**p)
    old = path.read_bytes()
    for linked in (tid,aid,gid,cg):
        rejected(lambda: apply(free,linked),"06 protected "+nodes[linked]["kind"])
    rejected(lambda: apply(free,projectId="other"),"06 wrong project")
    rejected(lambda: apply(free,projectSessionId="old"),"06 stale project")
    rejected(lambda: runtime.dispatch("prism.cleanup.apply",{}),"06 missing lease")
    check(old==path.read_bytes(),"06 mixed atomic")
    runtime.wb_notebook_state = {"sentState":{"tableIds":[free]}}
    rejected(lambda: apply(free), "06 new reference without workspace version change")
    runtime.wb_notebook_state = None
    after = prism("table.create",kind="column")["table"]["tableId"]
    rejected(lambda: apply(free),"06 version changed")
    plan = prism("cleanup.preview")
    old = path.read_bytes()
    undo = len(runtime.workbench.undo)
    with patch("runtime.prism_workspace.os.replace",side_effect=OSError("simulated")):
        rejected(lambda:apply(free,after),"06 atomic rename error")
    check(old==path.read_bytes() and len(runtime.workbench.undo)==undo and plan==prism("cleanup.preview"), "06 rollback")
    check(apply(free,after)["removed"]==2,"06 commit")
    runtime.project_flush()
    runtime.project_open(str(root))
    state = runtime.workbench.state
    check(state["figures"][0]["slots"][3]["graphId"]==gid,"03 reopen")
    check({t["tableId"] for t in state["tables"]}=={tid,contingency,xy,snap},"06 reopen")
    check(state["paperBinding"]["analysisId"]==aid,"06 binding preserved")
    lease["projectSessionId"]=runtime.project_session_id
    files = [dict(name=name,text="A,B\n1,2\n2,3\n3,4") for name in ("first.csv","second.csv")]
    ticket = ready("table.import_spreadsheets",files=files,autoAnalyze=False,autoGraph=False)
    imported = call("operation.finish",ticket=ticket,commit=True)
    check(len(imported["tables"])==1,"07 same batch deduplicated table")
    check(len(list((root/"data/imports").glob("*.csv")))==1,"07 same batch deduplicated file")
    long_id=table("column","\n".join(f"{i}\t{i+1}\t{i+2}\t{i+3}" for i in range(6001)))
    last=runtime.workbench.state["tables"][-1]
    check(last["tableId"]==long_id and last["validCount"]==24004,"07 all values")
    check(call("prism.selection_stats",values=list(range(6001)))["mean"]==3000,"07 NumPy")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        runtime=MacRuntime()
        try:
            verify(runtime,Path(tmp))
        finally:
            runtime.close()
    print(json.dumps(dict(passed=True,checks=checks)))
