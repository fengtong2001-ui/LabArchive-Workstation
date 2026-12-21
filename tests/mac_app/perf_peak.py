"""Warm RPC medians, isolated synthetic project."""
import statistics
import time
from pathlib import Path
import base64


def measure(client, root, gray_tiff, synthetic_png, synthetic_png16):
    results = {}
    def rpc(method, **params):
        reply = client.raw(method, params)
        if not reply["ok"]:
            raise AssertionError((method, reply["error"]))
        return reply["result"]

    def bench(name, limit, method, params, setup=None):
        samples = []
        for i in range(6):
            if setup:
                setup()
            args = params(i) if callable(params) else params
            start = time.perf_counter()
            out = rpc(method, **args)
            samples.append((time.perf_counter()-start)*1000)
        results[name] = [round(statistics.median(samples[1:]), 3), limit]
        print(name, results[name], flush=True)
        return out

    folder = Path(rpc("project.create_demo", parent=str(root))["projectPath"])
    w, h = 1344, 1096
    pixels = bytearray([235]) * (w*h)
    for i in range(6):
        for y in range(510,581):
            offset = y*w+135+i*200
            pixels[offset:offset+81] = bytes([40+i])*81
    tiff = gray_tiff(w,h,bytes(pixels))
    (folder/"images/perf.tif").write_bytes(tiff)
    (folder/"images/perf.png").write_bytes(synthetic_png(w,h,bytes(pixels)))
    (folder/"images/deep.png").write_bytes(synthetic_png16(w,h,[v*257 for v in pixels]))
    slot = dict(slotId="perf")
    update = "wb_slot.update"
    def edit(**kw):
        return rpc(update, **slot, **kw)
    for deep in (False,True):
        suffix = "16" if deep else "8"
        op = dict(slot,path="images/deep.png" if deep else "images/perf.png", polarity="dark_bands")
        bench("open"+suffix,150 if deep else 100,"wb_slot.open",dict(op,autoCrop=True,initialEmpty=True))
        if deep:
            bench("detect16",150,"wb_slot.open",dict(op,autoCrop=False,autoDetectBoxes=True))
        def fresh():
            rpc("wb_slot.open",**op,autoCrop=False,initialEmpty=True)
        bench("peak"+suffix,50,update,dict(slot,quantMethod="profile_peak"),fresh)
    edit(boundaries=[0,550,1343])
    for name,opts in [("add",dict(boundaries=[0,200,550,1343])),("move",dict(boundaries=[0,250,550,1343])),
                      ("delete",dict(boundaries=[0,550,1343])),("equal",dict(equalSplitCount=6)),
                      ("reset",dict(resetSplits=True)),("baseline",dict(baseline="none")),("sensitivity",dict(sensitivity=.52))]:
        prior = dict(boundaries=edit()["profile"]["boundaries"])
        if name == "baseline":
            prior["baseline"] = "local"
        if name == "sensitivity":
            prior["sensitivity"] = .65
        bench(name,25,update,dict(slot,**opts),lambda:edit(**prior))
    bench("peakRotate",150,update,lambda i:dict(slot,rotationDeg=i%2+1))
    fresh()
    edit(equalSplitCount=6)
    blot = dict(blotId="P",strips=[dict(slot,proteinName="P",bands=[dict(number=i+1,group="AB"[i//3]) for i in range(6)])])
    saved = bench("sync6",60,"wb_slot.sync_blot",blot)
    if saved["savedCount"] != 6:
        raise AssertionError("expected six lanes")
    sent = bench("send6",120,"wb_slot.send_to_prism",dict(syncBlots=[blot],blotIds=["P"],targets=[dict(targetProtein="P")]))["created"]
    if not sent:
        raise AssertionError("expected Prism import")
    bench("image.open",180,"image.open",dict(path="images/perf.tif"))
    bench("image.rotate",180,"image.set_display",lambda i:dict(rotationDeg=i%2+1))
    profile = bench("image.profile",150,"image.profile",{})
    bench("image.recompute",25,"image.profile_recompute",dict(profileId=profile["profileId"],baseline="none"))
    tid=rpc("prism.table.create",kind="column",name="Perf")["table"]["tableId"]
    bench("paste500",30,"prism.table.paste",lambda i:dict(tableId=tid,mode="replace",text="\n".join("\t".join(str(i+r+c) for c in range(10)) for r in range(50))))
    project = rpc("project.create_demo",parent=str(root))
    bench("project.open",100,"project.open",dict(path=project["projectPath"]))
    bench("document.open",50,"document.open",dict(path="report.docx"))
    bench("document.insert_text",50,"document.insert_text",dict(text="测试"))
    bench("history.undo",30,"history.undo",dict(role="paper"),lambda:rpc("document.insert_text",text="a"))
    bench("history.redo",30,"history.redo",dict(role="paper"),lambda:rpc("history.undo",role="paper"))
    bench("document.upgrade_frozen",50,"document.upgrade_frozen",{})
    refs=bench("references.open",50,"references.open",dict(path="references.ris"))
    def merge(i):
        ids=rpc("references.view")["duplicates"][0]["entryIds"]
        return dict(primaryId=ids[0],duplicateId=ids[1])
    bench("references.merge",50,"references.merge",merge,lambda:rpc("references.open",path="references.ris"))
    def prepare_commit():
        rpc("document.insert_text",text="b")
        rpc("files.save_draft")
        rpc("files.confirm")
    bench("files.commit",80,"files.commit",{},prepare_commit)
    tid=rpc("prism.table.create",kind="column",name="Test")["table"]["tableId"]
    table=rpc("prism.table.paste",tableId=tid,mode="replace",text="1\t3\n2\t4\n3\t5")["table"]
    cell=dict(row=1,columnId=table["columns"][0][0])
    bench("table.edit",30,"prism.table.edit",lambda i:dict(tableId=tid,edits=[dict(cell,value=i+1)]))
    bench("table.exclude",30,"prism.table.exclude",lambda i:dict(tableId=tid,action=["exclude","include"][i%2],cells=[cell]))
    bench("table.structure",30,"prism.table.structure",dict(tableId=tid,op="insert_row",payload={"row":4}))
    a=bench("analysis.run",80,"prism.analysis.run",dict(tableId=tid,test="ttest_welch"))["analysis"]
    g=bench("graph.render",60,"prism.graph.render",dict(tableId=tid,analysisId=a["analysisId"]))["graph"]["graphId"]
    bench("graph.update_style",60,"prism.graph.update_style",lambda i:dict(graphId=g,style=dict(titleFontSize=15+i)))
    bench("graph.export_svg",60,"prism.graph.export_svg",dict(graphId=g,widthMm=85,writeToProject=False))
    rgb = bytearray(len(pixels)*3)
    rgb[::3] = rgb[1::3] = rgb[2::3] = pixels
    png = synthetic_png(w,h,bytes(rgb),3)
    bench("export.save_asset",80,"export.save_asset",dict(projectId=project["projectId"],format="png",dpi=300,dataBase64=base64.b64encode(png).decode()))
    for mode in ("wb","wound","transwell","if_ihc","batch"):
        path=Path(rpc("project.create_demo",parent=str(root))["projectPath"])
        (path/"images/test.tif").write_bytes(tiff)
        rpc("image.open",path="images/test.tif")
        if mode=="batch":
            prof=rpc("image.profile")
            bench("image.measure_batch",80,"image.measure_batch",dict(profileId=prof["profileId"]))
        else:
            bench("measure."+mode,180,"image.measure",dict(mode=mode,x=0,y=0,width=1344,height=1096,thresholdLow=10,thresholdHigh=100))
    return results
