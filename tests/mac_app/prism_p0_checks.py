"""Synthetic, headless Prism regression checks. No app bundle or clipboard."""
import base64
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from runtime.authoritative_stats import tukey, range_probabilities, np, stats, multipletests
from runtime.prism_svg import ET
from runtime.export_assets import svg_to_vector_pdf, save_export_asset
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.prism_workspace import Workspace
from runtime.prism_stats_ext import stars


def role(doc, name):
    return doc.findall(".//*[@data-role='%s']" % name)


def attr(node, name):
    return float(node.get(name))


class Prism(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.ws = Workspace(self.root)

    def call(self, method, **kwargs):
        return self.ws.call("prism."+method, kwargs, [])

    def table(self, text, kind="column", **kwargs):
        self.tid = self.call("table.create", kind=kind, **kwargs)["table"]["tableId"]
        table = self.call("table.paste", tableId=self.tid, mode="replace", text=text)["table"]
        self.ids = list(dict.fromkeys(c[2] for c in table["columns"]))
        return table

    def analysis(self, test, **params):
        return self.call("analysis.run", tableId=self.tid, test=test, params=params)["analysis"]

    def graph(self, analysis=None, **style):
        result = self.call("graph.render", tableId=self.tid, widthMm=147,
                           analysisId=analysis and analysis["analysisId"], style=style)
        self.result = result
        self.assertIn('xmlns="http://www.w3.org/2000/svg"', result["svg"])
        return ET.fromstring(result["svg"])

    def test_lines_and_xy(self):
        self.table("0\t2\n1\t4\n10\t9\n100\t22", "xy")
        a = self.analysis("linear_regression", forceOrigin=True)
        self.assertEqual(a["curveFit"]["equation"], "Y = slope × X")
        doc = self.graph(a, xAxis=dict(logScale=True),palette="sci_bw")
        self.assertEqual([x.text for x in role(doc,"x-tick")],["1","10","100"])
        self.assertEqual(len(role(doc,"point")),3)
        self.assertIn("跳过",self.result["warning"])
        self.assertNotEqual(role(doc,"point")[0].get("fill"),"#FFFFFF")
        ov = dict(fillColor="#FFFFFF",lineColor="#FFFFFF",lineWidth=3,lineStyle="dashed")
        doc = self.graph(a,seriesOverrides={self.ids[1]:ov})
        line = role(doc,"xy-line")[0]
        self.assertNotEqual(line.get("stroke"),"#FFFFFF")
        self.assertEqual(attr(line,"stroke-width"),3)
        self.assertEqual(line.get("stroke-dasharray"),"5,3")
        self.assertNotEqual(role(doc,"point")[0].get("stroke"),"#FFFFFF")
        self.table("1\t2\t3\n2\t3\t4")
        doc = self.graph(chartType="before_after",seriesOverrides={
            self.ids[0]:dict(borderColor="#456789",borderStyle="dotted",borderWidth=3),
            self.ids[1]:dict(visible=False)})
        self.assertEqual(len(role(doc,"group-label")),2)
        self.assertEqual(len(role(doc,"point")),4)
        self.assertNotIn("B",list(role(doc,"legend")[0].itertext()))
        line = role(doc,"pair-line")[0]
        self.assertEqual((line.get("stroke"),attr(line,"stroke-width"),line.get("stroke-dasharray")),
                         ("#456789",3,"2,2.5"))
        self.assertNotEqual(role(self.graph(chartType="scatter_mean"),"point")[0].get("fill"),"#FFFFFF")

    def test_negative_and_control(self):
        self.table("1\t-9\t6\n2\t-8\t7\n3\t-7\t8")
        a = self.analysis("one_way_anova")
        doc = self.graph(a,sigLayout="above_bar")
        self.assertIn("非对照",self.result["warning"])
        self.assertEqual(len(role(doc,"sig-star")),2)
        self.assertEqual(len(role(doc,"bar-baseline")),1)
        bars = role(doc,"bar")
        errors = list(role(doc,"error-bars")[0])
        self.assertEqual(len(errors),6)
        end = attr(bars[1],"y")+attr(bars[1],"height")
        self.assertAlmostEqual(attr(errors[2],"y2"),end)
        cap = attr(errors[3],"y1")
        self.assertGreater(cap,end)
        star = next(e for e in role(doc,"sig-star") if e.get("data-group-index")=="1")
        self.assertTrue(cap < attr(star,"y") < attr(role(doc,"group-label")[1],"y"))
        doc = self.graph(a,sigLayout="above_bar",sigAboveBarScope="all")
        self.assertEqual(len(role(doc,"sig-star")),3)

    def test_breaks(self):
        self.table("1\t10\n5\t11\n9\t12\n12\t13")
        axis = dict(breakEnabled=True,breakFrom=3,breakTo=7)
        for typ in ("bar_only","box_whisker","violin"):
            doc = self.graph(chartType=typ,yAxis=axis)
            self.assertIn("断轴区间",self.result["warning"])
            self.assertEqual(len(doc.find(".//{*}clipPath")),2)
            for layer in ("series-bars","points","error-bars"):
                self.assertTrue(role(doc,layer)[0].get("clip-path").startswith("url(#"))
            if typ=="bar_only":
                slash = role(doc,"bar-breaks")[0][0]
                self.assertAlmostEqual(attr(slash,"x2")-attr(slash,"x1"),attr(role(doc,"bar")[0],"width")*.96)
        doc = self.graph(yAxis=axis,barOrientation="horizontal")
        self.assertEqual(len(doc.find(".//{*}clipPath")),2)

    def test_log(self):
        self.table("1\t20\n1\t21\n90\t22")
        doc = self.graph(yAxis=dict(scale="log10",breakEnabled=True,breakFrom=2,breakTo=5),
                         barBaseline=5,errorBarDirection="both")
        self.assertIn("下端帽",self.result["warning"])
        self.assertIn("断轴",self.result["warning"])
        self.assertNotIn("线性",self.result["warning"])
        self.assertEqual(len(role(doc,"error-bars")[0]),5)
        b = role(doc,"bar")[0]
        self.assertAlmostEqual(attr(b,"height")+attr(b,"y"),attr(role(doc,"bar-baseline")[0],"y1"))

    def test_dimensions(self):
        self.table("1\t3\n2\t4",groups=[dict(name="很长的组名"*4),dict(name="B")])
        heights = []
        for angle in (0,45,90):
            doc = self.graph(legendPosition="inside", xAxis=dict(labelAngle=angle))
            heights.append(float(doc.get("viewBox").split()[-1]))
            self.assertGreater(attr(role(doc,"legend")[0][0],"width"),240)
        self.assertTrue(heights[0]+150<heights[1]<heights[2]<=heights[0]+260)
        dup = self.call("graph.update_style",graphId=self.result["graph"]["graphId"],action="duplicate")
        self.assertEqual(dup["widthMm"],147)
        self.assertAlmostEqual(dup["heightMm"],self.result["heightMm"])
        self.assertEqual(ET.fromstring(dup["svg"]).get("width"),"147mm")

    def test_numbers(self):
        t = self.table("1E+3\t-.2e-2\n.5e0\t1.2e+1")
        self.assertEqual(t["validCount"],4)
        self.assertEqual(t["layout"]["cells"][self.ids[1]]["1"]["value"],-.002)
        def write(value):
            return self.call("table.edit",tableId=self.tid,edits=[
                dict(columnId=self.ids[0],row=1,value=value,valueType="number")])
        self.assertEqual(write("+2.01e-3")["table"]["layout"]["cells"][self.ids[0]]["1"]["value"],.00201)
        before = self.ws.path.read_bytes()
        for bad in ["NaN","-Infinity","+INF","1e400","1e-900"]:
            with self.assertRaisesRegex(ValueError,"invalid_number"):
                self.call("table.paste",tableId=self.tid,text="1\t"+bad)
            with self.assertRaisesRegex(ValueError,"invalid_number"):
                write(bad)
        with self.assertRaises(ValueError):
            write(float("nan"))
        self.assertEqual(before,self.ws.path.read_bytes())

    def test_grouped(self):
        self.table("1\t3\t5\t7\t9\t11\n3\t5\t9\t11\t12\t14","grouped")
        self.call("table.structure",tableId=self.tid,op="rename_row",payload=dict(rowIndex=1,label="Day 1"))
        undone = self.ws.call("undo",{},[])
        self.assertEqual(undone["undoneAction"],"rename_row")
        self.assertEqual(undone["focus"],dict(group="table",id=self.tid))
        self.assertEqual(self.ws.call("redo",{},[])["redoneAction"],"rename_row")
        self.assertEqual(Workspace(self.root).state["tables"][0]["rowLabels"]["1"],"Day 1")
        with self.assertRaisesRegex(ValueError,"双因素"):
            self.analysis("one_way_anova")
        a = self.analysis("two_way_anova",comparisonScope="both",multipleComparison="bonferroni")
        c = a["comparisons"]
        self.assertEqual(len(set(x["comparisonId"] for x in c)),9)
        self.assertEqual(c[0]["rowLabel"],"Day 1")
        self.assertAlmostEqual(c[0]["stat"],-4/np.sqrt(2))
        self.assertAlmostEqual(c[-3]["stat"],-5)
        self.assertEqual(c[-1]["scope"],"main_effect")
        self.graph(a,showNs=True,seriesOverrides={"row:1":dict(visible=False)})
        self.assertEqual(self.result["bracketCount"],6)
        np.testing.assert_allclose([x["adjustedPValue"] for x in c[:3]],
                                   multipletests([x["rawPValue"] for x in c[:3]],method="bonferroni")[1])
        doc = self.graph(seriesOverrides={self.ids[0]:dict(fillColor="#ABCDEF"),
                                         "row:2":dict(fillColor="#123456")})
        self.assertEqual([x.get("fill") for x in role(doc,"bar")][::3],["#ABCDEF","#123456"])
        doc = self.graph(seriesOverrides={"row:1":dict(visible=False)})
        self.assertEqual(len(role(doc,"bar")),3)
        self.assertNotIn("Day 1",list(role(doc,"legend")[0].itertext()))

    def test_alpha_and_binding(self):
        self.assertEqual(stars(.05,.05),"ns")
        self.assertEqual(stars(.07,.1),"*")
        self.table("1\t4\n2\t5\n3\t6")
        a = self.analysis("ttest_independent",equalVariance=False,alpha=.01)
        self.assertEqual(a["engineProvenance"]["method"],"ttest_welch")
        self.assertEqual(a["comparisons"][0]["method"],"ttest_welch")
        self.assertEqual(a["headline"]["tone"],"ns")
        self.assertEqual(a["comparisons"][0]["stars"],"ns")
        self.assertFalse(a["comparisons"][0]["reject"])
        aid = a["analysisId"]
        self.call("analysis.select_for_paper",analysisId=aid)
        self.assertEqual(self.ws.state["paperBinding"]["stars"],"ns")
        self.call("analysis.run",analysisId=aid,action="delete")
        self.assertIsNone(Workspace(self.root).state["paperBinding"]["analysisId"])
        self.assertEqual(self.ws.call("undo",{},[])["paperBinding"]["analysisId"],aid)
        self.table("1\t1\n2\t2\n3\t3")
        with self.assertRaisesRegex(ValueError,"差值全为零"):
            self.analysis("wilcoxon")

    def test_pdf_and_routes(self):
        app = MacRuntime()
        app.project_root,app.project_id = self.root,"isolated"
        routes = re.findall(r'"(prism\.[a-z_.]+)": lambda: self.prism_call',(Path(__file__).resolve().parents[2]/"runtime/mac_bridge.py").read_text())
        contract = Path(__file__).resolve().parents[2]/"docs/workstation/ui/v2.8-prism/rpc-contract.json"
        self.assertEqual(set(routes),{m["method"] for m in json.loads(contract.read_text())["methods"]})
        self.assertEqual(len(routes),15)
        p = dict(projectId="isolated",format="pdf",svg='<svg viewBox="0 0 50 50"><rect width="5" height="6"/></svg>')
        for patch in ({},{"pdfBase64":""},{"pdfBase64":"!!!"},{"dataBase64":""},{"pdfBase64":"YWJj"}):
            with self.assertRaisesRegex(RuntimeErrorResponse,"PDF 导出失败") as exc:
                app.dispatch("export.save_asset",{**p,**patch})
            self.assertEqual(exc.exception.payload["reason"],"pdf_export_failed")
        with self.assertRaisesRegex(ValueError,"pdf_export_failed"):
            save_export_asset(self.root,"pdf","empty",svg_text=p["svg"])
        self.assertFalse(list(self.root.rglob("*.pdf")))
        blob = svg_to_vector_pdf(p["svg"])
        for key in ("pdfBase64","dataBase64"):
            result = app.dispatch("export.save_asset",{**p,key:base64.b64encode(blob).decode()})
            self.assertEqual((self.root/result["savedPath"]).read_bytes(),blob)

    def test_tukey(self):
        samples = np.random.default_rng(42).normal(size=(8,50))
        self.table("\n".join("\t".join(map(str,row)) for row in samples.T))
        started = time.perf_counter()
        self.analysis("one_way_anova",multipleComparison="tukey")
        cold = (time.perf_counter()-started)*1000
        times = []
        for i in range(9):
            samples[0,0] += .031
            start = time.perf_counter()
            res = self.call("table.edit",tableId=self.tid,edits=[
                dict(columnId=self.ids[0],row=1,value=float(samples[0,0]))])
            times.append((time.perf_counter()-start)*1000)
        pairs = res["updatedAnalyses"][0]["comparisons"]
        self.assertEqual(len(pairs),28)
        actual = np.array([c["adjustedPValue"] for c in pairs])
        sf = stats.studentized_range.sf([c["stat"] for c in pairs],8,392)
        expected = stats.tukey_hsd(*samples).pvalue[np.triu_indices(8,1)]
        diff = max(np.max(abs(actual-sf)),np.max(abs(actual-expected)))
        print("8x50 cold %.2f ms, edits %s ms, median %.2f ms, max diff %.3g" %
              (cold,np.round(times,2).tolist(),np.median(times),diff))
        self.assertLess(diff,1e-12)
        self.assertLess(np.median(times),30)
        probes = np.r_[np.linspace(.0001,12,361),np.linspace(1.9,2.25,80),
                       np.random.default_rng(3).uniform(0,12,200),6.233,15.]
        error = abs(range_probabilities(probes,8,392)-stats.studentized_range.sf(probes,8,392))
        print("%d SF probes, max diff %.3g" % (len(probes),error.max()))
        self.assertLess(error.max(),1e-12)
        other = ((1,3,5),(2,4,6,9),(4,5,6))
        np.testing.assert_allclose(tukey(other),stats.tukey_hsd(*other).pvalue,atol=1e-12,rtol=0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
