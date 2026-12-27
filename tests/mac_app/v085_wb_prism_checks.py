"""Synthetic WB alignment, notebook binding and independent ImageJ box checks."""
import json
import math
from statistics import mean
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime.mac_bridge import MacRuntime
from runtime.image_channels import _png_gray_depth
from runtime.sample_images import wb_sample
from runtime.gel_profile import detect_wb_crop_roi
from runtime.wb_box_quant import detect_uniform_boxes

def benchmark():
    data=[]
    for kind in ("normal","weak","dark","marker"):
        for angle in (-15,-8,-3,-.5,0,.5,3,8,15):
            img,truth=wb_sample(angle,kind)
            h,w=480,840
            roi=detect_wb_crop_roi(w,h,img)["cropRoi"] if kind=="dark" else None
            r=detect_uniform_boxes(w,h,img,roi=roi,polarity="dark_bands")
            xy = [(b["cx"], b["cy"]) for b in r["bands"]]
            err = [min((math.dist(pt, t) for pt in xy), default=840.) for t in truth]
            data.append([kind, angle, r["estimatedTiltDeg"], r["suggestedRotationDeg"],
                         len(xy), sum(v<5 for v in err), round(mean(err),2), r["boxW"], r["boxH"]])
    return data


def suite():
    checks = []
    def check(ok, name):
        if not ok:
            raise AssertionError(name)
        checks.append(name)

    with tempfile.TemporaryDirectory() as d:
        rt = MacRuntime()
        rt.project_open(d)
        data = benchmark()
        residual = []
        for kind, angle, est, correction, count, hits, err, bw, bh in data:
            key = f"{kind} {angle}"
            check(abs(est-angle) <= .18 and abs(correction+angle) <= .18, key+" angle")
            check(count == hits == 6 and err < 1 and 55 <= bw <= 70 and 17 <= bh <= 27, key+" boxes")
            im, _ = wb_sample(angle, kind)
            path = Path(d)/"TargetA.png"
            path.write_bytes(_png_gray_depth(840,480,im,8))
            rt.wb_slot_open(dict(slotId="t",path=path.name,polarity="dark_bands",initialEmpty=True,autoCrop=kind=="dark"))
            out = rt.wb_slot_update(dict(slotId="t",autoDetectBoxes=True))
            p = out["profile"]
            check(abs(out["rotationDeg"] + angle) <= .18 and (angle or not out["rotationDeg"]), key+" rotation")
            check(p["peakCount"] == 6 and abs(p["estimatedTiltDeg"]) < .2, key+" realigned")
            check(p["alignment"]["parameters"]["imageJ"]=="1.54p" and
                  bool(p["alignment"]["parameters"]["rotation"])==bool(angle), key+" provenance")
            residual.append(abs(p["estimatedTiltDeg"]))
        for k in ("blank", "noise", "steep"):
            im = bytes([200])*(480*840)
            if k=="noise":
                im = wb_sample(0, "noise", 18)[0]
            if k=="steep":
                im,_ = wb_sample(20)
            path.write_bytes(_png_gray_depth(840,480,im,8))
            rt.wb_slot_open(dict(slotId="t",path=path.name,initialEmpty=True,autoCrop=False))
            check(rt.wb_slot_update(dict(slotId="t",autoStraighten=True))["rotationDeg"]==0,k+" guard")

        # Force disagreement between the six-band fit and a five-lane request.
        path.write_bytes(_png_gray_depth(840,480,wb_sample(8)[0],8))
        rt.wb_slot_open(dict(slotId="t",path=path.name,polarity="dark_bands",autoCrop=False))
        refused = rt.wb_slot_update(dict(slotId="t",autoDetectBoxes=True,targetCount=5))
        check(refused["rotationDeg"]==0 and
              refused["profile"]["alignment"]["parameters"].get("reason")=="inconsistent_redetection",
              "post-rotation verification vetoes lost lane")
        for blot in ("A","B"):
            rt._append_rows([dict(mode="wb",blotId=blot,laneIndex=i+1,group="Ctrl" if i<3 else "Drug",
                proteinName=name,proteinRole=role,peakAUC=val,primaryMetric="peakAUC",primaryValue=val,
                unit="intensity",included=True,channel="gray",roiType="wb-uniform-box",
                quantMethod="uniform_box",imageFile=name+".png",roiId=blot+name+str(i))
                for i in range(6) for name,role,val in (("TargetA","target",200+i*i),
                    ("TargetB","target",220+i),("Ref-1","internal",100+i))])
        rt._mark_grid_draft("wb")
        rt.save_draft()
        def send(mode="ratio", new=False, hint="", blot="A", target="TargetA"):
            return rt.wb_slot_send_to_prism(dict(normalizationMode=mode,controlGroup="Ctrl",saveAsNew=new,
                targets=[dict(targetProtein=target,internalProtein="Ref-1",blotIds=[blot],targetTableId=hint)]))
        first = send()
        tid, aid, gid = (first["first"+k+"Id"] for k in ("Table","Analysis","Graph"))
        rt.prism_call("prism.analysis.run",dict(analysisId=aid,tableId=tid,test="ttest_paired",params={"alpha":.01}))
        rt.prism_call("prism.graph.update_style",dict(graphId=gid,style=dict(chartType="box_whisker",palette="cell")))
        second = send("fold_change_per_blot",hint=tid)
        ws = rt.workbench.state
        check(second["firstTableId"]==tid and second["firstAnalysisId"]==aid and second["firstGraphId"]==gid,"reuse ids")
        a,g,t = (ws[k][0] for k in ("analyses","graphs","tables"))
        check(a["test"]=="ttest_paired" and a["params"]["alpha"]==.01 and a["status"]=="ok","custom statistics")
        check(g["style"]["chartType"]=="box_whisker" and g["style"]["palette"]=="cell" and
              g["style"]["yLabel"]=="Fold change" and "相对表达量" in g["style"]["title"],"graph semantics")
        check(g["inputDigest"]==a["inputDigest"]==t["inputDigest"] and t["source"]["metric"]=="foldChange","linked refresh")
        saved = send(new=True)["firstTableId"]
        check(send(hint=saved)["firstTableId"]==tid!=saved,"independent save as")
        duplicate = rt.prism_call("prism.table.structure",dict(op="duplicate_table",tableId=tid))["table"]["tableId"]
        check(send(hint=duplicate)["firstTableId"]==tid!=duplicate,"independent duplicate")
        check(send(hint=tid,blot="B")["firstTableId"]!=tid,"blot isolation")
        check(send(hint=tid,target="TargetB")["firstTableId"]!=tid,"target isolation")
        rt.close()
        rt = MacRuntime()
        rt.project_open(d)
        check(send("fold_change_per_blot")["firstTableId"]==tid,"reopen")
        tables=rt.workbench.state["tables"]
        for table in tables[:2]:
            for key in ("wbSnapshot","wbBound"):
                table["source"].pop(key,None)
        original = deepcopy(tables[1]["layout"])
        n=len(tables)
        check(send(hint=tid)["firstTableId"]==tid and len(rt.workbench.state["tables"])==n and
              rt.workbench.state["tables"][1]["layout"]==original,"legacy pair preserved")
        col=rt.workbench.state["tables"][0]["columns"][0][0]
        rt.prism_call("prism.table.edit",dict(tableId=tid,edits=[dict(columnId=col,row=1,value=707)]))
        check(send()["firstTableId"]==tid and any(t["source"].get("wbSnapshot") and
              t["layout"]["cells"].get(col,{}).get("1",{}).get("value")==707 for t in rt.workbench.state["tables"]),
              "detached value retained in snapshot")
        rt.close()

    # The notebook can positively identify both strips. A name-only import
    # without that evidence must still follow the existing G3 isolation rules.
    with tempfile.TemporaryDirectory() as d:
        rt = MacRuntime()
        rt.project_open(d)
        for name, seed in (("TargetA", 5), ("Ref-1", 7)):
            path = Path(d)/(name+".png")
            path.write_bytes(_png_gray_depth(840,480,wb_sample(0,seed=seed)[0],8))
            rt.wb_slot_open(dict(slotId=name,path=path.name,autoCrop=False,polarity="dark_bands"))

        def sync_slots(method):
            strips = []
            for name in ("TargetA", "Ref-1"):
                profile = rt.wb_slot_update(dict(slotId=name,quantMethod=method,targetCount=6))["profile"]
                bands = [dict(number=b["number"],group="Ctrl" if b["number"]<=3 else "Drug")
                         for b in profile["bands"]]
                strips.append(dict(slotId=name,proteinName=name,bands=bands,
                                   proteinRole="internal" if name=="Ref-1" else "target"))
            target = dict(targetProtein="TargetA",internalProtein="Ref-1",quantMethod=method)
            result = rt.wb_slot_send_to_prism(dict(syncBlots=[dict(blotId="A",strips=strips)],
                blotIds=["A"],controlGroup="Ctrl",normalizationMode="ratio",targets=[target]))
            return result["firstTableId"]

        check(sync_slots("uniform_box")==sync_slots("profile_peak")==sync_slots("uniform_box")
              and len(rt.workbench.state["tables"])==1, "same slots across quantification methods")
        rt.close()
    return dict(checkCount=len(checks),cases=len(data),hits=sum(r[5] for r in data),
                maxAngleError=max(abs(r[1]-r[2]) for r in data),
                meanCenterError=mean(r[6] for r in data),maxResidual=max(residual))

if __name__=="__main__":
    if "--fixture" in sys.argv:
        # Both files are independently measured by the packaged bridge.
        for name,angle in (("TargetA", 8),("Ref-1",0)):
            image,_=wb_sample(angle,"dark")
            if angle:
                image = bytes(0 if v<65 else v for v in image)
            (Path(sys.argv[-1])/(name+".png")).write_bytes(_png_gray_depth(840,480,image,8))
    elif "--measure" in sys.argv:
        from runtime.wb_box_quant import measure_box_with_ring, decode_gray_native
        results=[]
        for case in json.load(sys.stdin):
            src=decode_gray_native(Path(sys.argv[-1]),"gray",angle=case["angle"]%360,pad=0)
            results.append([measure_box_with_ring(src["width"],src["height"],src["pixelsNative"],box)["netIntDen"]
                            for box in case["boxes"]])
        print(json.dumps(results))
    else:
        print(json.dumps(suite()))
