"""Synthetic, headless Prism 0.6.2 backend checks. No host launch or user project."""
from itertools import combinations
from pathlib import Path
import re
import tempfile
import unittest
from runtime.prism_svg import ET
from runtime.authoritative_stats import np, stats, ols, anova_lm, multipletests, anova_oneway
from runtime.prism_workspace import Workspace


def role(doc, name):
    return doc.findall(".//*[@data-role='%s']" % name)


class Backend(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.ws=Workspace(self.root)

    def call(self, route, **params):
        return self.ws.call("prism."+route,params,[])

    def table(self, rows, kind="column", **opts):
        t=self.call("table.create",kind=kind,**opts)["table"]
        self.tid=t["tableId"]
        text="\n".join("\t".join("" if v is None else str(v) for v in row) for row in rows)
        t=self.call("table.paste",tableId=self.tid,mode="replace",text=text)["table"]
        self.ids=list(dict.fromkeys(c[2] for c in t["columns"]))
        return t

    def run_test(self, test, **params):
        return self.call("analysis.run",tableId=self.tid,test=test,params=params)["analysis"]

    def draw(self, a=None, **style):
        self.result=self.call("graph.render",tableId=self.tid,analysisId=a and a["analysisId"],style=style)
        return ET.fromstring(self.result["svg"])

    def structure(self, op, **payload):
        return self.call("table.structure",tableId=self.tid,op=op,payload=payload)["table"]

    def test_counts(self):
        x=[[1,8],[6,2]]
        self.table(x,"contingency",rowLabels=["病例","对照"])
        for side in ("less","greater","two-sided"):
            a=self.run_test("contingency_test",alternative=side)
            v=a["values"]
            self.assertEqual(v["method"],"fisher")
            self.assertAlmostEqual(v["pValue"],stats.fisher_exact(x,alternative=side).pvalue)
            odds=stats.contingency.odds_ratio(x)
            np.testing.assert_allclose([v["oddsRatio"],v["ci95Low"],v["ci95High"]],
                                       [odds.statistic,*odds.confidence_interval()])
            self.assertIn("Fisher",a["notices"][0])
        for yates in (False,True):
            a=self.run_test("contingency_test",method="chi2",yates=yates)
            ref=stats.chi2_contingency(x,correction=yates)
            np.testing.assert_allclose([a["values"][key] for key in ("chi2","pValue","df","minExpected")],
                                       [*ref[:3],ref.expected_freq.min()])
        doc=self.draw(a,stackedPercent=True)
        bars=role(doc,"bar")
        self.assertEqual(len(bars),4)
        self.assertEqual([z.text for z in role(doc,"group-label")],["病例","对照"])
        for i in range(2):
            self.assertAlmostEqual(sum(float(z.get("data-value")) for z in bars[i::2]),100)
            self.assertEqual(bars[i].get("x"),bars[i+2].get("x"))
        self.assertIn("P=",role(doc,"test-summary")[0].text)
        self.assertIn(a["headline"]["stars"],role(doc,"test-summary")[0].text)
        for value in (-1,1.5,"abc"):
            with self.assertRaisesRegex(ValueError,"非负整数"):
                self.call("table.edit",tableId=self.tid,edits=[dict(row=1,columnId=self.ids[0],value=value)])
        self.structure("rename_group",groupId=self.ids[0],name="阳性")
        self.structure("rename_row",rowIndex=1,label="处理")
        self.structure("insert_row",row=1)
        self.assertEqual(self.structure("remove_row",row=1)["rowLabels"]["1"],"处理")
        gid=self.structure("add_group",name="新增")["columns"][-1][0]
        self.structure("remove_group",groupId=gid)
        self.assertEqual(self.structure("reorder_groups",groupIds=self.ids[::-1])["columns"][1][1],"阳性")
        x=[[10,19,7],[12,23,11],[9,5,31]]
        self.table(x,"contingency")
        a=self.run_test("contingency_test")
        v=a["values"]
        np.testing.assert_allclose([v["chi2"],v["pValue"],v["df"],v["cramerV"]],
                                   [*stats.chi2_contingency(x)[:3],stats.contingency.association(np.array(x))])
        self.assertEqual(len(role(self.draw(a),"bar")),9)

    def test_stale_and_reopen(self):
        self.table([[1,8],[6,2]],"contingency")
        a=self.run_test("contingency_test")
        self.draw(a)
        gid=self.result["graph"]["graphId"]
        self.call("analysis.select_for_paper",analysisId=a["analysisId"])
        self.assertIsNotNone(self.ws.paper())
        self.call("table.edit",tableId=self.tid,edits=[dict(row=1,columnId=self.ids[0],value=None)])
        self.ws=Workspace(self.root)
        self.assertIsNone(self.ws.paper())
        self.assertEqual(self.ws.state["analyses"][0]["values"],{})
        self.call("table.edit",tableId=self.tid,edits=[dict(row=1,columnId=self.ids[0],value=3)])
        self.ws=Workspace(self.root)
        self.assertAlmostEqual(self.ws.paper()["values"]["pValue"],stats.fisher_exact([[3,8],[6,2]]).pvalue)
        doc=ET.fromstring(self.call("graph.render",graphId=gid)["svg"])
        self.assertTrue(role(doc,"test-summary"))

    def test_assumptions_welch(self):
        xs=[[1,2,4,6,8],[9,13,20,23,27],[21,23,27,28,31]]
        self.table(zip(*xs))
        for test in ("one_way_anova","welch_anova","kruskal_wallis","ttest_independent","ttest_welch"):
            subset=xs[:2] if test.startswith("ttest") else xs
            checks=self.run_test(test,selectedGroups=self.ids[:len(subset)])["assumptions"]
            self.assertAlmostEqual(checks["levene"]["pValue"],stats.levene(*subset,center="median").pvalue)
            self.assertTrue(checks["recommendation"])
            for x,row in zip(subset,checks["normality"]):
                self.assertAlmostEqual(row["pValue"],stats.shapiro(x).pvalue)
        ref=anova_oneway(xs,use_var="unequal",welch_correction=True)
        for method in ("holm","bonferroni","sidak"):
            a=self.run_test("welch_anova",multipleComparison=method)
            v=a["values"]
            np.testing.assert_allclose([v["F"],v["pValue"],v["dfBetween"],v["dfWithin"]],
                                       [ref.statistic,ref.pvalue,*ref.df])
            raw=[stats.ttest_ind(x,y,equal_var=False).pvalue for x,y in combinations(xs,2)]
            np.testing.assert_allclose([r["adjustedPValue"] for r in a["comparisons"]],multipletests(raw,method=method)[1])
            self.draw(a,showNs=True)
            self.assertEqual(self.result["bracketCount"],3)
        self.table([[1,2],[2,3],[None,7]])
        rows=self.run_test("shapiro_wilk")["summaryTable"]
        self.assertIn("不足",rows[0]["notice"])
        self.assertAlmostEqual(rows[1]["pValue"],stats.shapiro([2,3,7]).pvalue)

    def test_direction_and_pairs(self):
        x,y=[1,2,4,6,8],[3,5,9,13,17]
        self.table(zip(x,y))
        for side in ("less","greater","two-sided"):
            for test,fn,params in (("ttest_independent",stats.ttest_ind,{}),("ttest_welch",stats.ttest_ind,dict(equal_var=False)),
                                   ("ttest_paired",stats.ttest_rel,{}),("wilcoxon",stats.wilcoxon,{}),
                                   ("mann_whitney",stats.mannwhitneyu,dict(method="exact"))):
                a=self.run_test(test,alternative=side)
                self.assertAlmostEqual(a["values"]["pValue"],fn(x,y,alternative=side,**params).pvalue)
                self.assertIn("双侧" if side=="two-sided" else "单侧",a["headline"]["summary"])
        for kind in ("column","xy"):
            self.table([[1,3],[None,6],[2,5],[8,None],[4,9]],kind)
            for test,fn in (("ttest_paired",stats.ttest_rel),("wilcoxon",stats.wilcoxon)):
                a=self.run_test(test)
                self.assertEqual(a["values"]["skippedPairs"],2)
                self.assertIn("2",a["notices"][0])
                self.assertAlmostEqual(a["values"]["pValue"],fn(x[:3],y[:3]).pvalue)
        self.table([[1,2],[3,None]])
        with self.assertRaisesRegex(ValueError,"至少需要 2 对"):
            self.run_test("ttest_paired")

    def test_balanced_sum_contrasts(self):
        self.table([[1,3,5,7],[3,5,9,11]],"grouped")
        a=self.run_test("two_way_anova",comparisonScope="both")
        params=a["engineProvenance"]["parameters"]
        self.assertEqual(params["formula"],"y ~ C(row, Sum) * C(col, Sum)")
        self.assertEqual((params["typ"],params["factorA"],params["factorB"]),(3,"col","row"))
        for key,expected in dict(ssB=18,FB=9,ssA=50,FA=25,ssAB=2,FAB=1,
                                 ssError=8,dfError=4,msError=2).items():
            self.assertAlmostEqual(a["values"][key],expected,msg=key)
        comparisons=a["comparisons"]
        self.assertEqual([c["df"] for c in comparisons],[4,4,4])
        np.testing.assert_allclose([c["difference"] for c in comparisons],[-4,-6,-5])
        np.testing.assert_allclose([c["stat"] for c in comparisons],[-4/np.sqrt(2),-6/np.sqrt(2),-5])

    def test_unbalanced(self):
        cells=[[1,2,4],[6,7,10,11],[3,5],[11,13,14,15,19]]
        groups=[dict(name=g,subcolumns=list("12345")) for g in "AB"]
        self.table([sum([c+[None]*(5-len(c)) for c in cells[i:i+2]],[]) for i in (0,2)],"grouped",groups=groups)
        data=dict(y=sum(cells,[]),row=np.repeat(["1","1","2","2"],list(map(len,cells))),
                  col=np.repeat(["A","B","A","B"],list(map(len,cells))))
        model=ols("y ~ C(row, Sum) * C(col, Sum)",data=data).fit()
        ref=anova_lm(model,typ=3)
        a=self.run_test("two_way_anova",comparisonScope="both")
        for key,name in zip(["A","B","AB"],["C(col, Sum)","C(row, Sum)","C(row, Sum):C(col, Sum)"]):
            self.assertAlmostEqual(a["values"]["ss"+key],ref.loc[name,"sum_sq"])
            self.assertAlmostEqual(a["values"]["F"+key],ref.loc[name,"F"])
            self.assertAlmostEqual(a["values"]["pValue"+key],ref.loc[name,"PR(>F)"])
        self.assertEqual(a["values"]["dfError"],10)
        self.assertAlmostEqual(a["values"]["msError"],model.mse_resid)
        # Sum coding, A minus B at rows 1 and 2, then equal-weight marginal contrast.
        direct=model.t_test([[0,0,2,2],[0,0,2,-2],[0,0,2,0]])
        comparisons=a["comparisons"]
        self.assertEqual([c["rowIndex"] for c in comparisons],[1,2,None])
        self.assertEqual([c["df"] for c in comparisons],[model.df_resid]*3)
        for key,expected in (("difference",direct.effect),("stat",direct.tvalue),("rawPValue",direct.pvalue)):
            np.testing.assert_allclose([c[key] for c in comparisons],np.ravel(expected))
        self.assertEqual([r["n"] for r in a["assumptions"]["normality"]],[3,2,4,5])
        self.draw(a,showNs=True)
        self.assertEqual(self.result["bracketCount"],3)
        self.table([[1,None,2,None],[3,None,4,None]],"grouped")
        with self.assertRaisesRegex(ValueError,"自由度"):
            self.run_test("two_way_anova")

    def test_curve(self):
        for sign in (1,-1):
            x=np.geomspace(.02,500,18)
            y=2+9/(1+(5/x)**(sign*1.3))+.07*np.sin(np.arange(len(x)))
            self.table([(0,3),*zip(x,y)],"xy")
            a=self.run_test("four_pl",constraints=dict(bottomMin=1,bottomMax=3,topMin=10,topMax=12,
                                                       hillMin=-2 if sign<0 else .2,hillMax=-.2 if sign<0 else 2))
            f=a["curveFit"]
            self.assertTrue(a["notices"])
            self.assertAlmostEqual(f["ic50"],5,delta=.25)
            self.assertGreater(f["rSquared"],.99)
            self.assertGreater(f["syx"],0)
            self.assertEqual(f["df"],14)
            self.assertGreater(a["values"]["HillSlope"]*sign,0)
            for key in ("Top","Bottom","HillSlope","IC50","logIC50"):
                r=f["parameterStats"][key]
                self.assertGreater(r["se"],0)
                self.assertAlmostEqual(r["ci95High"]-r["ci95Low"],2*stats.t.ppf(.975,14)*r["se"])
            self.assertEqual(len(f["ciBand"]),151)
            self.assertTrue(all(z["yLow"]<z["y"]<z["yHigh"] for z in f["ciBand"]))
            doc=self.draw(a,legendPosition="top")
            self.assertTrue(role(doc,"ci-band")[0].tag.endswith("path"))
            self.assertIn("IC50",role(doc,"fit-summary")[0].text)
            doc=self.draw(a,showCiBand=False,showFitSummary=False)
            self.assertFalse(role(doc,"ci-band")+role(doc,"fit-summary"))

    def test_summary(self):
        xs=[[1,2,3],[5,6,8,9],[12,13,15,19,23]]
        self.table([list(map(np.mean,xs)),[np.std(x,ddof=1) for x in xs],list(map(len,xs))],entryFormat="mean_sd_n")
        for test,equal in (("ttest_independent",True),("ttest_welch",False)):
            a=self.run_test(test,selectedGroups=self.ids[:2])
            self.assertAlmostEqual(a["values"]["pValue"],stats.ttest_ind(*xs[:2],equal_var=equal).pvalue)
        a=self.run_test("one_way_anova",multipleComparison="tukey")
        np.testing.assert_allclose([a["values"]["F"],a["values"]["pValue"]],stats.f_oneway(*xs))
        np.testing.assert_allclose([c["adjustedPValue"] for c in a["comparisons"]],
                                   stats.tukey_hsd(*xs).pvalue[np.triu_indices(3,1)])
        for mode in ("sd","sem","ci95"):
            doc=self.draw(a,errorBars=mode,errorBarDirection="both",showNs=True)
            self.assertEqual(self.result["bracketCount"],3)
            self.assertTrue(self.result["notices"])
            self.assertFalse(role(doc,"point"))
            self.assertEqual(len(role(doc,"error-bars")[0]),9)
        t=self.structure("reorder_groups",fromIndex=0,toIndex=2)
        self.assertEqual(t["columns"][-1][0],self.ids[0])
        undo=self.ws.call("undo",{},[])
        self.assertEqual(undo["undoneAction"],"reorder_groups")
        self.assertEqual(undo["workspace"]["tables"][0]["columns"][0][0],self.ids[0])
        self.assertEqual(self.ws.call("redo",{},[])["redoneAction"],"reorder_groups")
        self.ws=Workspace(self.root)
        t=self.ws.state["tables"][0]
        self.assertEqual(t["entryFormat"],"mean_sd_n")
        self.assertEqual(t["columns"][-1][0],self.ids[0])
        self.assertEqual(self.ws.state["analyses"][-1]["status"],"ok")
        self.structure("reorder_groups",groupIds=self.ids)
        self.call("table.edit",tableId=self.tid,edits=[dict(row=1,columnId=self.ids[0],value=7)])
        self.assertEqual(Workspace(self.root).state["analyses"][0]["groupSummaries"][0]["mean"],7)

    def test_sheet_and_swift(self):
        self.table([[2,3],[4,5],[5,6]])
        self.draw(fontFamily="Times New Roman",plotHeight=220)
        self.draw(plotHeight=450,plotWidth=740)
        graphs=self.ws.state["graphs"]
        self.assertNotEqual(graphs[0]["style"]["title"],graphs[1]["style"]["title"])
        f=self.call("figure.create",preset="1x2",slots=[dict(slotId=k,graphId=g["graphId"]) for k,g in zip("AB",graphs)],
                    labelStyle=dict(position="bottom-right",inset=0))
        scales=re.findall(r' scale\(([^)]+)\)',f["svg"])
        self.assertEqual(len(scales),2)
        self.assertEqual(scales[0],scales[1])
        doc=ET.fromstring(f["svg"])
        self.assertEqual(doc.get("font-family"),"Times New Roman")
        labels=role(doc,"panel-label")
        self.assertEqual(len(labels),2)
        for z in labels:
            self.assertEqual(z.get("font-family"),"Times New Roman")
            self.assertEqual(z.get("text-anchor"),"end")
            self.assertLess(float(z.get("y")),float(doc.get("viewBox").split()[-1]))
        f=self.call("figure.update",figureId=f["figure"]["figureId"],op="update_meta",
                    payload=dict(equalizeScale=False,fontFamily="Helvetica",labelStyle=dict(fontFamily="Arial")))
        self.assertEqual(len(set(re.findall(r' scale\(([^)]+)\)',f["svg"]))),2)
        self.assertEqual(role(ET.fromstring(f["svg"]),"panel-label")[0].get("font-family"),"Arial")
        swift=(Path(__file__).resolve().parents[2]/"hosts/mac/HostApp.swift").read_text()
        self.assertIn(r"width:\(sizePt.width)px;height:\(sizePt.height)px",swift)
        self.assertNotIn("Int(ceil(sizePt.width))",swift)


if __name__=="__main__":
    unittest.main(verbosity=2)
