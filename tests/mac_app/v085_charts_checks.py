"""Synthetic chart-specific controls through the persisted Prism workspace port."""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime.prism_workspace import Workspace
from runtime.prism_svg import ET


def nodes(doc, role):
    return doc.findall(".//*[@data-role='%s']" % role)


def verify(root):
    ws, checks, types = Workspace(root), [], set()

    def check(value, label):
        if not value:
            raise AssertionError(label)
        checks.append(label)

    def rpc(op, **params):
        return ws.call("prism." + op, params, [])

    def table(kind, data, **params):
        tid = rpc("table.create", kind=kind, **params)["table"]["tableId"]
        t = rpc("table.paste", tableId=tid, mode="replace", hasHeaderRow=False, text=data)["table"]
        ids = list(dict.fromkeys(c[2] for c in t["columns"]))
        return tid, ids[1:] if kind == "xy" else ids

    def render(typ, role, analysis=None, **style):
        types.add(typ)
        result = rpc("graph.render", tableId=tid, analysisId=analysis, style=dict(chartType=typ, **style))
        doc = ET.fromstring(result["svg"])
        gid = result["graph"]["graphId"]
        check(nodes(doc, role), typ + " geometry")
        check("bar" in typ or not nodes(doc, "bar"), typ + " layer isolation")
        exported = rpc("graph.export_svg", graphId=gid, writeToProject=False)
        check(nodes(ET.fromstring(exported["svg"]), role)[0].attrib == nodes(doc, role)[0].attrib, typ + " export")
        return gid, doc

    def change(**style):
        return ET.fromstring(rpc("graph.update_style", graphId=gid, style=style)["svg"])

    def edit(**patch):
        return change(plotStyles={typ + "/" + ids[0]: patch})

    tid, ids = table("grouped", "1\t1.4\t2\t2.4\n2.3\t2.5\t3.1\t3.8\n3\t3.5\t5\t5.4")
    gid, doc = render("grouped_bar_scatter", "bar")
    check(len(nodes(doc, "bar")) == 6, "grouped columns")
    typ = "grouped_line"
    gid, doc = render(typ, "grouped-line", yAxis=dict(mode="manual", min=0, max=8, step=1))
    second = nodes(doc, "grouped-line")[1].attrib
    doc = edit(lineColor="#B31255", lineWidth=1.1, lineStyle="dashdot",
               pointSize=2, pointShape="square", openMarker=True, errorBars="sem",
               errorBarColor="#007766", errorBarCapWidth=11, errorBarWidth=2.6)
    a, b = nodes(doc, "grouped-line")
    check(b.attrib == second, "other series stable")
    check(a.get("stroke") == "#B31255" and float(a.get("stroke-width")) == 1.1, "no width clamp")
    check(a.get("stroke-dasharray") == "7,3,2,3", "dashdot")
    point = nodes(doc, "point")[0]
    check(point.tag.endswith("rect") and float(point.get("width")) == 4, "small square")
    check(point.get("fill") == "#FFFFFF" and point.get("stroke") == "#B31255", "open marker")
    cap = nodes(doc, "error-bars")[0][1]
    check(float(cap.get("x2"))-float(cap.get("x1")) == 22 and cap.get("stroke") == "#007766"
          and float(cap.get("stroke-width")) == 2.6, "uncapped cap and ink")
    check(nodes(doc, "legend")[0].find(".//*[@stroke-dasharray='7,3,2,3']") is not None, "line legend")
    ws.call("undo", {}, [])
    check("#B31255" not in rpc("graph.render", graphId=gid)["svg"], "undo removes line edit")
    ws.call("redo", {}, [])
    check("#B31255" in rpc("graph.render", graphId=gid)["svg"], "redo restores line edit")
    ws = Workspace(root)
    saved = rpc("graph.export_svg", graphId=gid, writeToProject=False)["svg"]
    check("#B31255" in saved and "7,3,2,3" in saved, "disk reopen")
    check(len(nodes(edit(pointsOn=False, errorBars="none"), "point")) == 3, "hide one series markers")
    for key, value in (("lineWidth", 5), ("jitterWidth", -1), ("lineStyle", "invalid"),
                       ("lineColor", "url(#x)"), ("showMedian", 1), ("errorBars", "unknown")):
        try:
            edit(**{key: value})
        except ValueError:
            checks.append("rejected " + key)
        else:
            raise AssertionError(key)
    change(chartType="bar_only")
    check("#B31255" not in rpc("graph.export_svg", graphId=gid, writeToProject=False)["svg"], "no leak to bars")
    check(nodes(change(chartType=typ), "grouped-line")[0].get("stroke") == "#B31255", "restore line")
    change(chartType="before_after")
    check(len(nodes(ET.fromstring(rpc("graph.render", graphId=gid)["svg"]), "pair-line")) == 6,
          "match grouped replicates by row and subcolumn")
    tid, ids = table("column", "1\t2\n1.1\t2.6\n1.3\t2.1\n1.5\t2.3\n1.7\t3")
    for typ in ("bar_only", "bar_scatter"):
        gid, doc = render(typ, "bar", barOrientation="horizontal")
        check(nodes(doc, "bar")[0].get("fill") == "#FFFFFF", "white control")
        check(bool(nodes(doc, "point")) == (typ == "bar_scatter"), "raw observations")
    for typ, role in (("box_whisker", "box"), ("violin", "violin")):
        gid, doc = render(typ, role)
        prior = nodes(doc, role)[0].attrib
        doc = edit(showMean=True, showMedian=False, widthPct=39, fillOpacity=.35,
                   fillColor="#55AA88", borderColor="#111144", jitterMode="random", jitterWidth=10)
        shape = nodes(doc, role)[0]
        check(shape.get("fill") == "#55AA88" and shape.get("stroke") == "#111144", "distribution colors")
        check(float(shape.get("fill-opacity")) == .35 and shape.get("width" if role=="box" else "d") !=
              prior["width" if role=="box" else "d"], "distribution width and alpha")
        check(len(nodes(doc, "mean-marker")) == len(nodes(doc, "median")) == 1, "location markers")
        if role == "box":
            check(len([n for n in nodes(edit(whiskers="none"), "error-bars")[0] if n.tag.endswith("line")]) == 3, "one set of whiskers")
    typ = "before_after"
    gid, doc = render(typ, "pair-line")
    pair = nodes(edit(lineColor="#AA77BB", lineOpacity=.4, lineStyle="dotted"), "pair-line")[0]
    check(pair.get("stroke") == "#AA77BB" and float(pair.get("stroke-opacity")) == .4
          and pair.get("stroke-dasharray") == "2,2.5", "paired connector")
    typ = "scatter_mean"
    gid, doc = render(typ, "mean-line")
    check(len(nodes(edit(lineOn=False), "mean-line")) == 1, "scatter only")
    check(len(nodes(edit(errorBars="none"), "error-bars")[0]) == 3, "one mean error")
    tid, ids = table("contingency", "12\t5\n6\t13", rowLabels=["A","B"])
    for typ in ("contingency_bar", "grouped_bar_scatter"):
        gid, doc = render(typ, "bar", stackedPercent=True)
        check(len(nodes(doc, "bar"))==4 and not nodes(doc, "point"), "stacked percent")
    tid, ids = table("xy", "1\t2\n1\t2.4\n2\t3.5\n3\t4.5\n4\t6")
    typ = "xy_line_fit"
    gid, doc = render(typ, "point")
    check(len(nodes(doc, "error-bars")[0]) == 3, "repeated X")
    check(not nodes(edit(lineOn=False), "xy-line"), "no-fit scatter")
    aid = rpc("analysis.run", tableId=tid, test="linear_regression", params={})["analysis"]["analysisId"]
    gid, doc = render(typ, "xy-line", aid)
    check("Y =" in nodes(doc, "fit-summary")[0].text and nodes(doc, "ci-band"), "OLS annotation")
    doc = change(showFittedCurve=False)
    check(not nodes(doc, "xy-line") and not nodes(doc, "ci-band") and len(nodes(doc, "point"))==5,
          "hidden fit must not connect observations")
    doc = change(showFittedCurve=True, plotStyles={typ + "/" + ids[0]: dict(lineOn=False)})
    check(nodes(doc, "xy-line"), "hidden raw line does not hide fitted curve")
    check(len(types)==10, "complete type inventory")
    return dict(types=len(types), checks=len(checks))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(Path(tmp).resolve())))
