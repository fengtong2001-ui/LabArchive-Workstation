"""Build 59 palette regression. Only isolated synthetic data and private preferences."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime.prism_workspace import Workspace
from runtime.prism_svg import DARK_BG, ET, _wcag_contrast
from runtime.user_presets import save_custom_palette, save_graph_template, load_presets


def verify(root):
    os.environ["LABARCHIVE_USER_PRESETS_PATH"] = str(root / "presets.json")
    ws = Workspace(root)
    checks, ratios, types = [], [], set()

    def check(ok, label):
        if not ok:
            raise AssertionError(label)
        checks.append(label)

    def rpc(method, **p):
        return ws.call("prism." + method, p, [])

    def table(kind, rows, **options):
        t = rpc("table.create", kind=kind, **options)["table"]
        text = "\n".join("\t".join(map(str, row)) for row in rows)
        return rpc("table.paste", tableId=t["tableId"], mode="replace", hasHeaderRow=False, text=text)["table"]

    def roles(doc, role):
        return doc.findall(".//*[@data-role='%s']" % role)

    def update(**patch):
        return rpc("graph.update_style", graphId=gid, style=patch)

    def export(transparent=False):
        return rpc("graph.export_svg", graphId=gid, writeToProject=False, transparent=transparent)["svg"]

    def draw(palette, **patch):
        return ET.fromstring(update(palette=palette, **patch)["svg"])

    groups = [dict(name=x) for x in "ABCD"]
    col = table("column", [[i + j * .4 for j in range(4)] for i in range(1, 7)], groups=groups)
    grouped = table("grouped", [[i + j * .4 for j in range(8)] for i in range(1, 5)],
                    groups=[dict(g, subcolumns=["1", "2"]) for g in groups])
    counts = table("contingency", [[1, 3], [2, 7]], rowLabels=["A", "B"])
    xy = table("xy", [[x] + [1 + 8 / (1 + (k / x) ** 1.2) + delta for k in (1, 3, 8, 16)]
                      for x in [10 ** (-2 + i * .4) for i in range(13)] for delta in (-.25, .25)],
               xColumn=dict(name="X"), yColumns=groups)
    custom = ["#155488", "#992233", "#147459", "#672388"]
    _, pid = save_custom_palette(None, "Custom", custom)
    palettes = rpc("workspace")["capabilities"]["palettes"]
    cases = [(grouped, "grouped_line", "grouped-line", None),
             (col, "scatter_mean", "mean-line", None), (col, "before_after", "pair-line", None),
             (col, "box_whisker", "box", None), (col, "violin", "violin", None)]
    for test in (None, "linear_regression", "four_pl"):
        analysis = rpc("analysis.run", tableId=xy["tableId"], test=test, params={})["analysis"] if test else None
        cases.append((xy, "xy_line_fit", "xy-line", analysis))
    for t, typ, role, analysis in cases:
        types.add(typ)
        ids = list(dict.fromkeys(c[2] for c in t["columns"]))[int(t is xy):]
        result = rpc("graph.render", tableId=t["tableId"], analysisId=analysis and analysis["analysisId"],
                     style=dict(chartType=typ))
        gid = result["graph"]["graphId"]
        key = typ + "/" + ids[0]
        dist = role in ("box", "violin")
        initial = deepcopy(ws.state["analyses"])
        old = update(seriesOverrides={ids[0]: dict(fillColor="#AB0042", lineColor="#AB0042", pointSize=5)},
                     plotStyles={key: dict(errorBarColor="#AB0042", pointFillColor="#AB0042",
                                           borderColor="#AB0042", pointBorderColor="#AB0042", lineWidth=3)})
        prior = deepcopy(old["graph"]["style"])
        check("#AB0042" in old["svg"], typ + " custom")
        changed = update(palette="science")
        style = changed["graph"]["style"]
        check("#AB0042" not in json.dumps(style) and "#AB0042" not in changed["svg"] and
              style["seriesOverrides"][ids[0]]["pointSize"] == 5 and style["plotStyles"][key]["lineWidth"] == 3,
              typ + " clear colors only")
        ws.call("undo", {}, [])
        check(rpc("graph.render", graphId=gid)["graph"]["style"] == prior and export() == old["svg"],
              typ + " undo exact scene")
        for palette in ("nature", "science", "lancet", "nejm", "cell", "okabe_ito", pid):
            colors = palettes[palette]["colors"][:4]
            doc = draw(palette)
            marks, pts = roles(doc, role), roles(doc, "point")
            label = typ + " " + palette
            check([n.get("fill" if dist else "stroke") for n in marks[:3]] == colors[:3], label + " geometry")
            check({n.get("fill") for n in pts} == set(colors), label + " points")
            legend = roles(doc, "legend")[0]
            check(all(c in ET.tostring(legend, encoding="unicode") for c in colors), label + " legend")
            if dist:
                check(all(float(n.get("fill-opacity")) < .5 and n.get("stroke") != n.get("fill")
                          for n in marks), label + " outline")
                check([(n.get("stroke"), n.get("fill")) for n in marks] ==
                      [(n.get("stroke"), n.get("fill")) for n in legend if n.tag.endswith("rect")], label + " keys")
            if role != "pair-line":
                expected = {n.get("stroke") for n in marks}
                check({n.get("stroke") for n in roles(doc, "error-bars")[0] if n.tag.endswith("line")} == expected,
                      label + " errors")
            if analysis:
                bands = roles(doc, "ci-band")
                check([n.get("fill") for n in bands] == colors and all(float(n.get("fill-opacity")) == .14
                      for n in bands), label + " real fitted bands")
                check([n.get("fill") for n in roles(doc, "fit-summary-dot")] == colors, label + " fit key")
            elif t is xy:
                check(not roles(doc, "ci-band"), "no invented interval")
        for palette in ("journal_bw_print", "sci_bw", "grayscale"):
            doc = draw(palette)
            marks = roles(doc, role)
            if dist:
                check({n.get("stroke") for n in marks} == {"#000000"} and
                      len({n.get("fill") for n in marks}) == 4 and
                      {n.get("fill") for n in roles(doc, "point")} == {"#FFFFFF", "#000000"}, typ + " print layers")
            else:
                lines = {n.get("data-series-id"): n for n in marks}
                for i, sid in enumerate(ids):
                    sample = roles(doc, "legend")[0].find("./*[@data-series-id='%s']" % sid)
                    line, marker = sample
                    point = next(n for n in roles(doc, "point") if sid in (n.get("data-series-id"), n.get("data-group-id")))
                    dash = [None, "5,3", "7,3,2,3", "2,2.5"][i]
                    check(lines[sid].get("stroke-dasharray") == line.get("stroke-dasharray") == dash and
                          lines[sid].get("stroke") == line.get("stroke") == point.get("stroke"), typ + " dash key")
                    check(point.tag == marker.tag and point.tag.endswith(["circle", "rect", "polygon", "polygon"][i])
                          and point.get("fill") == marker.get("fill") and (marker.get("fill") == "#FFFFFF") == bool(i % 2)
                          and (i < 2 or len(marker.get("points").split()) == i + 1), typ + " marker")
        update(plotStyles={key: dict(lineStyle="dotted")})
        doc = draw("nature")
        if not dist:
            check(roles(doc, role)[0].get("stroke-dasharray") == "2,2.5" and
                  roles(doc, "legend")[0][2][0].get("stroke-dasharray") is None, typ + " manual only")
        for palette in ("nature", "journal_bw_print", "lancet"):
            doc = draw(palette, previewTheme="dark_preview")
            anchors = roles(doc, role) + list(roles(doc, "error-bars")[0]) + list(roles(doc, "legend")[0].iter())
            for n in anchors + roles(doc, "point"):
                color = n.get("stroke")
                if color and color != "none" and color != DARK_BG:
                    ratios.append(_wcag_contrast(color, DARK_BG))
            check(min(ratios) >= 3, typ + " dark ink")
            paper = export()
            clear = export(True)
            check(DARK_BG not in paper + clear and 'fill="white"' not in clear and
                  roles(ET.fromstring(clear), role)[0].attrib == roles(ET.fromstring(paper), role)[0].attrib,
                  typ + " paper/transparent")
        check(ws.state["analyses"] == initial, typ + " analyses unchanged")
    for t, typ in [(col, "bar_only"), (col, "bar_scatter"), (grouped, "grouped_bar_scatter"), (counts, "contingency_bar")]:
        types.add(typ)
        gid = rpc("graph.render", tableId=t["tableId"], style=dict(chartType=typ))["graph"]["graphId"]
        check("url(#pat-" in update(palette="journal_bw_print")["svg"], typ + " hatch")
    gid = ws.state["graphs"][0]["graphId"]
    for palette, extra in [(pid, {}), ("local", dict(localColors=custom))]:
        graph = update(palette=palette, **extra)["graph"]
        _, template = save_graph_template("Saved", graph["style"])
        snapshot = next(x for x in load_presets()["graphTemplates"] if x["id"] == template)["style"]
        check("plotStyles" not in snapshot and "seriesOverrides" not in snapshot, "no group bindings")
        update(palette="science")
        update(**snapshot)
        ws = Workspace(root)
        check([n.get("stroke") for n in roles(ET.fromstring(export()), "grouped-line")] == custom, "template reopen")
    raw = json.loads(ws.path.read_text())
    style = raw["graphs"][0]["style"]
    style.pop("localColors")
    style.update(palette="cell", seriesOverrides={ids[0]: dict(pointSize=3)})
    style.pop("plotStyles")
    ws.path.write_text(json.dumps(raw))
    ws = Workspace(root)
    check("#0F6270" in export(), "legacy graph")
    for colors in ([], ["bad"], ["#FFFFFF"] * 13):
        try:
            update(palette="local", localColors=colors)
        except ValueError:
            check("#0F6270" in export(), "reject invalid palette atomically")
        else:
            raise AssertionError("unsafe local palette")
    return dict(checks=len(checks), types=len(types), variants=len(cases), darkSamples=len(ratios),
                minDarkContrast=round(min(ratios), 3))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(Path(tmp).resolve())))
