"""Deterministic XML geometry. No user strings become markup or paint URLs."""
from copy import deepcopy
import hashlib
import math
import os
import re
from xml.etree import ElementTree as ET
from editors.prism.graph import GraphModel, POINT_SHAPES
from editors.prism.figure import nice_axis, build_figure, update_figure_title, export_figure_svg
from runtime.prism_workspace import find, uid, KINDS
from runtime.prism_stats_ext import groups, summary

PALETTES = {'nature': {'label': 'Nature',
            'description': '编辑部深蓝/朱红/青绿经典学术配色',
            'colors': ['#2B4C7E',
                       '#B84231',
                       '#0E7C6B',
                       '#5B4B8A',
                       '#9E6A1A',
                       '#4A6074']},
 'science': {'label': 'Science',
             'description': '海军蓝/学术红/森绿高区分配色',
             'colors': ['#1F4E79',
                        '#A6362E',
                        '#2C7A52',
                        '#6A4C93',
                        '#B86B14',
                        '#475569']},
 'cell': {'label': 'Cell',
          'description': '青蓝/陶土/橄榄柔和刊物配色',
          'colors': ['#0F6270',
                     '#C04B2C',
                     '#4E6B1E',
                     '#7B3E7D',
                     '#B07814',
                     '#4B5563']},
 'grayscale': {'label': '黑白灰打印',
               'description': '灰度期刊投稿安全版（配合点形与填充区分）',
               'colors': ['#1F2937',
                          '#4B5563',
                          '#6B7280',
                          '#868F9C',
                          '#374151',
                          '#111827'],
               'pointShapes': ['circle',
                               'square',
                               'triangle',
                               'diamond',
                               'cross',
                               'circle']},
 'okabe_ito': {'label': '色盲友好',
               'description': '改良版 Okabe-Ito（加深至白纸 ≥3:1）',
               'colors': ['#00629B',
                          '#B85C00',
                          '#007D5C',
                          '#9E3B6E',
                          '#4A6FA5',
                          '#6B5B00']}}
INK="#172033"
STYLE=dict(palette="nature",errorBars="sd",errorBarDirection="auto",errorBarWidth=1.4,errorBarCapWidth=7,
           pointShape="by_group",pointSize=3.6,pointOpacity=.85,
           barWidthPct=62,barFillOpacity=.75,barStrokeWidth=1.2,lineWidth=1.8,
           titleFontSize=18,axisLabelFontSize=14,
           plotWidth=None,plotHeight=None,sigOffsetY=0.0,
           yAxis=dict(mode="auto"),xAxis=dict(mode="auto"),
           xLabel="",yLabel="",legendOn=True,showGrid=False,showNs=False,
           showFittedCurve=True,showConfidenceBand=True,
           significanceVisibility={},bracketStyle="stars",previewTheme="paper")
ALL_POINT_SHAPES = POINT_SHAPES + ("hollow_circle", "by_group", "none")


def all_palettes():
    from runtime.user_presets import custom_palette_map
    merged = {k: dict(v) for k, v in PALETTES.items()}
    for pid, p in custom_palette_map().items():
        merged[pid] = dict(p)
    return merged


def _resolve_palette(pid):
    palettes = all_palettes()
    if pid in palettes:
        return palettes[pid], pid
    return PALETTES["nature"], "nature"


def node(parent,tag,**attrs):
    return ET.SubElement(parent,tag,{k.replace('_','-'):str(v) for k,v in attrs.items()})


def text(g,x,y,value,size=14,anchor="middle",**attrs):
    node(g,"text",x=x,y=y,font_size=size,text_anchor=anchor,**attrs).text=str(value)


def line(g,x,y,u,v,color=INK,w=1.4,**attrs):
    node(g,"line",x1=x,y1=y,x2=u,y2=v,stroke=color,stroke_width=w,**attrs)


def points(xy):
    return " ".join("%.6f,%.6f"%z for z in xy)


def mark(g,x,y,s,shape,color,opacity=1,line_width=1.8,role=None):
    if shape=="none" or opacity<=0:
        return
    extra = {"data_role": role} if role else {}
    if shape=="hollow_circle":
        node(g,"circle",cx=x,cy=y,r=s,fill="#ffffff",fill_opacity=opacity,stroke=color,stroke_width=max(1.2,line_width*0.85),stroke_opacity=opacity,**extra)
        return
    if shape=="cross":
        node(g,"path",d=f"M{x-s} {y-s}l{2*s} {2*s}m0 {-2*s}l{-2*s} {2*s}",stroke=color,stroke_width=max(1.4,line_width),stroke_opacity=opacity,fill="none",**extra)
        return
    attrs=dict(fill=color,fill_opacity=opacity,stroke="#ffffff",stroke_width=.7,stroke_opacity=min(1,opacity+0.1),**extra)
    if shape=="circle":
        node(g,"circle",cx=x,cy=y,r=s,**attrs)
    elif shape=="square":
        node(g,"rect",x=x-s,y=y-s,width=2*s,height=2*s,**attrs)
    else:
        xy=[(x,y-s*1.3),(x+s,y+s),(x-s,y+s)] if shape=="triangle" else [(x,y-s*1.4),(x+s,y),(x,y+s*1.4),(x-s,y)]
        node(g,"polygon",points=points(xy),**attrs)


def _beeswarm_offsets(vals, y_fn, max_spread, point_size):
    """Deterministic Y-aware horizontal fan so replicates never pile on one vertical line."""
    if not vals:
        return []
    tol = max(6.0, point_size * 2.15)
    step = max(point_size * 2.15, 5.5)
    indexed = sorted(enumerate(vals), key=lambda item: (y_fn(item[1]), item[0]))
    offsets = [0.0] * len(vals)
    cluster = []
    def flush(bucket):
        n = len(bucket)
        if n == 1:
            offsets[bucket[0][0]] = 0.0
            return
        span = min(max_spread * 2, (n - 1) * step)
        actual_step = span / max(1, n - 1)
        for rank, (orig_i, _) in enumerate(bucket):
            offsets[orig_i] = -span / 2.0 + rank * actual_step
    for item in indexed:
        py = y_fn(item[1])
        if not cluster or abs(py - y_fn(cluster[0][1])) <= tol:
            cluster.append(item)
        else:
            flush(cluster)
            cluster = [item]
    flush(cluster)
    return offsets


def brackets(a,ids,st):
    layers=[]
    result=[]
    visibility=st["significanceVisibility"]
    show_ns=bool(st.get("showNs",False))
    candidates=[]
    for c in a.get("comparisons",[]):
        default_vis = bool(c["reject"]) or (show_ns and c.get("stars")=="ns")
        if not visibility.get(c["comparisonId"], default_vis):
            continue
        if c["groupA"] in ids and c["groupB"] in ids:
            i,j=sorted((ids.index(c["groupA"]),ids.index(c["groupB"])))
            candidates.append((j-i,i,j,c))
    for _,i,j,c in sorted(candidates,key=lambda z:z[:3]):
        level=next((n for n,blocks in enumerate(layers) if all(b+.15<i or a>j+.15 for a,b in blocks)),len(layers))
        if level==len(layers):
            layers.append([])
        layers[level].append((i,j))
        pv="P<0.0001" if c["adjustedPValue"]<0.0001 else "P=%.3g"%c["adjustedPValue"]
        label=dict(stars=c["stars"],both=c["stars"]+" "+pv,p_value=pv)[st["bracketStyle"]]
        result.append((i,j,level,label))
    return result,len(layers)


def validate(st,kind):
    allowed={"xy":["xy_line_fit"],"grouped":["grouped_bar_scatter","bar_scatter","scatter_mean","box_whisker"],
             "column":["bar_scatter","scatter_mean","box_whisker"]}
    for key,default in STYLE.items():
        if key not in st:
            st[key]=deepcopy(default)
    if not all(isinstance(st[k],str) for k in ("title","xLabel","yLabel")):
        raise ValueError("invalid_graph_label")
    if any(re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]",st[k]) for k in ("title","xLabel","yLabel")):
        raise ValueError("invalid_graph_label")
    if st["chartType"] not in allowed[kind]:
        raise ValueError("invalid_chart_type")
    if st["errorBars"] not in ("none","sd","sem","ci95"):
        raise ValueError("invalid_palette")
    if st.get("errorBarDirection","auto") not in ("auto","up","both"):
        raise ValueError("invalid_error_direction")
    for k,lo,hi in (("pointSize",1.0,10.0),("pointOpacity",0.0,1.0),("barWidthPct",25,95),
                    ("barFillOpacity",0.0,1.0),("barStrokeWidth",0.0,4.0),("lineWidth",0.6,4.5),
                    ("errorBarWidth",0.6,4.0),("errorBarCapWidth",0.0,16.0),
                    ("titleFontSize",10,28),("axisLabelFontSize",9,24)):
        if not isinstance(st[k],(int,float)) or isinstance(st[k],bool) or not lo<=st[k]<=hi:
            raise ValueError("invalid_"+k)
    if st["pointShape"] not in ALL_POINT_SHAPES:
        raise ValueError("invalid_point_shape")
    for k,lo,hi in (("plotWidth",240.0,760.0),("plotHeight",160.0,540.0)):
        val=st.get(k)
        if val is not None and (not isinstance(val,(int,float)) or isinstance(val,bool) or not lo<=val<=hi):
            raise ValueError("invalid_"+k)
    sig_off=st.get("sigOffsetY",0.0)
    if sig_off is not None and (not isinstance(sig_off,(int,float)) or isinstance(sig_off,bool) or not -120.0<=sig_off<=120.0):
        raise ValueError("invalid_sigOffsetY")


def draw(s,graph):
    t=find(s["tables"],"tableId",graph["tableId"])
    st=graph["style"]
    validate(st,t["kind"])
    a=find(s["analyses"],"analysisId",graph["analysisId"]) if graph.get("analysisId") else {}
    if a and a["tableId"]!=t["tableId"]:
        raise ValueError("analysis_table_mismatch")
    graph["warning"]="分析失效，仅显示数据 · "+", ".join(a["diagnostics"]) if a and a["status"]!="ok" else None
    model=GraphModel(graph["graphId"],st["title"])
    model.sync_from_table(KINDS[t["kind"]].from_snapshot(t["layout"]),[c[0] for c in t["columns"]],
                          t["documentVersion"],t["inputDigest"],a.get("resultVersion"))
    graph.update(inputDigest=model.input_digest,dataVersion=model.data_version,resultVersion=model.result_version)
    palette,resolved_pid=_resolve_palette(st["palette"])
    st["palette"]=resolved_pid
    data=groups(t)
    typ=st["chartType"]
    xy=typ=="xy_line_fit"
    grouped=typ=="grouped_bar_scatter"
    box=typ=="box_whisker"
    bar="bar" in typ
    xdata=data.pop(next(iter(data)))["points"] if xy else {}
    ids=list(data)
    rows=sorted({r for g in data.values() for r,_ in g["points"]})
    bars,nlevels=brackets(a,ids,st) if not xy else ([],0)
    fits={f["seriesId"]:f["curvePoints"] for f in (a.get("curveFit") or {}).get("seriesFits",[]) if st["showFittedCurve"]}
    series=[]
    extent=[]
    xs=[]
    p_colors=palette["colors"]
    for i,(gid,g) in enumerate(data.items()):
        color=p_colors[i%len(p_colors)]
        shape=st["pointShape"]
        if shape=="by_group":
            shapes=palette.get("pointShapes",POINT_SHAPES)
            shape=shapes[i%len(shapes)]
        for cid in g["ids"]:
            model.set_style(cid,pointShape="circle" if shape in ("none","hollow_circle") else shape,color=color,pointSize=st["pointSize"],lineWidth=st["lineWidth"])
        buckets={}
        for pos,v in g["points"].items():
            if xy and pos not in xdata:
                continue
            key=xdata[pos] if xy else rows.index(pos[0]) if grouped else i
            buckets.setdefault(key,[]).append(v)
        marks=[]
        for key,vals in sorted(buckets.items()):
            info=summary(vals)
            m=info["mean"]
            e=(info["ci95High"]-m if len(vals)>1 else 0) if st["errorBars"]=="ci95" else info.get(st["errorBars"]) or 0
            extent.extend(vals)
            if not box:
                err_dir=st.get("errorBarDirection","auto")
                if err_dir=="up" or (err_dir=="auto" and bar and m>=0):
                    extent.append(m+e)
                else:
                    extent.extend([m-e,m+e])
            marks.append((key,vals,info,e))
            xs.append(key)
        curve=fits.get(gid,[])
        for c in curve:
            extent.append(c["y"])
            if st["showConfidenceBand"] and "low" in c:
                extent.extend([c["low"],c["high"]])
        series.append((g["name"],dict(pointShape=shape,color=color,pointSize=st["pointSize"],lineWidth=st["lineWidth"]),marks,curve))
    if not extent:
        raise ValueError("empty_graph_data")
    if bar:
        extent.append(0)
    low,high,ticks=nice_axis(min(extent),max(extent))
    axis=st["yAxis"]
    if axis.get("mode")=="manual":
        low,high=axis.get("min"),axis.get("max")
        if low is None or high is None or low>=high:
            raise ValueError("invalid_y_range")
        if min(extent)<low or max(extent)>high:
            raise ValueError("y_range_does_not_cover_data")
        step=axis.get("step") if axis.get("step") is not None else (high-low)/5
        if step<=0 or (high-low)/step>50:
            raise ValueError("invalid_y_range")
        ticks=[low+j*step for j in range(int((high-low)/step+1e-9)+1)]
    if high==low:
        low,high=min(extent),max(extent)
        ticks=[low,high]
    labels=[g["name"] for g in data.values()]
    if grouped:
        by_row=[[] for r in rows]
        for group_index,(_,_,marks,_) in enumerate(series):
            for row,values,info,error in marks:
                by_row[row].append((group_index,values,info,error))
        series=[]
        shapes=palette.get("pointShapes",POINT_SHAPES)
        for i,row in enumerate(rows):
            name=t.get("rowLabels",{}).get(str(row),"行 "+str(row))
            shape=shapes[i%len(shapes)] if st["pointShape"]=="by_group" else st["pointShape"]
            series.append((name,dict(pointShape=shape,pointSize=st["pointSize"],color=p_colors[i%len(p_colors)],lineWidth=st["lineWidth"]),by_row[i],[]))
    count=len(ids)
    pw=float(st["plotWidth"]) if st.get("plotWidth") is not None else None
    ph=float(st["plotHeight"]) if st.get("plotHeight") is not None else 300.0
    sig_off=float(st.get("sigOffsetY") or 0.0)
    if pw is not None:
        x0,x1=96,96+pw
        width=x1+36
    else:
        width=max(640,124+(count*(max(116,60*len(series)) if grouped else 132) if not xy else 0))
        x0,x1=96,width-36
    pitch=(x1-x0)/count
    slot=pitch/len(series) if grouped else pitch
    show_legend=bool(st["legendOn"])
    top=68+22*nlevels+(24*math.ceil(len(series)/4) if show_legend else 0)
    bottom=top+ph
    height=bottom+78
    def y(v):
        return bottom-(v-low)/(high-low)*ph
    def center(i):
        return x0+pitch*(i+.5)
    root=ET.Element("g",fill=INK,attrib={"font-family":"Helvetica, Arial, sans-serif"})
    text(root,width/2,28,st["title"],st["titleFontSize"],font_weight="bold",data_role="chart-title",style="cursor:text")
    max_tick=max(ticks) if ticks else None
    for tick in ticks:
        pos=y(tick)
        if st["showGrid"]:
            line(root,x0,pos,x1,pos,"#e3e8f0",1)
        line(root,x0-6,pos,x0,pos,INK,1.4)
        extra_tick={"data_role":"y-tick-max","style":"cursor:text"} if (max_tick is not None and abs(tick-max_tick)<=1e-9) else {}
        text(root,x0-10,pos+4.5,"%.5g"%tick,12.5,"end",**extra_tick)
    # Classic GraphPad Prism open L-shaped axes (left Y + bottom X, no outer box)
    line(root,x0,top,x0,bottom,INK,1.5,data_role="y-axis")
    line(root,x0,bottom,x1,bottom,INK,1.5,data_role="x-axis")
    text(root,(x0+x1)/2,height-14,st["xLabel"],st["axisLabelFontSize"],font_weight="600",data_role="x-axis-title",style="cursor:text")
    text(root,0,0,st["yLabel"],st["axisLabelFontSize"],font_weight="600",data_role="y-axis-title",style="cursor:text",transform=f"translate(22 {(top+bottom)/2}) rotate(-90)")
    if xy:
        ax=st["xAxis"]
        logscale=ax.get("logScale")
        transform=math.log10 if logscale else float
        if logscale and min(xs)<=0:
            raise ValueError("logX 要求正剂量")
        mn,mx=transform(min(xs)),transform(max(xs))
        if ax.get("mode")=="manual" and ax.get("min") is not None and ax.get("max") is not None:
            mn,mx=transform(ax["min"]),transform(ax["max"])
            if mn>transform(min(xs)) or mx<transform(max(xs)) or mn>=mx:
                raise ValueError("invalid_x_range")
        if mx==mn:
            mn,mx=mn-1,mx+1
        def x(u):
            return x0+12+(x1-x0-24)*(transform(u)-mn)/(mx-mn)
        for i in range(6):
            val=mn+(mx-mn)*i/5
            u=10**val if logscale else val
            line(root,x(u),bottom,x(u),bottom+6,INK,1.4)
            text(root,x(u),bottom+22,"%.4g"%u,12.5)
    else:
        for i,name in enumerate(labels):
            cx=center(i)
            line(root,cx,bottom,cx,bottom+6,INK,1.4)
            text(root,cx,bottom+23,name,13,font_weight="600",data_role="group-label",data_group_id=ids[i],data_group_index=i,style="cursor:text")
    eb_dir=st.get("errorBarDirection","auto")
    eb_w=st.get("errorBarWidth",1.4)
    eb_cap=st.get("errorBarCapWidth",7)
    bs_w=st.get("barStrokeWidth",1.2)
    pts_group=node(root,"g",data_role="points")
    eb_group=node(root,"g",data_role="error-bars")
    for i,(name,style,marks,curve) in enumerate(series):
        color,shape,lw=style["color"],style["pointShape"],style["lineWidth"]
        if show_legend:
            xx,yy=x0+(i%4)*(x1-x0)/4,50+24*(i//4)
            leg_shape="circle" if shape=="none" else shape
            if bar:
                node(root,"rect",x=xx-6,y=yy-5,width=12,height=10,fill=color,fill_opacity=max(0.2,st["barFillOpacity"]),stroke=color,stroke_width=max(0.8,bs_w))
            else:
                mark(root,xx,yy,4.8,leg_shape,color,max(0.25,st["pointOpacity"]),lw)
            text(root,xx+11,yy+4.5,name,12.5,"start")
        if xy:
            if curve and st["showConfidenceBand"] and "low" in curve[0]:
                band=[(x(z["x"]),y(z["low"])) for z in curve]+[(x(z["x"]),y(z["high"])) for z in reversed(curve)]
                node(root,"polygon",points=points(band),fill=color,fill_opacity=.14)
            path=[(x(c["x"]),y(c["y"])) for c in curve] or [(x(key),y(d["mean"])) for key,_,d,_ in marks]
            if path:
                node(root,"path",d="M"+" L".join(points([pt]) for pt in path),stroke=color,stroke_width=lw,fill="none")
        for key,vals,d,e in marks:
            mid=x(key) if xy else center(key)+(i-(len(series)-1)/2)*slot if grouped else center(i)
            m=d["mean"]
            w=slot*st["barWidthPct"]/100
            gi=key if (grouped and isinstance(key,int)) else i
            g_attrs={"data_group_id":ids[gi],"data_group_name":labels[gi],"data_group_index":gi,"data_palette_index":i%len(p_colors)} if (not xy and 0<=gi<len(ids)) else {}
            if bar:
                node(root,"rect",x=mid-w/2,y=min(y(m),y(0)),width=w,height=abs(y(m)-y(0)),
                     fill=color,fill_opacity=st["barFillOpacity"],stroke=color,stroke_width=bs_w,data_role="bar",**g_attrs)
            if box:
                line(eb_group,mid,y(min(vals)),mid,y(max(vals)),color,eb_w)
                for v in (min(vals),max(vals)):
                    line(eb_group,mid-min(w/4,eb_cap*1.4),y(v),mid+min(w/4,eb_cap*1.4),y(v),color,eb_w)
                node(root,"rect",x=mid-w/2,y=y(d["q3"]),width=w,height=max(1,y(d["q1"])-y(d["q3"])),
                     fill=color,fill_opacity=st["barFillOpacity"],stroke=color,stroke_width=max(0.8,bs_w),data_role="box",**g_attrs)
                line(root,mid-w/2,y(d["median"]),mid+w/2,y(d["median"]),INK,max(1.6,bs_w+0.4))
                if shape!="none":
                    offsets=_beeswarm_offsets(vals,y,min(w*0.34,22),style["pointSize"])
                    for off,v in zip(offsets,vals):
                        mark(pts_group,mid+off,y(v),style["pointSize"],shape,color,st["pointOpacity"],lw,role="point")
                continue
            if not bar and not xy:
                line(root,mid-w/2,y(m),mid+w/2,y(m),color,max(2.0,lw))
            if e:
                up_only=(eb_dir=="up" or (eb_dir=="auto" and bar and m>=0))
                lo_v = m if up_only else (m - e)
                hi_v = (m - e) if (up_only and m < 0) else (m + e)
                if up_only and m < 0:
                    lo_v, hi_v = m - e, m
                line(eb_group,mid,y(lo_v),mid,y(hi_v),INK,eb_w)
                caps = [lo_v] if (up_only and m < 0) else ([hi_v] if up_only else [lo_v, hi_v])
                for v in caps:
                    line(eb_group,mid-eb_cap,y(v),mid+eb_cap,y(v),INK,eb_w)
            if shape!="none":
                offsets=[0.0]*len(vals) if xy else _beeswarm_offsets(vals,y,min(w*0.36,26),style["pointSize"])
                for off,v in zip(offsets,vals):
                    mark(pts_group,mid+off,y(v),style["pointSize"],shape,color,st["pointOpacity"],lw,role="point")
    sig_group=node(root,"g",data_role="sig-brackets")
    if bars:
        max_level=max(level for _,_,level,_ in bars)
        min_allowed_off=24.0-(top-14-max_level*22)
        eff_sig_off=max(sig_off,min_allowed_off)
        for i,j,level,label in bars:
            yy=top-14-level*22+eff_sig_off
            left,right=center(i),center(j)
            node(sig_group,"path",d=f"M{left} {yy+6}V{yy}H{right}v6",stroke=INK,stroke_width=1.25,fill="none",data_layer=level)
            text(sig_group,(left+right)/2,yy-4,label,12.5,font_weight="600")
    return root,width,height,len(bars),extent


def sheet(s,f):
    parts=[]
    available=[]
    total=0
    for slot in f["slots"]:
        if slot["graphId"]:
            graph=find(s["graphs"],"graphId",slot["graphId"])
            part=draw(s,graph)
            available.extend(part[4])
            parts.append(part)
            total+=part[3]
        else:
            parts.append(None)
    scale=min(12,4800/max(f["widthMm"],f["heightMm"]))
    w,h=f["widthMm"]*scale,f["heightMm"]*scale
    title=f["title"]
    root=ET.Element("g",fill=INK)
    if not available:
        text(root,w/2,24,title,20)
        return root,w,h,0,[]
    # C06 requires real nonempty points for every layout slot. Empty slots share
    # the sheet extent for geometry only and emit no observations.
    panels=[dict(points=[min(p[4]),max(p[4])] if p else [min(available),max(available)]) for p in parts]
    record=build_figure(panels,None,{},width=w,height=h,rows=f["rows"],cols=f["cols"],
                        margin=f["marginMm"]*scale,gap=f["gapMm"]*scale,figure_id=f["figureId"])
    record=update_figure_title(record,title or "Figure")
    export=export_figure_svg(record)
    text(root,w/2,24,title,22,font_weight="bold")
    style=f["labelStyle"]
    size=style["fontSizePt"]*25.4/72*scale
    for slot,panel,part in zip(f["slots"],record["panels"],parts):
        if not part:
            continue
        rect=panel["rect"]
        x,y=rect["x"],rect["y"]
        inset=size if style["position"]=="top-left" else 0
        factor=min((rect["width"]-inset)/part[1],rect["height"]/part[2])
        if factor<=0:
            raise ValueError("panel_too_small")
        dx=x+inset+(rect["width"]-inset-part[1]*factor)/2
        dy=y+(rect["height"]-part[2]*factor)/2
        node(root,"g",transform=f"translate({dx} {dy}) scale({factor})").append(part[0])
        text(root,x,y+size,slot["label"],size,"start",font_weight="bold" if style["bold"] else "normal")
    return root,export["width"],export["height"],total,available


def layout(f,p):
    preset=p.get("preset",f.get("preset","2x2"))
    r,c=(p.get("rows"),p.get("cols")) if preset=="custom" else map(int,preset.split("x"))
    if min(r,c)<1 or not 2<=r*c<=12:
        raise ValueError("invalid_panel_count")
    prev=f.get("slots",[])
    if any(v["graphId"] for v in prev[r*c:]):
        raise ValueError("请先清空超出新网格的槽位")
    slots=[]
    for i in range(r*c):
        label=chr(65+i)
        slots.append(dict(slotId=label,label=label,row=i//c+1,col=i%c+1,graphId=prev[i]["graphId"] if i<len(prev) else None))
    for v in p.get("slots") or []:
        find(slots,"slotId",v.get("slotId") or chr(65+(v["row"]-1)*c+v["col"]-1))["graphId"]=v["graphId"]
    f.update(preset=preset,rows=r,cols=c,slots=slots,heightMm=p.get("heightMm") or 95*r)


def change_figure(s,op,p):
    if op=="create":
        f=dict(figureId=uid("figure"),title=p.get("title") or "Figure "+str(len(s["figures"])+1),
               widthMm=p.get("widthMm") or 175,gapMm=5,marginMm=6,
               labelStyle=dict(case="upper",position="top-left",fontSizePt=11,bold=True))
        layout(f,p)
        s["figures"].append(f)
    else:
        f=find(s["figures"],"figureId",p["figureId"])
        if op!="update":
            return f
        q=p.get("payload",{})
        action=p["op"]
        def slot(key):
            return find(f["slots"],"slotId",q[key])
        if action=="delete_figure":
            s["figures"].remove(f)
            return None
        elif action=="duplicate_figure":
            dup=deepcopy(f)
            dup["figureId"]=uid("figure")
            existing={x.get("title") for x in s["figures"]}
            base=(f["title"]+" 副本")[:72]
            name=base
            idx=2
            while name in existing:
                name=f"{base} ({idx})"[:80]
                idx+=1
            dup["title"]=name
            s["figures"].append(dup)
            return dup
        elif action=="update_meta":
            for key in ("title","widthMm","heightMm","gapMm","marginMm"):
                if key in q:
                    f[key]=q[key]
            f["labelStyle"].update(q.get("labelStyle",{}))
        elif action=="set_preset":
            layout(f,q)
        elif action=="swap_slots":
            a,b=slot("slotA"),slot("slotB")
            a["graphId"],b["graphId"]=b["graphId"],a["graphId"]
        elif action in ("clear_slot","assign_slot"):
            slot("slotId")["graphId"]=None if action=="clear_slot" else q["graphId"]
        else:
            raise ValueError("invalid_figure_operation")
    if not 20<=f["widthMm"]<=420 or not 20<=f["heightMm"]<=1000 or not 4<=f["labelStyle"]["fontSizePt"]<=36:
        raise ValueError("invalid_figure_size")
    for z in f["slots"]:
        z["label"]=z["slotId"].lower() if f["labelStyle"]["case"]=="lower" else z["slotId"]
    f["figureRevision"]="f"+str(int(f.get("figureRevision","f0")[1:])+1)
    return f


def write(root,name,blob):
    directory=root/"exports"
    if root.resolve()!=root or directory.is_symlink():
        raise ValueError("symlink_not_allowed")
    directory.mkdir(exist_ok=True)
    stem=re.sub(r'[^\w .−-]',"_",re.sub(r'(?i)\.svg$',"",name)).strip(". ")[:70] or "Figure"
    fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for i in range(1,10001):
            filename=stem+("-"+str(i) if i>1 else "")+".svg"
            try:
                fp=os.open(filename,os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600,dir_fd=fd)
            except FileExistsError:
                continue
            with os.fdopen(fp,"wb") as f:
                f.write(blob)
            return str(directory/filename)
        raise ValueError("filename_conflict")
    finally:
        os.close(fd)


def chart(s,k,op,p,out,root):
    change=op in ("create","update","update_style")
    if k=="figure":
        obj=change_figure(s,op,p)
        if obj is None:
            out.update(svg=None,svgSha256=None)
            return None,True
        part=sheet(s,obj)
        out["panelCount"]=sum(bool(v["graphId"]) for v in obj["slots"])
        if not out["panelCount"] and op=="export_svg" and p.get("writeToProject",True):
            raise ValueError("empty_figure_slots")
        name=obj["title"]
    else:
        if op!="render" and not p.get("graphId"):
            raise ValueError("graph_not_found")
        if p.get("graphId"):
            obj=find(s["graphs"],"graphId",p["graphId"])
            g_action=p.get("action")
            if g_action=="delete":
                used=sum(1 for f in s["figures"] if any(z["graphId"]==obj["graphId"] for z in f["slots"]))
                if used:
                    raise ValueError(f"该图表仍被 {used} 个多图拼版引用，请先从拼版槽位移除")
                s["graphs"].remove(obj)
                out.update(svg=None,svgSha256=None)
                return None,True
            if g_action=="duplicate":
                dup=deepcopy(obj)
                dup["graphId"]=uid("graph")
                existing={x.get("name") for x in s["graphs"]}
                base=(obj["name"]+" 副本")[:72]
                name=base
                idx=2
                while name in existing:
                    name=f"{base} ({idx})"[:80]
                    idx+=1
                dup["name"]=name
                s["graphs"].append(dup)
                part=draw(s,dup)
                content,w,h,n,_=part
                doc=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",viewBox=f"0 0 {w} {h}",width="85mm",height=f"{85*h/w:.9g}mm")
                node(doc,"title").text=dup["style"]["title"]
                node(doc,"desc").text="Prism · "+dup["style"]["chartType"]
                node(doc,"rect",width=w,height=h,fill="white")
                doc.append(content)
                svg=ET.tostring(doc,encoding="unicode").replace("http:","&#104;ttp:").replace("https:","&#104;ttps:")
                dup["svgSha256"]=hashlib.sha256(svg.encode()).hexdigest()
                out.update(svg=svg,svgSha256=dup["svgSha256"],bracketCount=n,widthMm=85,heightMm=85*h/w,warning=dup.get("warning"),savedPath=None,originalsUnchanged=True)
                return dup,True
            if g_action=="rename":
                new_name=p.get("name","")
                if not isinstance(new_name,str) or not new_name.strip() or len(new_name)>80:
                    raise ValueError("invalid_table_name")
                obj["name"]=new_name.strip()
                part=draw(s,obj)
                name=obj["style"]["title"]
                change=True
        else:
            t=find(s["tables"],"tableId",p["tableId"])
            typ=dict(column="bar_scatter",grouped="grouped_bar_scatter",xy="xy_line_fit")[t["kind"]]
            obj=dict(graphId=uid("graph"),tableId=t["tableId"],analysisId=p.get("analysisId"),name=t["name"],
                     style=dict(STYLE,chartType=typ,title=t["name"]))
            s["graphs"].append(obj)
            change=True
        if p.get("previewTheme"):
            obj["style"]["previewTheme"]=p["previewTheme"]
        if op=="update_style" or change:
            for field,value in p.get("style",{}).items():
                if field in ("xAxis","yAxis","significanceVisibility"):
                    value={**obj["style"][field],**value}
                obj["style"][field]=value
            if p.get("name"):
                obj["name"]=p["name"]
            if "analysisId" in p:
                obj["analysisId"]=p["analysisId"]
        part=draw(s,obj)
        name=obj["style"]["title"]
    content,w,h,n,_=part
    mm=p.get("widthMm") if p.get("widthMm") is not None else obj.get("widthMm",85)
    px=p.get("widthPx")
    if not 20<=mm<=420 or (px is not None and not 20<=px<=20000):
        raise ValueError("invalid_export_width")
    if px is not None:
        if p.get("dpiRef",96)<=0:
            raise ValueError("invalid_export_width")
        mm=px*25.4/p.get("dpiRef",96)
    width=px if px is not None else mm
    unit="px" if px is not None else "mm"
    doc=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",viewBox=f"0 0 {w} {h}",width=f"{width:g}{unit}",height=f"{width*h/w:.9g}{unit}")
    node(doc,"title").text=name
    node(doc,"desc").text="Prism · "+(obj.get("style",{}).get("chartType") or obj.get("preset",""))
    node(doc,"rect",width=w,height=h,fill="white")
    doc.append(content)
    # Encode the mandatory namespace URI as an XML character reference.
    svg=ET.tostring(doc,encoding="unicode").replace("http:","&#104;ttp:").replace("https:","&#104;ttps:")
    ET.fromstring(svg)
    blob=svg.encode()
    checksum=hashlib.sha256(blob).hexdigest()
    out.update(svg=svg,svgSha256=checksum,bracketCount=n,widthMm=mm,heightMm=mm*h/w,warning=obj.get("warning"),savedPath=None,originalsUnchanged=True)
    if change or op=="render":
        obj["svgSha256"]=checksum
    if op=="export_svg" and p.get("writeToProject",True):
        out["savedPath"]=write(root,p.get("filename") or name,blob)
    return obj,change
