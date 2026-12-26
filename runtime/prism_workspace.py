"""Project-local Prism sessions. Mutations are staged before atomic replacement."""
import datetime
import csv
import hashlib
import io
import json
import os
import secrets
import math
import re
import zlib
from decimal import Decimal, InvalidOperation
from copy import deepcopy

from editors.prism import ColumnTable
from editors.prism.layouts import GroupedTable, XYTable

KINDS = dict(column=ColumnTable, contingency=ColumnTable, grouped=GroupedTable, xy=XYTable)
KEY = dict(table="tables", analysis="analyses", graph="graphs", figure="figures")
METRIC_PRIORITY = {
    "wb": ["peakAUC", "foldChange", "normRatio", "ratio", "netIntDen"],
    "wound": ["healingRatePct", "woundArea", "areaUm2", "areaPx"],
    "transwell": ["cellCount", "stain_area_pct", "netCount"],
    "if_ihc": ["positiveAreaPct", "positiveInsideMean", "aod", "meanIntensity", "mean"],
}
METRIC_LABELS = {
    "peakAUC": "WB 波峰定量",
    "netIntDen": "WB 灰度积分",
    "ratio": "WB 相对比值",
    "normRatio": "WB 内参比值（目的/内参）",
    "foldChange": "WB 相对表达量（对照组归 1）",
    "healingRatePct": "划痕愈合率",
    "woundArea": "划痕面积",
    "areaUm2": "区域面积",
    "areaPx": "区域面积",
    "cellCount": "Transwell 细胞计数",
    "stain_area_pct": "Transwell 结晶紫阳性面积占比",
    "netCount": "Transwell 细胞计数",
    "positiveAreaPct": "阳性面积占比",
    "positiveInsideMean": "阳性平均荧光强度 (MFI)",
    "aod": "平均光密度 (AOD)",
    "meanIntensity": "平均荧光强度",
    "mean": "灰度均值",
}


def _metric_sort_key(mode, metric):
    prio = METRIC_PRIORITY.get(mode, [])
    return (prio.index(metric) if metric in prio else len(prio), metric)


def _unique_name(items, base, field="name"):
    base = (base or "未命名").strip()[:72] or "未命名"
    existing = {str(x.get(field) or "") for x in items}
    if base not in existing:
        return base
    i = 2
    while f"{base} ({i})" in existing:
        i += 1
    return f"{base} ({i})"[:80]


def _human_sync_name(tables, mode, metric, timepoint=None):
    base = METRIC_LABELS.get(metric, f"{mode} · {metric}")
    if timepoint:
        base = f"{base} · {timepoint}"
    return _unique_name(tables, base, "name")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


TEST_LABELS = {
    "contingency_test": "列联表检验",
    "welch_anova": "Welch 单因素方差分析",
    "shapiro_wilk": "Shapiro–Wilk 正态性检验",
    "one_way_anova_fixed_samples": "单因素方差分析",
    "one_way_anova": "单因素方差分析",
    "two_way_anova_balanced": "双因素方差分析",
    "two_way_anova": "双因素方差分析",
    "ttest_independent_two_sample": "独立样本 t 检验",
    "ttest_independent": "独立样本 t 检验",
    "ttest_welch": "Welch t 检验",
    "ttest_paired": "配对 t 检验",
    "mann_whitney": "Mann–Whitney U 检验",
    "kruskal_wallis": "Kruskal–Wallis 检验",
    "linear_regression": "线性回归",
    "four_pl": "4PL 剂量曲线拟合",
    "multiple_comparisons_holm": "ANOVA + Holm 多重比较",
    "multiple_comparisons_bonferroni": "ANOVA + Bonferroni 多重比较",
    "multiple_comparisons_tukey": "ANOVA + Tukey 多重比较",
    "multiple_comparisons_dunnett": "ANOVA + Dunnett 多重比较",
    "shapiro": "Shapiro–Wilk 正态性检验",
    "levene": "Levene 方差齐性检验",
    "bartlett": "Bartlett 方差齐性检验",
    "pearson": "Pearson 相关分析",
    "spearman": "Spearman 相关分析",
    "wilcoxon": "Wilcoxon 符号秩检验",
}


def uid(k):
    return k+"-"+secrets.token_hex(8)


def find(items, key, value):
    for item in items:
        if item[key] == value:
            return item
    raise ValueError(key.removesuffix("Id")+"_not_found")


def columns(layout):
    if "groups" in layout:
        return [(s["subcolumnId"], s["name"], g["groupId"], g["name"])
                for g in layout["groups"] for s in g["subcolumns"]]
    if "ySeries" in layout:
        return [(c["columnId"], c["name"], c["columnId"], c["name"])
                for c in [layout["xColumn"]]+layout["ySeries"]]
    return [(c["id"], c["name"], c["id"], c["name"]) for c in layout["columns"]]


def create(p):
    k = p.get("kind")
    if k not in KINDS:
        raise ValueError("invalid_table_kind")
    name = p.get("name", k)
    if not isinstance(name,str) or not name.strip() or len(name)>80:
        raise ValueError("invalid_table_name")
    if type(p.get("initialRows",6)) is not int or not 1<=p.get("initialRows",6)<=500:
        raise ValueError("invalid_row")
    fmt = p.get("entryFormat","replicates")
    if fmt not in ("replicates","mean_sd_n") or (fmt=="mean_sd_n" and k!="column"):
        raise ValueError("汇总数据只支持列式表")
    groups = p.get("groups") or [dict(name="A"),dict(name="B")]
    args = uid("table"), name
    if k=="xy":
        table = XYTable(*args, x_column=p.get("xColumn") or dict(name="X"),
                        y_columns=p.get("yColumns") or [dict(name="Y")])
    elif k=="grouped":
        table = GroupedTable(*args, groups=[dict(g, subcolumns=g.get("subcolumns",["Rep 1","Rep 2"])) for g in groups])
    elif k in ("column","contingency"):
        table = ColumnTable(*args)
        for i,g in enumerate(groups,1):
            table.ensure_column("group-%04d"%i,g["name"])
    else:
        raise ValueError("invalid_kind")
    labels = {}
    count = p.get("initialRows",6)
    if fmt=="mean_sd_n":
        labels,count = {"1":"Mean","2":"SD","3":"N"},3
    elif k=="contingency":
        labels = p.get("rowLabels",{})
        if isinstance(labels,list):
            labels = {str(i):v for i,v in enumerate(labels,1)}
        count = p.get("initialRows",len(labels) or 2)
        if not isinstance(labels,dict) or not 1<=count<=500 or any(
                not str(i).isdigit() or not 1<=int(i)<=count or not isinstance(v,str)
                or not v.strip() or len(v)>80 for i,v in labels.items()):
            raise ValueError("无效的列联表行名")
        labels = {str(i):v.strip() for i,v in labels.items()}
    return dict(tableId=args[0], name=name, kind=k, layout=table.snapshot(), rowCount=count,
                entryFormat=fmt, **({"rowLabels":labels} if labels else {}),
                source=dict(kind="manual"), diagnostics=[], updatedAt=now_iso())


def finish(t):
    l=t["layout"]
    t.setdefault("entryFormat","replicates")
    if t["kind"]=="contingency":
        labels=t.setdefault("rowLabels",{})
        for i in range(1,t["rowCount"]+1):
            labels.setdefault(str(i),"行 "+str(i))
    if t["entryFormat"]=="mean_sd_n":
        if t["rowCount"]>3:
            raise ValueError("汇总表仅含 Mean、SD、N 三行")
        t.update(rowCount=3,rowLabels={"1":"Mean","2":"SD","3":"N"})
    t["columns"]=columns(l)
    t.setdefault("analysisIds",[])
    t.setdefault("graphIds",[])
    for items in [l.get("columns") or l.get("groups") or l.get("ySeries")]+[g["subcolumns"] for g in l.get("groups",[])]:
        names=[x["name"].strip().casefold() for x in items]
        if "" in names or len(set(names))!=len(names):
            raise ValueError("duplicate_group_name")
    for cid,col in l["cells"].items():
        for row,c in col.items():
            v=c["value"]
            if t["kind"]=="contingency" and (type(v) not in (int,float) or v<0 or not float(v).is_integer()):
                raise ValueError("列联表频数必须是非负整数")
            if t["entryFormat"]=="mean_sd_n" and (type(v) not in (int,float) or
                    (row=="2" and v<0) or (row=="3" and (v<2 or not float(v).is_integer()))):
                raise ValueError("均值必须为数字，SD 不得为负，N 必须是至少为 2 的整数")
            pos=cid+":"+row
            c.update(state="excluded" if c["excluded"] else "value",valueType="text" if isinstance(c["value"],str) else "number",
                     sourceRef=t.get("refs",{}).get(pos),excludedReason=t.get("reasons",{}).get(pos) if c["excluded"] else None)
    inputs=[l,t["rowCount"],t.get("rowLabels")]
    if t["kind"]=="contingency" or t["entryFormat"]!="replicates":
        inputs.extend([t["kind"],t["entryFormat"]])
    t["inputDigest"]=digest(inputs)
    t["documentVersion"]="v"+t["inputDigest"][:16]
    cells=[v for c in l["cells"].values() for v in c.values()]
    t["excludedCount"]=sum(c["excluded"] for c in cells)
    t["validCount"]=sum(not c["excluded"] and c["valueType"]=="number" for c in cells)
    t["textCount"]=sum(not c["excluded"] and c["valueType"]=="text" for c in cells)
    t["diagnostics"]=["文本不参与数值计算"] if t["textCount"] else []


def refresh_binding(state):
    """Only the selected, current result may supply a live value. Never trust cached P."""
    from runtime.prism_stats_ext import stars
    old = state.get("paperBinding") or {}
    aid = old.get("analysisId")
    if "analysisId" not in old:
        aid = next((a.get("analysisId") for a in state["analyses"] if a.get("isPaperSource")), None)
    b = dict(analysisId=aid, label=old.get("label") or "P", tableId=None, resultVersion=None,
             inputDigest=None, pValue=None, stars=None, stale=bool(aid))
    for a in state["analyses"]:
        a["isPaperSource"] = bool(aid) and a.get("analysisId") == aid
        if not a["isPaperSource"]:
            continue
        b.update(tableId=a.get("tableId"), inputDigest=a.get("inputDigest"))
        pv = (a.get("values") or {}).get("pValue")
        t = next((t for t in state["tables"] if t["tableId"] == b["tableId"]), None)
        if (t and a.get("status") == "ok" and a.get("resultVersion")
                and b["inputDigest"] == t["inputDigest"] and isinstance(pv, (int, float))
                and not isinstance(pv, bool) and 0 <= pv <= 1):
            b.update(pValue=pv, resultVersion=a["resultVersion"], stars=stars(pv, a["params"].get("alpha", .05)), stale=False)
    state["paperBinding"] = b


def invalidate(a, t, diagnostic, status="error"):
    a.update(status=status, inputDigest=t["inputDigest"], tableVersion=t["documentVersion"],
             resultVersion=None, groupSummaries=[], diagnostics=[diagnostic], values={},
             headline={}, assumptions=None, notices=[], comparisons=[], summaryTable=[], curveFit=None, resultDigest=None)


def restore(state):
    """Rebuild missing derived fields from source data, or explicitly invalidate."""
    from runtime.prism_stats_ext import compute
    for t in state["tables"]:
        finish(t)
    for a in state["analyses"]:
        t = find(state["tables"], "tableId", a["tableId"])
        if a.get("status") in ("error", "stale"):
            invalidate(a, t, (a.get("diagnostics") or ["需要重算"])[0], a["status"])
            continue
        try:
            compute(t, a)
        except (ArithmeticError, ValueError, TypeError, KeyError, IndexError) as exc:
            invalidate(a, t, "无法恢复分析，请重算 · "+str(exc))
    refresh_binding(state)


def _pack(obj):
    return zlib.compress(
        json.dumps(obj, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        level=1,
    )


def _unpack(blob):
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def _extract_table_delta(state, tid):
    table = next((x for x in state["tables"] if x["tableId"] == tid), None)
    analyses = [a for a in state["analyses"] if a["tableId"] == tid]
    graphs = [g for g in state["graphs"] if g["tableId"] == tid]
    gids = {g["graphId"] for g in graphs}
    fig_hashes = {
        f["figureId"]: f.get("svgSha256")
        for f in state["figures"]
        if any(z.get("graphId") in gids for z in f.get("slots", []))
    }
    return {
        "tableId": tid,
        "table": table,
        "analyses": analyses,
        "graphs": graphs,
        "figureHashes": fig_hashes,
        "activeSelection": state["activeSelection"],
        "paperBinding": state["paperBinding"],
    }


def _stage_table_state(state, tid):
    s = dict(state)
    s["activeSelection"] = dict(state["activeSelection"])
    s["paperBinding"] = dict(state["paperBinding"])
    s["tables"] = [deepcopy(x) if x["tableId"] == tid else x for x in state["tables"]]
    s["analyses"] = [deepcopy(a) if a["tableId"] == tid else a for a in state["analyses"]]
    gids = set()
    staged_graphs = []
    for g in state["graphs"]:
        if g["tableId"] == tid:
            gids.add(g["graphId"])
            staged_graphs.append(deepcopy(g))
        else:
            staged_graphs.append(g)
    s["graphs"] = staged_graphs
    if gids:
        s["figures"] = [
            deepcopy(f) if any(z.get("graphId") in gids for z in f.get("slots", [])) else f
            for f in state["figures"]
        ]
    else:
        s["figures"] = list(state["figures"])
    return s


def _apply_table_delta(state, delta):
    tid = delta["tableId"]
    s = dict(state)
    s["activeSelection"] = dict(delta["activeSelection"])
    s["paperBinding"] = dict(delta["paperBinding"])
    s["tables"] = [delta["table"] if x["tableId"] == tid else x for x in state["tables"]]
    a_iter = iter(delta["analyses"])
    s["analyses"] = [next(a_iter) if a["tableId"] == tid else a for a in state["analyses"]]
    g_iter = iter(delta["graphs"])
    s["graphs"] = [next(g_iter) if g["tableId"] == tid else g for g in state["graphs"]]
    fig_hashes = delta.get("figureHashes") or {}
    if fig_hashes:
        staged_figs = []
        for f in state["figures"]:
            if f["figureId"] in fig_hashes:
                f2 = dict(f)
                f2["svgSha256"] = fig_hashes[f["figureId"]]
                staged_figs.append(f2)
            else:
                staged_figs.append(f)
        s["figures"] = staged_figs
    else:
        s["figures"] = list(state["figures"])
    return s


class Workspace:
    def __init__(self,root):
        self.root=root
        self.path=root/".labarchive_workstation"/"prism_workspace.json"
        self.check()
        self.undo,self.redo=[],[]
        self._needs_fsync=False
        self.state=json.loads(self.path.read_text()) if self.path.exists() else dict(
            schema="prism-workspace.v2.8",workspaceVersion="w0",tables=[],analyses=[],graphs=[],figures=[],
            paperBinding=dict(analysisId=None),activeSelection=dict(group="table",id=None),saveStage="clean")
        if self.state["schema"]!="prism-workspace.v2.8":
            raise ValueError("unknown_workspace")
        restore(self.state)

    def check(self):
        if self.path.is_symlink() or self.path.parent.is_symlink() or self.root.resolve()!=self.root:
            raise ValueError("symlink_not_allowed")

    def save(self,s,sync_disk=True):
        self.check()
        self.path.parent.mkdir(exist_ok=True)
        # Pin the private directory for the complete create/rename sequence.
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        name = ".prism-" + secrets.token_hex(12)
        try:
            fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(s,f,allow_nan=False,ensure_ascii=False,separators=(",",":"))
                    f.flush()
                    if sync_disk:
                        os.fsync(f.fileno())
                os.replace(name, self.path.name, src_dir_fd=directory, dst_dir_fd=directory)
                self._needs_fsync = not sync_disk
            except BaseException:
                os.unlink(name, dir_fd=directory)
                raise
        finally:
            os.close(directory)

    def flush_disk(self):
        if not self._needs_fsync or not self.path.exists():
            return
        self.check()
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
            self._needs_fsync = False
        finally:
            os.close(fd)

    def paper(self):
        b=self.state["paperBinding"]
        if not b.get("analysisId") or b.get("stale", True):
            return None
        a=find(self.state["analyses"],"analysisId",b["analysisId"])
        return dict(b,ok=True,method=a["engineProvenance"]["method"],parameters=a["params"],values=a["values"],
                    groupSummaries=a["groupSummaries"], unverifiedExternal=a["unverifiedExternal"],
                    unverifiedNote=a["unverifiedNote"])

    def call(self,m,p,rows):
        out={}
        change=True
        delta_tid=None
        delta_before=None
        full_before=None
        if m in ("undo","redo"):
            src,dst=(self.undo,self.redo) if m=="undo" else (self.redo,self.undo)
            if not src:
                raise ValueError("no_history")
            kind, tid, blob, action = src[-1]
            if kind == "table_delta":
                reverse_entry = ("table_delta", tid, _pack(_extract_table_delta(self.state, tid)), action)
                s = _apply_table_delta(self.state, _unpack(blob))
            else:
                reverse_entry = ("full", None, _pack(self.state), action)
                s = _unpack(blob)
            out["undoneAction" if m=="undo" else "redoneAction"] = action
            out["focus"] = dict(s["activeSelection"])
        elif m=="legacy":
            s=deepcopy(self.state)
            s["paperBinding"]=dict(analysisId=None)
        elif m=="prism.workspace":
            change=False
            s=dict(self.state)
            if p.get("activeId"):
                k=p["activeGroup"]
                find(s[KEY[k]],k+"Id",p["activeId"])
                s["activeSelection"]=dict(group=k,id=p["activeId"])
        else:
            _,k,op=m.split(".")
            is_table_delta = (
                k == "table"
                and (op in ("edit", "exclude", "paste") or (op == "structure" and p.get("op") not in ("delete_table", "duplicate_table")))
                and bool(p.get("tableId"))
                and any(x["tableId"] == p.get("tableId") for x in self.state["tables"])
            )
            is_readonly_chart = (
                (k == "graph" and ((op == "render" and bool(p.get("graphId")) and not p.get("action")) or op == "export_svg"))
                or (k == "figure" and op == "export_svg")
            )
            if is_table_delta:
                delta_tid = p["tableId"]
                delta_before = _pack(_extract_table_delta(self.state, delta_tid))
                s = _stage_table_state(self.state, delta_tid)
            elif is_readonly_chart:
                s = dict(self.state)
                s["activeSelection"] = dict(self.state["activeSelection"])
                if k == "graph":
                    gid = p.get("graphId")
                    s["graphs"] = [deepcopy(g) if g["graphId"] == gid else g for g in self.state["graphs"]]
                else:
                    fid = p.get("figureId")
                    fig_ref = next((f for f in self.state["figures"] if f["figureId"] == fid), None)
                    slot_gids = {z["graphId"] for z in (fig_ref or {}).get("slots", []) if z.get("graphId")}
                    s["figures"] = [deepcopy(f) if f["figureId"] == fid else f for f in self.state["figures"]]
                    if slot_gids:
                        s["graphs"] = [deepcopy(g) if g["graphId"] in slot_gids else g for g in self.state["graphs"]]
            else:
                s = deepcopy(self.state)
            obj,change=mutate(s,k,op,p,rows,out,self.root)
            out[k]=obj
            s["activeSelection"]=dict(group=k,id=obj[k+"Id"] if obj else None)
        if change:
            refresh_binding(s)
            s["workspaceVersion"]="w"+str(int(self.state["workspaceVersion"][1:])+1)
            s["saveStage"]="draft"
            out["publish"]=s["paperBinding"]!=self.state["paperBinding"]
            hot_edit = m in ("prism.table.edit", "prism.table.exclude")
            self.save(s, sync_disk=not hot_edit)
            if m in ("undo","redo"):
                src.pop()
                dst.append(reverse_entry)
            else:
                action = p.get("op") or p.get("action") or m
                if delta_tid is not None and delta_before is not None:
                    entry = ("table_delta", delta_tid, delta_before, action)
                else:
                    full_before = _pack(self.state)
                    entry = ("full", None, full_before, action)
                self.undo=(self.undo+[entry])[-30:]
                self.redo=[]
            self.state=s
        from runtime.prism_svg import all_palettes
        view=dict(s,capabilities=dict(palettes=all_palettes(),kinds=list(KINDS)),undo=len(self.undo),redo=len(self.redo),imageSourceMeta=image_meta(rows))
        for k,key in KEY.items():
            view["active"+k.title()]=next((x for x in s[key] if x[k+"Id"]==s["activeSelection"]["id"]),None)
        if p.get("includeActiveDetail") is False:
            for name in KEY:
                view.pop("active"+name.title())
        return view if m=="prism.workspace" else dict(out,workspace=view,paperBinding=s["paperBinding"])


def image_meta(rows):
    modes=sorted({r["mode"] for r in rows if r.get("mode")})
    def usable(m):
        return [r for r in rows if r.get("mode")==m and r.get("primaryMetric")
                and str(r.get("included")).lower() not in ("false","0","no","否","excluded")
                and r.get("group") and isinstance(r.get("primaryValue"),(float,int)) and not isinstance(r.get("primaryValue"),bool)]
    def options(key):
        return {m:sorted({str(r[key]) for r in rows if r.get(key) and r["mode"]==m}) for m in modes}
    metrics_by_mode={}
    recommended={}
    counts_by_mode={}
    latest_by_mode={}
    for m in modes:
        raw_metrics=sorted({str(r["primaryMetric"]) for r in rows if r.get("primaryMetric") and r["mode"]==m},
                           key=lambda x:_metric_sort_key(m,x))
        metrics_by_mode[m]=raw_metrics
        u_rows=usable(m)
        cnt={}
        for r in u_rows:
            k=str(r["primaryMetric"])
            cnt[k]=cnt.get(k,0)+1
        counts_by_mode[m]=cnt
        avail_u=sorted(cnt.keys(),key=lambda x:_metric_sort_key(m,x))
        recommended[m]=avail_u[0] if avail_u else (raw_metrics[0] if raw_metrics else None)
        latest_by_mode[m]=str(u_rows[-1]["primaryMetric"]) if u_rows else None
    from runtime.wb_pairing import summarize_wb_blots
    wb_summary=summarize_wb_blots(rows)
    return dict(rowCount=len(rows),modes=modes,metricsByMode=metrics_by_mode,
                channelsByMode=options("channel"),timepointsByMode=options("timepoint"),
                recommendedMetricByMode=recommended,metricCountsByMode=counts_by_mode,
                latestMetricByMode=latest_by_mode,metricLabels=METRIC_LABELS,
                wbBlots=wb_summary["wbBlots"],wbSuggestedPairs=wb_summary["wbSuggestedPairs"],
                blotLaneTemplates=wb_summary["blotLaneTemplates"])


def mutate(s,k,op,p,rows,out,root):
    if k=="table" and op=="create":
        t=create(p)
        finish(t)
        s["tables"].append(t)
        return t,True
    return update(s,k,op,p,rows,out,root)

def structure(t,op,q):
    l=t["layout"]
    name=q.get("name","新增")
    if not isinstance(name,str) or not name.strip() or len(name)>80:
        raise ValueError("invalid_table_name")
    cells=l["cells"]
    if t.get("entryFormat")=="mean_sd_n" and op in ("insert_row","add_rows","remove_row","rename_row"):
        raise ValueError("汇总表的 Mean、SD、N 行固定，请调整数据列")
    if op=="rename_table":
        t["name"]=l["name"]=name
    elif op=="rename_row":
        row, label = q.get("rowIndex"), q.get("label")
        if type(row) is not int or not 1 <= row <= t["rowCount"]:
            raise ValueError("invalid_row")
        if not isinstance(label,str) or not label.strip() or len(label)>80:
            raise ValueError("invalid_row_label · 行名须为 1 至 80 个字符")
        t.setdefault("rowLabels", {})[str(row)] = label.strip()
    elif op=="add_rows":
        n=q.get("count",1)
        if not 1<=n<=500:
            raise ValueError("invalid_count")
        t["rowCount"]+=n
    elif op=="insert_row":
        r=q["row"]
        if type(r) is not int or not 1<=r<=t["rowCount"]+1:
            raise ValueError("invalid_row")
        for cid,col in cells.items():
            cells[cid]={str(i+(i>=r)):v for i,v in ((int(j),v) for j,v in col.items())}
        for field in ("refs","reasons"):
            t[field]={cid+":"+str(i+(i>=r)):v for key,v in t.get(field,{}).items()
                      for cid,row in [key.rsplit(":",1)] for i in [int(row)]}
        t["rowLabels"]={str(int(i)+(int(i)>=r)):v for i,v in t.get("rowLabels",{}).items()}
        t["rowCount"]+=1
        l["rows"]=sorted({int(i) for col in cells.values() for i in col})
    elif op=="remove_row":
        r=q["row"]
        if not 1<=r<=t["rowCount"] or t["rowCount"]==1:
            raise ValueError("invalid_row")
        for cid,col in cells.items():
            cells[cid]={str(i-(i>r)):v for i,v in ((int(j),v) for j,v in col.items()) if i!=r}
        for field in ("refs","reasons"):
            t[field]={cid+":"+str(i-(i>r)):v for key,v in t.get(field,{}).items()
                      for cid,row in [key.rsplit(":",1)] for i in [int(row)] if i!=r}
        t["rowLabels"]={str(int(i)-(int(i)>r)):v for i,v in t.get("rowLabels",{}).items() if int(i)!=r}
        t["rowCount"]-=1
        l["rows"]=sorted({int(i) for col in cells.values() for i in col})
    else:
        if "subcolumn" in op:
            items=find(l["groups"],"groupId",q["groupId"])["subcolumns"]
            key="subcolumnId"
        elif t["kind"] in ("column","contingency"):
            items,key=l["columns"],"id"
        elif t["kind"]=="xy":
            items,key=l["ySeries"],"seriesId"
        else:
            items,key=l["groups"],"groupId"
        if op in ("reorder_groups","reorder_subcolumns"):
            ids=q.get("groupIds",q.get("subcolumnIds"))
            if ids is None:
                src,dst=q.get("fromIndex"),q.get("toIndex")
                if any(type(i) is not int or not 0<=i<len(items) for i in (src,dst)):
                    raise ValueError("invalid_order")
                ids=[g[key] for g in items]
                ids.insert(dst,ids.pop(src))
            if sorted(ids)!=sorted(g[key] for g in items):
                raise ValueError("invalid_order")
            items[:]=[find(items,key,i) for i in ids]
        elif op.startswith("add_"):
            i=uid(key)
            item={key:i,"name":name}
            items.append(item)
            if key=="groupId":
                item["subcolumns"]=[]
                for j in range(2):
                    structure(t,"add_subcolumn",dict(groupId=i,name="Rep "+str(j+1)))
            else:
                cells[i]={}
                item["valueType"]="number"
                if key=="seriesId":
                    item["columnId"]=i
        else:
            item=find(items,key,q.get(key) or q.get("groupId"))
            if op.startswith("rename_"):
                item["name"]=name
            elif op.startswith("remove_") and len(items)>1:
                items.remove(item)
                for cid in list(cells):
                    if cid not in [c[0] for c in columns(l)]:
                        del cells[cid]
            else:
                raise ValueError("invalid_structure")
        for i,g in enumerate(items,1):
            g["order"]=i


_SCI = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)[eE][+-]?[0-9]+")


def _normalize_scalar(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("invalid_number · 数值必须有限")
    if not isinstance(value, str):
        return value
    token = value.strip()
    if re.fullmatch(r"[+-]?(?:nan|inf(?:inity)?)", token, re.I):
        raise ValueError("invalid_number · 数值必须有限")
    if _SCI.fullmatch(token):
        try:
            number = Decimal(token)
        except InvalidOperation:
            raise ValueError("invalid_number · 科学计数法超出范围") from None
        if not number:
            return "0"
        if not math.isfinite(float(number)) or not float(number):
            raise ValueError("invalid_number · 科学计数法超出范围")
        return format(number, "f")
    if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",token) and not math.isfinite(float(token)):
        raise ValueError("invalid_number · 数值超出范围")
    return value


def edit(t,op,p,out):
    l=t["layout"]
    if op=="structure":
        structure(t,p["op"],p.get("payload",p))
        KINDS[t["kind"]].from_snapshot(l)
        return
    def key(c):
        return c.get("columnKey") or c.get("columnId") or c.get("seriesId") or c.get("subcolumnId") or c.get("groupId")
    ids=[c[0] for c in columns(l)]
    if op=="paste":
        a=p.get("anchor") or {}
        r=t["rowCount"]+1 if p.get("mode")=="append" else a.get("row",1)
        start=ids.index(key(a) or ids[0])
        text=p["text"]
        if not isinstance(text,str) or not text.strip():
            raise ValueError("empty_paste_payload")
        if p.get("mode")=="replace":
            start,r=0,1
            l.update(rows=[],cells={cid:{} for cid in ids})
            t.update(rowCount=1,refs={},reasons={},rowLabels=t.get("rowLabels",{}) if t["kind"]=="contingency" else {})
        lines=list(csv.reader(io.StringIO(text),delimiter="\t" if "\t" in text or "," not in text else ","))
        width=max(map(len,lines))
        if p.get("mode")=="replace":
            if t["kind"] in ("column","contingency"):
                l["columns"]=l["columns"][:width]
            elif t["kind"]=="xy" and width>1:
                l["ySeries"]=l["ySeries"][:width-1]
            ids=[c[0] for c in columns(l)]
            l["cells"]={cid:{} for cid in ids}
        out["autoExpandedGroups"]=[]
        while start+width>len(ids):
            structure(t,"add_y_series" if t["kind"]=="xy" else "add_group",dict(name="G"+str(len(ids)+1)))
            ids=[c[0] for c in columns(l)]
            out["autoExpandedGroups"].append(ids[-1])
        if p.get("hasHeaderRow"):
            for i,name in enumerate(lines.pop(0),start):
                for c in l.get("columns",[])+l.get("ySeries",[])+[l.get("xColumn",{})]+[s for g in l.get("groups",[]) for s in g["subcolumns"]]:
                    if key(c)==ids[i] or c.get("id")==ids[i]:
                        c["name"]=name
        if not lines:
            raise ValueError("empty_paste_payload")
        lines=[[_normalize_scalar(v) for v in row] for row in lines]
        edits=[dict(row=j,columnId=ids[i],value=v.strip() or None) for j,row in enumerate(lines,r) for i,v in enumerate(row,start)]
    else:
        edits=p["cells" if op=="exclude" else "edits"]
    table=KINDS[t["kind"]].from_snapshot(l)
    bulk=op=="paste" and t["kind"]=="column" and all(len(row)==width and all(not any(x in v for x in "\t\r\n") for v in row) for row in lines)
    if bulk:
        selected=ids[start:start+width]
        table.paste_columns("".join("\t".join(row)+"\n" for row in lines),selected,[table.column(i)["name"] for i in selected],r)
    for e in edits:
        cid,r=key(e),e["row"]
        if type(r) is not int or not 1<=r<=100000:
            raise ValueError("invalid_row")
        if cid not in ids:
            raise ValueError(dict(xy="unknown_xy_column",grouped="unknown_subcolumn",column="unknown_group",contingency="unknown_group")[t["kind"]])
        t["rowCount"]=max(t["rowCount"],r)
        pos=cid+":"+str(r)
        if e.get("groupId") and e.get("subcolumnId") and not any(c[0]==cid and c[2]==e["groupId"] for c in columns(l)):
            raise ValueError("unknown_subcolumn")
        if op=="exclude":
            if p["action"]!="clear" and table.cell_state(cid,r)=="empty":
                raise ValueError("cell_empty")
            t.setdefault("reasons",{})[pos]=p.get("reason") if p["action"]=="exclude" else None
            {"exclude":table.exclude_cell,"include":table.include_cell,"clear":table.clear_cell}[p["action"]](cid,r)
        elif not bulk:
            value = _normalize_scalar(e["value"])
            if e.get("valueType")=="number" and isinstance(value,str) and value:
                from editors.prism.table import parse_input_scalar
                value = parse_input_scalar(value)
            if t["kind"]=="contingency" and (isinstance(value,bool) or
                    (e.get("valueType")=="number" and isinstance(value,str) and value)):
                raise ValueError("列联表频数必须是非负整数")
            table.set_cell_value(cid,r,value if value!="" else None,e.get("valueType"))
        if op!="exclude" or p["action"]=="clear":
            t.get("refs",{}).pop(pos,None)
            t.get("reasons",{}).pop(pos,None)
    if t["kind"]=="contingency":
        t["rowLabels"]={i:v for i,v in t.get("rowLabels",{}).items() if int(i)<=t["rowCount"]}
    t["layout"]=table.snapshot()
    out.update(changedCount=len(edits),cellsWritten=len(edits),textCellsKept=sum(
        isinstance(table.cell_value(key(e),e["row"]),str) for e in edits))


def _infer_wb_quant_method(row):
    qm = str(row.get("quantMethod") or "").strip()
    if qm:
        return qm
    rt = str(row.get("roiType") or "").strip().lower()
    if rt == "wb-uniform-box":
        return "uniform_box"
    if rt == "gel-profile-peak":
        return "profile_peak"
    return str(row.get("method") or "").strip()


def _sync_wb_pair(s,p,rows,out):
    from runtime.wb_pairing import pair_normalize_wb
    wp=dict(p.get("wbPair") or {})
    paired=pair_normalize_wb(rows,wp)
    if not paired.get("ok"):
        raise ValueError(paired.get("error") or "wb_pair_failed")
    metric=paired["metric"]
    target_name=paired["targetProtein"]
    internal_name=paired["internalProtein"]
    blot_ids=sorted({str(b).strip() for b in (paired.get("blotIds") or []) if str(b).strip()})
    norm_mode=paired["normalizationMode"]
    control_group=paired["controlGroup"]
    eff_channel=str(paired.get("channel") or wp.get("channel") or p.get("channel") or "").strip() or None
    eff_method=str(paired.get("quantMethod") or wp.get("quantMethod") or p.get("quantMethod") or "").strip() or None
    source_pair_key=dict(targetProtein=target_name,internalProtein=internal_name,
                         blotIds=blot_ids,normalizationMode=norm_mode,
                         channel=eff_channel,quantMethod=eff_method)
    source=dict(kind="image",mode="wb",metric=metric,wbPair=dict(source_pair_key,
                controlGroup=control_group,valueMetric=paired["valueMetric"],
                excludedPairKeys=sorted(str(k) for k in (wp.get("excludedPairKeys") or []))))
    if eff_channel is not None:
        source["channel"]=eff_channel
    if eff_method is not None:
        source["quantMethod"]=eff_method
    suffix="相对表达量" if metric=="foldChange" else "内参比值"
    default_name=f"{target_name} / {internal_name}（{suffix}）"
    target_id=p.get("targetTableId")
    def _norm_blots(raw):
        return sorted({str(b).strip() for b in (raw or []) if str(b).strip()})
    def _norm_opt(val):
        s_val=str(val or "").strip()
        return s_val or None
    def _matches(v):
        vs=v.get("source") or {}
        vp=vs.get("wbPair") or {}
        if not vp:
            return False
        return (v.get("kind")=="column" and vs.get("kind")=="image" and
                vp.get("targetProtein")==target_name and vp.get("internalProtein")==internal_name and
                _norm_blots(vp.get("blotIds"))==blot_ids and vp.get("normalizationMode")==norm_mode and
                _norm_opt(vp.get("channel") or vs.get("channel"))==eff_channel and
                _norm_opt(vp.get("quantMethod") or vs.get("quantMethod"))==eff_method)
    t=find(s["tables"],"tableId",target_id) if target_id else next(
        (v for v in s["tables"] if _matches(v) and p.get("replaceExisting",True)),None)
    if t and (t["kind"]!="column" or t["source"]["kind"]!="image"):
        raise ValueError("invalid_sync_target")
    if t and not _matches(t):
        # Explicit targetTableId points to a different blot/channel/method/protein/normMode
        # or mismatched metadata presence: isolate into matching or new table instead of overwriting!
        t=next((v for v in s["tables"] if _matches(v) and p.get("replaceExisting",True)),None)
    data={}
    for item in paired["pairs"]:
        if item.get("excluded"):
            continue
        data.setdefault(item["group"],[]).append(item)
    if not data:
        raise ValueError("no_active_wb_pairs")
    table_name=t["name"] if t else _unique_name(s["tables"],default_name,"name")
    new=create(dict(kind="column",name=table_name,groups=[dict(name=n) for n in data]))
    if not t:
        t=new
        s["tables"].append(t)
    old=t["layout"]
    excluded_map={v["sourceRef"]["rowId"]:v.get("excludedReason") for col in old["cells"].values() for v in col.values()
                  if v.get("sourceRef") and v["excluded"]}
    l=new["layout"]
    l.update(name=t["name"],tableId=t["tableId"],cells={})
    prior={g["name"]:g for g in old["columns"]}
    for orig,sid in t.get("sourceGroupIds",{}).items():
        prior[orig]=next((g for g in old["columns"] if g["id"]==sid),{})
    for g in l["columns"]:
        prev=prior.get(g["name"],{})
        g["id"]=prev.get("id") or t.get("sourceGroupIds",{}).get(g["name"]) or uid("group")
    t["sourceGroupIds"]={g["name"]:g["id"] for g in l["columns"]}
    l["cells"]={c[0]:{} for c in columns(l)}
    t.update(layout=l,source=dict(source,syncedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),unit=paired["unit"]),
             refs={},reasons={},rowLabels={},rowCount=0,updatedAt=now_iso())
    for g in l["columns"]:
        items=data[g["name"]]
        for i,item in enumerate(items,1):
            pos=g["id"]+":"+str(i)
            sref=dict(item["sourceRef"])
            t["refs"][pos]=sref
            t["reasons"][pos]=excluded_map.get(sref["rowId"])
            l["cells"][g["id"]][str(i)]=dict(value=float(item["normalizedValue"]),excluded=sref["rowId"] in excluded_map)
        t["rowCount"]=max(t["rowCount"],len(items))
    l["rows"]=list(range(1,t["rowCount"]+1))
    out.update(syncedRowCount=paired["activeCount"],skippedExcludedCount=paired["excludedCount"],
               wbPairDiagnostics=paired["diagnostics"],mappingNote="按膜组与泳道号配对同步")
    return t


def sync(s,p,rows,out):
    if p.get("wbPair"):
        return _sync_wb_pair(s,p,rows,out)
    mode=p.get("mode","wb")
    meta=image_meta(rows)
    fallback=dict(wb="peakAUC",wound="healingRatePct",transwell="cellCount",if_ihc="positiveAreaPct").get(mode,"netIntDen")
    metric=p.get("metric") or meta["recommendedMetricByMode"].get(mode) or fallback
    source=dict(kind="image",mode=mode,metric=metric,timepoint=p.get("timepoint") or None,channel=p.get("channel") or None)
    data={}
    skipped=0
    selected=[]
    if_metric_units={"positiveAreaPct":"%","positiveInsideMean":"MFI","aod":"AOD"}
    for r in rows:
        if (r.get("mode")!=mode or not r.get("group")
            or any(source[k] and str(source[k])!=str(r.get(k)) for k in ("timepoint","channel"))
            or (p.get("rowIds") and r.get("rowId") not in p["rowIds"])):
            continue
        if r.get("primaryMetric")==metric:
            val=r.get("primaryValue")
            row_use=r
        elif mode=="if_ihc" and metric in if_metric_units and isinstance(r.get(metric),(float,int)) and not isinstance(r.get(metric),bool):
            val=float(r[metric])
            row_use=dict(r,primaryMetric=metric,primaryValue=val,unit=if_metric_units[metric])
        else:
            continue
        if not isinstance(val,(float,int)) or isinstance(val,bool):
            continue
        if str(row_use.get("included")).lower() in ("false","0","no","否","excluded"):
            skipped+=1
            continue
        selected.append(row_use)
        data.setdefault(str(row_use["group"]),{}).setdefault(str(row_use.get("timepoint") or ""),[]).append(row_use)
    if not selected:
        raise ValueError("no_image_measurements")
    for key in ("channel","unit"):
        opts={str(r.get(key) or "未标注") for r in selected}
        if len(opts)>1:
            raise ValueError("mixed_"+key+"s · "+", ".join(sorted(opts)))
    if any(not r.get("rowId") for r in selected) or len({r["rowId"] for r in selected})!=len(selected):
        raise ValueError("ambiguous_source_row · 定量记录编号缺失或重复")
    if mode=="wb":
        inferred_proteins=sorted({str(r.get("proteinName") or r.get("targetProtein") or "").strip()
                                  for r in selected if str(r.get("proteinName") or r.get("targetProtein") or "").strip()})
        eff_target=str(p.get("targetProtein") or p.get("proteinName") or "").strip() or (
            inferred_proteins[0] if len(inferred_proteins)==1 else (",".join(inferred_proteins) if inferred_proteins else None)
        )
        inferred_blots=sorted({str(r.get("blotId") or "").strip() for r in selected if str(r.get("blotId") or "").strip()})
        eff_blots=sorted({str(b).strip() for b in (p.get("blotIds") or []) if str(b).strip()}) or inferred_blots
        inferred_methods=sorted({_infer_wb_quant_method(r)
                                 for r in selected if _infer_wb_quant_method(r)})
        eff_method=str(p.get("quantMethod") or "").strip() or (
            inferred_methods[0] if len(inferred_methods)==1 else (",".join(inferred_methods) if inferred_methods else None)
        )
        eff_channel=str(p.get("channel") or "").strip() or (str(selected[0].get("channel") or "").strip() or None)
        if eff_target:
            source["targetProtein"]=eff_target
        if eff_blots:
            source["blotIds"]=eff_blots
        if eff_method:
            source["quantMethod"]=eff_method
        if eff_channel:
            source["channel"]=eff_channel
    times=sorted({v for d in data.values() for v in d})
    def time_number(z):
        return float(z.lower().removesuffix("h"))
    try:
        times.sort(key=time_number)
    except ValueError:
        pass
    kind=p.get("tableKind") or "auto"
    if kind=="auto":
        kind="grouped" if mode=="wound" and len(times)>1 else "column"
    target=p.get("targetTableId")
    def _matches_sync(v):
        vs=v.get("source") or {}
        if v.get("kind")!=kind or vs.get("wbPair"):
            return False
        if not all(vs.get(k)==val for k,val in source.items()):
            return False
        if mode=="wb":
            if (str(vs.get("targetProtein") or "").strip() or None)!=(str(source.get("targetProtein") or "").strip() or None):
                return False
            if sorted({str(b).strip() for b in (vs.get("blotIds") or []) if str(b).strip()})!=sorted({str(b).strip() for b in (source.get("blotIds") or []) if str(b).strip()}):
                return False
            if (str(vs.get("channel") or "").strip() or None)!=(str(source.get("channel") or "").strip() or None):
                return False
            if (str(vs.get("quantMethod") or "").strip() or None)!=(str(source.get("quantMethod") or "").strip() or None):
                return False
        return True
    t=find(s["tables"],"tableId",target) if target else next((v for v in s["tables"] if
        _matches_sync(v) and p.get("replaceExisting",True)),None)
    if t and (t["kind"]!=kind or t["source"]["kind"]!="image"):
        raise ValueError("invalid_sync_target")
    if t and mode=="wb":
        prev_src=t.get("source") or {}
        prev_tp=str(prev_src.get("targetProtein") or "").strip() or None
        curr_tp=str(source.get("targetProtein") or "").strip() or None
        if curr_tp and prev_tp and prev_tp!=curr_tp:
            raise ValueError("invalid_sync_target · 目标表属于另一蛋白，已拒绝覆盖")
        prev_blots=sorted({str(b).strip() for b in (prev_src.get("blotIds") or []) if str(b).strip()})
        curr_blots=sorted({str(b).strip() for b in (source.get("blotIds") or []) if str(b).strip()})
        prev_ch=str(prev_src.get("channel") or "").strip() or None
        curr_ch=str(source.get("channel") or "").strip() or None
        prev_qm=str(prev_src.get("quantMethod") or "").strip() or None
        curr_qm=str(source.get("quantMethod") or "").strip() or None
        if (
            bool(prev_src.get("wbPair"))
            or prev_tp!=curr_tp
            or prev_blots!=curr_blots
            or prev_ch!=curr_ch
            or prev_qm!=curr_qm
        ):
            # Membrane / channel / quantMethod / pairing / metadata presence changed:
            # isolate into a matching or brand-new table instead of overwriting!
            t=next((v for v in s["tables"] if _matches_sync(v) and p.get("replaceExisting",True)),None)
    sizes={name:max(map(len,d.values())) for name,d in data.items()}
    if t:
        table_name=t["name"]
    elif mode=="wb" and source.get("targetProtein"):
        table_name=_unique_name(s["tables"],f"{source['targetProtein']}（WB 定量）","name")
    else:
        table_name=_human_sync_name(s["tables"],mode,metric,source.get("timepoint"))
    new=create(dict(kind=kind,name=table_name,groups=[dict(name=n,subcolumns=["Rep "+str(i+1) for i in range(sizes[n])]) for n in data],
                    yColumns=[dict(name=n) for n in data]))
    if not t:
        t=new
        s["tables"].append(t)
    old=t["layout"]
    excluded={v["sourceRef"]["rowId"]:v.get("excludedReason") for col in old["cells"].values() for v in col.values()
              if v.get("sourceRef") and v["excluded"]}
    l=new["layout"]
    l.update(name=t["name"],tableId=t["tableId"],cells={})
    attr,key={"column":("columns","id"),"grouped":("groups","groupId"),"xy":("ySeries","seriesId")}[kind]
    prior={g["name"]:g for g in old[attr]}
    for original,stable_id in t.get("sourceGroupIds",{}).items():
        prior[original]=next((g for g in old[attr] if g[key]==stable_id),{})
    for g in l[attr]:
        prev=prior.get(g["name"],{})
        g[key]=prev.get(key) or t.get("sourceGroupIds",{}).get(g["name"]) or uid("group")
        if kind=="xy":
            g["columnId"]=g[key]
        for i,sub in enumerate(g.get("subcolumns",[])):
            subs=prev.get("subcolumns",[])
            sub["subcolumnId"]=subs[i]["subcolumnId"] if i<len(subs) else uid("sub")
    t["sourceGroupIds"]={g["name"]:g[key] for g in l[attr]}
    if len(set(t["sourceGroupIds"].values()))!=len(l[attr]):
        raise ValueError("ambiguous_source_group")
    l["cells"]={c[0]:{} for c in columns(l)}
    t.update(layout=l,source=dict(source,syncedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),unit=selected[0].get("unit")),
             refs={},reasons={},rowLabels={},rowCount=0)
    def put(cid,i,r):
        pos=cid+":"+str(i)
        ref={k:r.get(k) for k in ("rowId","imageFile","roiId","row")}
        t["refs"][pos]=ref
        t["reasons"][pos]=excluded.get(r["rowId"])
        l["cells"][cid][str(i)]=dict(value=r["primaryValue"],excluded=r["rowId"] in excluded)
    for j,time in enumerate(times,1):
        if kind=="grouped":
            t["rowLabels"][str(j)]=time
        if kind=="xy":
            for i in range(max(len(d.get(time,[])) for d in data.values())):
                l["cells"]["x-0001"][str(t["rowCount"]+i+1)]=dict(value=time_number(time),excluded=False)
        for g in l[attr]:
            for i,r in enumerate(data[g["name"]].get(time,[])):
                if kind=="grouped":
                    put(g["subcolumns"][i]["subcolumnId"],j,r)
                else:
                    put(g[key],len(l["cells"][g[key]])+1 if kind=="column" else t["rowCount"]+i+1,r)
        t["rowCount"]=max(len(c) for c in l["cells"].values()) if kind!="grouped" else j
    l["rows"]=list(range(1,t["rowCount"]+1))
    out.update(syncedRowCount=len(selected),skippedExcludedCount=skipped,mappingNote="按组及记录 ID 同步")
    return t


def update(s,k,op,p,rows,out,root):
    from runtime.prism_stats_ext import compute
    tables,analyses=s["tables"],s["analyses"]
    if k=="table":
        t=sync(s,p,rows,out) if op=="import_image" else find(tables,"tableId",p["tableId"])
        linked=[a for a in analyses if a["tableId"]==t["tableId"]]
        if p.get("op")=="delete_table":
            if linked or t.get("graphIds"):
                refs=[]
                if linked:
                    refs.append(f"{len(linked)} 个统计分析")
                if t.get("graphIds"):
                    refs.append(f"{len(t['graphIds'])} 张科研图表")
                raise ValueError(f"该表仍被 {'、'.join(refs)} 引用，请先删除相关分析或图表后再删表")
            tables.remove(t)
            return None,True
        if p.get("op")=="duplicate_table":
            dup=deepcopy(t)
            dup["tableId"]=uid("table")
            dup["name"]=_unique_name(tables,t["name"]+" 副本","name")
            dup["layout"]["tableId"]=dup["tableId"]
            dup["layout"]["name"]=dup["name"]
            dup["analysisIds"]=[]
            dup["graphIds"]=[]
            finish(dup)
            dup["updatedAt"]=now_iso()
            tables.append(dup)
            out.update(updatedAnalyses=[],affectedAnalysisIds=[])
            return dup,True
        if op!="import_image":
            edit(t,op,p,out)
        t["updatedAt"]=now_iso()
        finish(t)
        for a in linked:
            try:
                if not p.get("recomputeLinked",True):
                    raise ValueError("数据已变，请重算")
                compute(t,a)
            except (ArithmeticError,ValueError,KeyError,IndexError) as e:
                invalidate(a, t, str(e), "error" if p.get("recomputeLinked",True) else "stale")
        out.update(updatedAnalyses=linked,affectedAnalysisIds=[a["analysisId"] for a in linked])
        obj=t
    elif k=="analysis":
        a=find(analyses,"analysisId",p["analysisId"]) if p.get("analysisId") else None
        action=p.get("action")
        if action=="rename":
            if not a:
                raise ValueError("analysis_not_found")
            new_name=p.get("name","")
            if not isinstance(new_name,str) or not new_name.strip() or len(new_name)>80:
                raise ValueError("invalid_table_name")
            a["name"]=new_name.strip()
            a["updatedAt"]=now_iso()
            return a,True
        if action=="duplicate":
            if not a:
                raise ValueError("analysis_not_found")
            dup=deepcopy(a)
            dup["analysisId"]=uid("analysis")
            dup["name"]=_unique_name(analyses,a["name"]+" 副本","name")
            dup["isPaperSource"]=False
            dup["updatedAt"]=now_iso()
            analyses.append(dup)
            t=find(tables,"tableId",dup["tableId"])
            t["analysisIds"]=[v["analysisId"] for v in analyses if v["tableId"]==t["tableId"]]
            return dup,True
        if action=="delete":
            if not a:
                raise ValueError("analysis_not_found")
            used_by_graphs=sum(1 for g in s["graphs"] if g.get("analysisId")==a["analysisId"])
            is_paper=s["paperBinding"].get("analysisId")==a["analysisId"]
            if used_by_graphs:
                raise ValueError(f"该分析仍被 {used_by_graphs} 张科研图表引用，请先解除引用后再删除")
            if is_paper:
                s["paperBinding"] = dict(analysisId=None)
            analyses.remove(a)
            for t in tables:
                t["analysisIds"]=[v["analysisId"] for v in analyses if v["tableId"]==t["tableId"]]
            return None,True
        if op=="select_for_paper":
            if not a or a.get("status")!="ok" or a["values"].get("pValue") is None:
                raise ValueError("no_p_value_in_analysis · 没有可绑定的 P 值")
            s["paperBinding"]=dict(analysisId=a["analysisId"],label=p.get("fieldLabel") or "P")
        else:
            t=find(tables,"tableId",p["tableId"])
            is_new_analysis=a is None
            if not a:
                a=dict(analysisId=uid("analysis"),tableId=t["tableId"],autoManaged=bool(p.get("autoManaged",False)))
                analyses.append(a)
            if a["tableId"]!=t["tableId"]:
                raise ValueError("analysis_table_mismatch")
            default_a_name=f"{TEST_LABELS.get(p['test'], p['test'])} · {t['name']}"
            if p.get("preserveAutoManaged"):
                next_auto=a.get("autoManaged") is True
                eff_test=p["test"]
                eff_params=p.get("params") or {}
                eff_name=p.get("name") or a.get("name") or default_a_name
            elif p.get("autoManaged") is True:
                if is_new_analysis or a.get("autoManaged") is True:
                    next_auto=True
                    eff_test=p["test"]
                    eff_params=p.get("params") or {}
                    eff_name=p.get("name") or default_a_name
                else:
                    # Protect legacy (autoManaged is None) and manual (autoManaged is False) analyses from auto overwrite!
                    next_auto=False
                    eff_test=a["test"]
                    eff_params=dict(a.get("params") or {})
                    eff_name=a.get("name") or default_a_name
            else:
                next_auto=False
                eff_test=p["test"]
                eff_params=p.get("params") or {}
                eff_name=p.get("name") or default_a_name
            a.update(name=eff_name,test=eff_test,params=eff_params,
                     autoManaged=next_auto,updatedAt=now_iso())
            compute(t,a)
            out["createdGraph"]=None
            if p.get("autoCreateGraph"):
                from runtime.prism_svg import chart
                out["createdGraph"]=chart(s,"graph","render",a,{},root)[0]
                if out["createdGraph"]:
                    out["createdGraph"]["updatedAt"]=now_iso()
        obj=a
    else:
        from runtime.prism_svg import chart
        obj,change=chart(s,k,op,p,out,root)
        if not change:
            return obj,False
        if obj is not None:
            obj["updatedAt"]=now_iso()
    if k=="table" or (k=="analysis" and op=="run"):
        skip_draw = (k == "table" and op in ("edit", "exclude"))
        from runtime.prism_svg import draw
        for g in s["graphs"]:
            if g["tableId"]==t["tableId"]:
                a_link = next((a for a in s["analyses"] if a["analysisId"] == g.get("analysisId")), None)
                g.update(svgSha256=None,inputDigest=t["inputDigest"],dataVersion=t["documentVersion"],
                         resultVersion=a_link.get("resultVersion") if a_link else None,dirty=skip_draw)
                for f in s["figures"]:
                    if any(z["graphId"]==g["graphId"] for z in f["slots"]):
                        f["svgSha256"]=None
                if not skip_draw:
                    try:
                        draw(s,g)
                    except (ValueError,ArithmeticError) as exc:
                        g["notices"]=[]
                        g["warning"]=str(exc)
    for t in tables:
        for group in ("analysis","graph"):
            t[group+"Ids"]=[v[group+"Id"] for v in s[KEY[group]] if v["tableId"]==t["tableId"]]
    if k=="graph" and obj is not None:
        for f in s["figures"]:
            if any(z["graphId"]==obj["graphId"] for z in f["slots"]):
                f["svgSha256"]=None
    return obj,True
