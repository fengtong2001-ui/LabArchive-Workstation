#!/usr/bin/env python3
"""REF-01 版本化清单构建器。

输入：docs/workstation/catalog.tsv（只读，不修改）、本卡三个拆分定义模块、
      本卡 manifests/app-inventory-v1.json（静态登记实测结果）。
输出：manifests/ 下的 seed-coverage-v1.tsv、case-map-v1.tsv、profile-registry-v1.tsv、
      gaps-v1.tsv、results-v1.tsv、scope-boundary-v1.tsv、counts-v1.tsv 与 MANIFEST-v1.md。

强校验（任一不满足即退出 1）：
  * catalog.tsv 的 104 条种子全部有拆分定义，无遗漏、无重复
  * 每个子项的操作子句与断言基句必须是种子原文的逐字子串
  * 拟定补充必须以「拟定：」开头
  * 分母与权重不因拆分而改变
"""
import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from case_defs_abc import SEEDS as S_ABC          # noqa: E402
from case_defs_defg import SEEDS as S_DEFG        # noqa: E402
from case_defs_hijk import SEEDS as S_HIJK        # noqa: E402

DEFS = {}
for src in (S_ABC, S_DEFG, S_HIJK):
    for k, v in src.items():
        if k in DEFS:
            raise SystemExit(f"CHECK FAILED: 重复的种子定义 {k}")
        DEFS[k] = v

WEIGHT = {"P0": 5, "P1": 3, "P2": 1}
PATHS = ["菜单", "上下文菜单", "快捷键", "属性面板", "文件格式"]

UNDO_LEGEND = {
    "U0": "不涉及撤销或重开",
    "U1": "需撤销并核对恢复",
    "U2": "需撤销并关闭重开核对",
    "U3": "需关闭重开核对",
    "U4": "需撤销、重做与重开",
}

KEYWORD_PATHS = [
    (["撤销", "重做", "恢复"], "快捷键"),
    (["双击", "右键", "上下文"], "上下文菜单"),
    (["导出", "保存", "另存", "导入", "打开", "重开", "往返", "写回", "迁移", "打印", "PDF", "SVG"],
     "文件格式"),
    (["属性", "面板", "设置", "选项", "对话框"], "属性面板"),
    (["菜单", "工具区"], "菜单"),
]

SAMPLE_GAP_NOTE = "本卡未生成（见 GAP-SAMPLE）"

FIXTURE_BY_SEED = {
    "A01": "S1/G1.xlsx",
    "A02": "S1/G1.xlsx",
    "A03": "S1/G1.xlsx + S1/distractor/G1.xlsx",
    "A05": "S1/G1.xlsx",
    "A07": "S1/G1.xlsx",
    "A08": SAMPLE_GAP_NOTE,
    "B06": "S1/S1-report.docx + S1/G1.xlsx（DOCX/XLSX 单点修改输入）",
    "C01": "S1/G1.xlsx",
    "C02": "S1/G1.xlsx + S1/analysis-params-v1.json",
    "C03": "S1/chart-r1.svg + S1/G1.xlsx",
    "C06": "S1/chart-r1.svg",
    "D02": "S2/images/band-01.png + S2/roi-defs-v1.json",
    "D03": "S2/roi-defs-v1.json",
    "D05": "S2/images/band-01.png",
    "D06": "S2/images/band-01.png + S2/distractor/band-01.png",
    "D08": "S2/images/band-01.png",
    "F01": "S1/S1-report.docx",
    "F02": "S1/S1-report.docx + S1/G1.xlsx",
    "F03": "S1/S1-report.docx",
    "F06": "S1/S1-report.docx",
    "F08": "S1/S1-report.docx",
}


def derive_paths(text, base):
    out = list(base)
    for keys, tag in KEYWORD_PATHS:
        if any(k in text for k in keys) and tag not in out:
            out.append(tag)
    return [p for p in PATHS if p in out]


def base_seed_id(catalog_id):
    if "-" in catalog_id:
        return catalog_id.split("-", 1)[0]
    return catalog_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()

    catalog_path = Path(args.catalog)
    rows = list(csv.DictReader(catalog_path.read_text(encoding="utf-8-sig").splitlines(),
                               delimiter="\t"))
    inv = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
    probes = {p["profile_id"]: p for p in inv["probes"]}
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    errors = []
    seen_ids = set()
    seed_rows, case_rows = [], []

    for r in rows:
        cid = r["ID"]
        if cid in seen_ids:
            errors.append(f"catalog 重复 ID {cid}")
        seen_ids.add(cid)
        base = base_seed_id(cid)
        d = DEFS.get(base)
        if d is None:
            errors.append(f"缺少拆分定义 {cid}（基础编号 {base}）")
            continue
        op_full = r["操作"]
        pass_full = r["通过条件"]
        subs = d["subs"]
        if not subs:
            errors.append(f"{cid} 没有子项")
            continue
        sub_ids = []
        seed_gaps = set()
        for suffix, title, op_clause, assert_base, extra in subs:
            op = op_clause or op_full
            ab = assert_base or pass_full
            if op not in op_full:
                errors.append(f"{cid}-{suffix} 操作子句不是原文子串：{op!r}")
            if ab not in pass_full:
                errors.append(f"{cid}-{suffix} 断言基句不是原文子串：{ab!r}")
            if extra and not extra.startswith("拟定："):
                errors.append(f"{cid}-{suffix} 拟定补充必须以「拟定：」开头：{extra!r}")
            case_id = f"{cid}-{suffix}"
            sub_ids.append(case_id)
            prof = r["参考配置"]
            probe = probes.get(prof, {})
            fixture = FIXTURE_BY_SEED.get(base, SAMPLE_GAP_NOTE)
            gaps = ["GAP-IMPL"]
            gaps.append("GAP-ENV-MISSING" if not probe.get("installed") else "GAP-ENV-UNVERIFIED")
            gaps.append("GAP-FREQ")
            gaps.append("GAP-REC")
            if fixture.startswith("本卡未生成"):
                gaps.append("GAP-SAMPLE")
            if prof in ("ImageJ", "Fiji"):
                gaps.append("GAP-PLUGIN")
            gaps.append("GAP-WIN")
            seed_gaps.update(gaps)
            assertion = ab + ("；" + extra if extra else "")
            case_rows.append({
                "case_id": case_id,
                "seed_id": cid,
                "模块": r["模块"],
                "profile": prof,
                "优先级": r["优先级"],
                "种子权重": WEIGHT[r["优先级"]],
                "子项标题": title,
                "操作": op,
                "断言": assertion,
                "拟定补充": extra,
                "交互路径": "/".join(derive_paths(title + op, d["paths"])),
                "功能族": r["能力"],
                "成功路径": "/".join(derive_paths(title + op, d["paths"])),
                "异常路径": "/".join(derive_paths(d["abn"], d["paths"])),
                "异常路径说明": d["abn"],
                "撤销重开": f'{d["undo"]} {UNDO_LEGEND[d["undo"]]}',
                "输入夹具": fixture,
                "参考证据需求": f"需 {prof} 实机操作录屏与输入输出；官方帮助入口见规划第 32 节",
                "缺口": ";".join(gaps),
                "状态": "UNTESTED",
            })
        seed_rows.append({
            "seed_id": cid,
            "模块": r["模块"],
            "profile": r["参考配置"],
            "优先级": r["优先级"],
            "权重": WEIGHT[r["优先级"]],
            "交付任务": r["交付任务"],
            "能力": r["能力"],
            "操作原文": op_full,
            "通过条件原文": pass_full,
            "是否复合": "是" if len(subs) > 1 else "否",
            "子项数": len(subs),
            "子项ID列表": " ".join(sub_ids),
            "拆分理由": d["reason"],
            "变更类型": "无变更（种子保留，仅在子项层拆分）",
            "平台_macOS": "静态登记，未验",
            "平台_Windows": "未核验（无实机）",
            "状态": "UNTESTED",
            "缺口": ";".join(sorted(seed_gaps)),
        })

    if len(rows) != 104:
        errors.append(f"catalog 种子数应为 104，实为 {len(rows)}")

    if errors:
        for e in errors:
            print("CHECK FAILED: " + e)
        raise SystemExit(1)

    def write_tsv(name, data, fields):
        p = outdir / name
        with p.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, delimiter="\t", lineterminator="\n")
            w.writeheader()
            for row in data:
                w.writerow(row)
        return p

    write_tsv("seed-coverage-v1.tsv", seed_rows, list(seed_rows[0].keys()))
    write_tsv("case-map-v1.tsv", case_rows, list(case_rows[0].keys()))

    # ---- 配置登记
    prof_rows = []
    order = ["Excel", "WPS", "Prism", "ImageJ", "Fiji", "Origin", "Word", "PowerPoint",
             "FlowJo", "SPSS", "EndNote", "Zotero", "Illustrator"]
    for pid in order:
        p = probes[pid]
        installed = p["installed"]
        doc_exts = []
        for t in p.get("doc_types", []) or []:
            for e in t["extensions"]:
                if e not in doc_exts:
                    doc_exts.append(e)
        base_row = {
            "profile_id": pid,
            "产品": p["product"],
            "组件": "整包",
            "本机安装": "是" if installed else "否",
            "登记方式": "包内静态读取（未启动）" if installed else "按名称静态检索未发现",
            "bundle_id": p.get("bundle_id", "") or "未核验",
            "版本": p.get("short_version", "") or "未核验",
            "构建号": str(p.get("build_version") or "未核验"),
            "平台": "macOS 27.2.1 arm64（本机）",
            "包内本地化": "/".join(p.get("localizations", [])) or "未核验",
            "系统界面语言": "未核验（未读取个人偏好设置）",
            "授权可用性": p.get("license_state", "未核验（未启动、不登录、不读取许可文件）"),
            "插件集": "未核验",
            "输入格式": "/".join(doc_exts[:40]) if doc_exts else "未核验",
            "输出格式": "未核验（未启动，未验证写回）",
            "样本来源": "本卡合成夹具（未在参考软件中打开）",
            "实际使用频次": "未核验（不读取个人最近文档与使用统计）",
            "状态": "已安装未启动" if installed else "未安装",
            "缺口": ("GAP-ENV-UNVERIFIED;GAP-LANG;GAP-LICENSE;GAP-PLUGIN;GAP-FREQ;GAP-REC;GAP-WIN"
                     if installed else
                     "GAP-ENV-MISSING;GAP-LANG;GAP-LICENSE;GAP-PLUGIN;GAP-FREQ;GAP-REC;GAP-WIN"),
            "证据路径": "manifests/app-inventory-v1.json",
        }
        if installed:
            plug = []
            for b in p.get("bundle_plugins", []):
                plug.append(f'{b["dir"]}({b["count"]})')
            for j in p.get("jar_entries", []):
                plug.append(f'{j["jar"]}:内置插件类 {j["builtin_ij_plugin_class_count"]}、'
                            f'宏 {j["macros_count"]}、外部插件 {j["plugins_class_count"]}')
            base_row["插件集"] = "；".join(plug) + "；用户插件目录未读取"
        prof_rows.append(base_row)
        for comp in p.get("components", []) or []:
            row = dict(base_row)
            row["组件"] = comp["component"]
            row["输入格式"] = ("/".join(comp["private_ext"]) + "（私有）＋"
                               + base_row["输入格式"])
            row["输出格式"] = ("/".join(comp["private_ext"]) + "（私有，写回未核验）")
            prof_rows.append(row)

    write_tsv("profile-registry-v1.tsv", prof_rows, list(prof_rows[0].keys()))

    # ---- 缺口登记
    gap_rows = [
        {"gap_id": "GAP-ENV-MISSING", "含义": "参考软件本机未安装",
         "影响范围": "该配置全部用例",
         "最小补证条件": "在具备合法授权的环境安装指定版本，记录版本、构建号、界面语言与插件集后按本卡操作基准重放",
         "解除方法": "补齐环境并完成对应 MOD 任务的实机对照"},
        {"gap_id": "GAP-ENV-UNVERIFIED", "含义": "已安装但未启动，授权与行为未核验",
         "影响范围": "该配置全部用例",
         "最小补证条件": "用户授权后启动一次，仅打开本卡合成夹具，记录版本、界面语言、授权状态与隔离窗口录屏",
         "解除方法": "完成一次受控实机对照并留存证据"},
        {"gap_id": "GAP-IMPL", "含义": "被测模块（MOD-A 至 MOD-K）尚未实现",
         "影响范围": "全部 104 条种子",
         "最小补证条件": "对应 MOD 任务交付并按本卡用例逐项验收",
         "解除方法": "MOD 任务验收通过"},
        {"gap_id": "GAP-FREQ", "含义": "实际使用频次未核验",
         "影响范围": "第 03 节加权口径",
         "最小补证条件": "用户书面提供频次，或授权读取使用统计（不读取最近文档内容）",
         "解除方法": "补齐频次后重算加权口径"},
        {"gap_id": "GAP-REC", "含义": "无真实操作录制",
         "影响范围": "全部用例的参考证据",
         "最小补证条件": "在隔离测试窗口录制参考软件操作，须含实际点击与键盘输入，不得录制桌面与用户信息",
         "解除方法": "补录并与本卡操作基准逐段对照"},
        {"gap_id": "GAP-LANG", "含义": "系统界面语言未核验",
         "影响范围": "全部配置登记",
         "最小补证条件": "授权读取系统语言设置或由用户确认",
         "解除方法": "补记界面语言"},
        {"gap_id": "GAP-LICENSE", "含义": "授权可用性未核验",
         "影响范围": "全部配置登记",
         "最小补证条件": "用户确认授权状态；本卡不登录、不购买、不读取许可文件",
         "解除方法": "补记授权状态"},
        {"gap_id": "GAP-PLUGIN", "含义": "插件集仅登记包内内容，用户插件目录未读取",
         "影响范围": "ImageJ、Fiji 及含插件的用例",
         "最小补证条件": "授权后枚举用户插件目录并记录名称与版本",
         "解除方法": "补记插件清单"},
        {"gap_id": "GAP-SAMPLE", "含义": "该用例所需样本本卡未生成",
         "影响范围": "见 case-map 的输入夹具列",
         "最小补证条件": "按本卡夹具生成程序同样的确定性要求补生成并记录散列",
         "解除方法": "补生成样本并复核"},
        {"gap_id": "GAP-WIN", "含义": "Windows 平台无实机",
         "影响范围": "全部配置的第二平台计数",
         "最小补证条件": "WIN-01 提供实机并按同一操作基准重放",
         "解除方法": "WIN-01 验收通过"},
    ]
    write_tsv("gaps-v1.tsv", gap_rows, list(gap_rows[0].keys()))

    # ---- 范围边界登记（插件、宏、云协作、私有格式）
    scope_rows = [
        {"范围项": "第三方插件", "登记结论": "计入分母但不单独新增种子；按名称、版本与参数在 D07、H08 等用例内逐项记录",
         "理由": "规划第 03 节要求逐项登记，不得悄悄移出分母", "处理": "缺插件时必须提示版本，不执行未知脚本"},
        {"范围项": "宏与脚本", "登记结论": "A08、C07、D07、I06 已覆盖；默认不执行",
         "理由": "安全要求与规划第 31 节一致", "处理": "宏默认不执行，语法不支持时显式报错"},
        {"范围项": "云协作", "登记结论": "本版不纳入对标范围，另行登记为未覆盖项",
         "理由": "离线优先且涉及上传原始内容，尚未取得授权与需求确认", "处理": "未经配置不联网；后续如需纳入须先出决策记录"},
        {"范围项": "私有格式", "登记结论": "B07（WPS/ET/DPS）、K08（AI）、E08（OPJ/OPJU）、I08（SAV/ZSAV）按方向独立核验",
         "理由": "规划第 03 节要求私有格式逐项登记", "处理": "转换损失与只读状态必须明确展示"},
        {"范围项": "外部一键打开", "登记结论": "不得计为内部编辑通过",
         "理由": "规划第 03 节明确禁止用一键打开外部软件代替内部编辑", "处理": "仅作为降级路径披露"},
    ]
    write_tsv("scope-boundary-v1.tsv", scope_rows, list(scope_rows[0].keys()))

    # ---- 结果长表（TEMPLATES 第 3 节表头）
    res_rows = []
    for c in case_rows:
        res_rows.append({
            "case_id": c["case_id"],
            "profile": c["profile"],
            "ref_version": "未核验",
            "platform": "macOS 27.2.1 arm64",
            "build": "无（被测模块未实现）",
            "fixture_sha256": "见 manifests/fixtures-manifest 引用" if c["输入夹具"].startswith("S1/")
                              or c["输入夹具"].startswith("S2/") else "未生成",
            "function": "UNTESTED",
            "interaction": "UNTESTED",
            "visual": "UNTESTED",
            "roundtrip": "UNTESTED",
            "evidence": "evidence/REF-01/REF-01-build-01/manifests/case-map-v1.tsv",
            "reviewer": "待独立验收",
            "date": "2026-12-15",
        })
    write_tsv("results-v1.tsv", res_rows, list(res_rows[0].keys()))

    # ---- 分平台分产品计数
    count_rows = []
    for pid in order:
        for plat in ("macOS", "Windows"):
            sel = [s for s in seed_rows if s["profile"] == pid]
            subs = [c for c in case_rows if c["profile"] == pid]
            count_rows.append({
                "profile": pid,
                "平台": plat,
                "种子数": len(sel),
                "权重和": sum(s["权重"] for s in sel),
                "子项数": len(subs),
                "已验种子数": 0,
                "未验种子数": len(sel),
                "通过权重": 0,
                "说明": ("本机静态登记，未启动参考软件" if plat == "macOS"
                         else "无实机，全部未核验"),
            })
    write_tsv("counts-v1.tsv", count_rows, list(count_rows[0].keys()))

    # ---- 说明文件
    total_w = sum(s["权重"] for s in seed_rows)
    md = []
    md.append("# REF-01 版本化清单 v1")
    md.append("")
    md.append("生成日期 2026-12-15　工单 REF-01-build-01　构建器 programs/ref01_build_manifests.py")
    md.append("")
    md.append("## 计数口径")
    md.append("")
    md.append(f"- 分母为 catalog.tsv 的 {len(seed_rows)} 条种子，catalog.tsv 未被修改。")
    md.append(f"- 权重 P0=5、P1=3、P2=1，分母权重和 {total_w}。")
    md.append("- 复合项拆分为子项只改变判定粒度，不改变分母与权重；每条种子至少映射到一个可单独失败的子项。")
    md.append(f"- 子项总数 {len(case_rows)}，其中每条种子的子项数见 seed-coverage-v1.tsv。")
    md.append("- 未验一律计 0，不计入通过；本卡全部条目状态为 UNTESTED。")
    md.append("- ImageJ 与 Fiji、EndNote 与 Zotero 按各自参考配置独立计数，不合并为同一应用。")
    md.append("- WPS 三组件在 profile-registry-v1.tsv 中分项登记，但种子仍按 catalog.tsv 的 WPS 一行计数，不重复计入分母。")
    md.append("")
    md.append("## 文件")
    md.append("")
    md.append("| 文件 | 内容 |")
    md.append("|---|---|")
    md.append("| seed-coverage-v1.tsv | 104 条种子的覆盖、拆分理由与状态 |")
    md.append("| case-map-v1.tsv | 子项明细：操作、断言、路径标签、撤销重开、夹具、缺口 |")
    md.append("| profile-registry-v1.tsv | 13 个配置登记，WPS 三组件分项 |")
    md.append("| gaps-v1.tsv | 缺口代码、影响范围与最小补证条件 |")
    md.append("| scope-boundary-v1.tsv | 插件、宏、云协作、私有格式的范围登记 |")
    md.append("| counts-v1.tsv | 分平台分产品计数 |")
    md.append("| results-v1.tsv | 按 TEMPLATES 第 3 节表头的对标结果长表 |")
    md.append("| app-inventory-v1.json | 静态登记实测原始数据 |")
    md.append("| expected-values-v1.tsv | S1 数值基准（三方法交叉） |")
    md.append("")
    md.append("## 图例")
    md.append("")
    md.append("交互路径取值限于规划第 03 节的五条：" + "、".join(PATHS) + "。")
    md.append("路径标签来源为种子级人工标注，并按下列关键词补充派生，派生规则写在构建器中：")
    for keys, tag in KEYWORD_PATHS:
        md.append(f"- 含 {'/'.join(keys)} → 追加「{tag}」")
    md.append("")
    md.append("撤销重开代码：")
    for k, v in UNDO_LEGEND.items():
        md.append(f"- {k}　{v}")
    md.append("")
    md.append("断言列中以「拟定：」开头的部分为本卡拟定判定，不是参考软件行为，也未在参考环境中核验。")
    md.append("")
    md.append("## 复核入口")
    md.append("")
    md.append("```sh")
    md.append("python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_build_manifests.py \\")
    md.append("  --catalog docs/workstation/catalog.tsv \\")
    md.append("  --inventory docs/workstation/evidence/REF-01/REF-01-build-01/manifests/app-inventory-v1.json \\")
    md.append("  --outdir docs/workstation/evidence/REF-01/REF-01-build-01/manifests")
    md.append("python3 docs/workstation/evidence/REF-01/REF-01-build-01/programs/ref01_verify.py \\")
    md.append("  --catalog docs/workstation/catalog.tsv \\")
    md.append("  --manifests docs/workstation/evidence/REF-01/REF-01-build-01/manifests \\")
    md.append("  --fixtures 构建/工作站-M0/REF-01/REF-01-build-01/fixtures")
    md.append("```")
    md.append("")
    (outdir / "MANIFEST-v1.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"SEEDS {len(seed_rows)} WEIGHT {total_w} CASES {len(case_rows)} "
          f"PROFILE_ROWS {len(prof_rows)} GAPS {len(gap_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
