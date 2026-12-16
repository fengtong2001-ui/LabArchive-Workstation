#!/usr/bin/env python3
"""REF-01 清单与覆盖总校验（只读）。

独立于构建器重新核对：
  * catalog.tsv 仍是 104 条、13 个配置各有 P0 用例、优先级分布不变
  * seed-coverage 覆盖全部种子且无重复、无遗漏，权重和不变
  * case-map 的每个子项都能在 catalog 原文中找到操作子句与断言基句
  * 子项 ID 在种子与子项表之间双向一致
  * counts 的分平台分产品合计等于总数
  * results-v1.tsv 表头符合 TEMPLATES 第 3 节，且全部为 UNTESTED
  * 所有出现的缺口代码都在 gaps-v1.tsv 中有定义
  * 夹具清单散列与磁盘一致
任一不满足即退出 1。
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

RESULTS = []
TEMPLATE_HEADER = ["case_id", "profile", "ref_version", "platform", "build",
                   "fixture_sha256", "function", "interaction", "visual", "roundtrip",
                   "evidence", "reviewer", "date"]


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ((" | " + detail) if detail else ""))


def read_tsv(p):
    with Path(p).open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--manifests", required=True)
    ap.add_argument("--fixtures", required=True)
    args = ap.parse_args()

    cat_path = Path(args.catalog)
    catalog = read_tsv(cat_path)
    man = Path(args.manifests)
    seeds = read_tsv(man / "seed-coverage-v1.tsv")
    cases = read_tsv(man / "case-map-v1.tsv")
    counts = read_tsv(man / "counts-v1.tsv")
    profs = read_tsv(man / "profile-registry-v1.tsv")
    gaps = read_tsv(man / "gaps-v1.tsv")
    results = read_tsv(man / "results-v1.tsv")
    inv = json.loads((man / "app-inventory-v1.json").read_text(encoding="utf-8"))

    # ---- catalog 完整性
    check("catalog 种子数 104", len(catalog) == 104, str(len(catalog)))
    cat_ids = [c["ID"] for c in catalog]
    check("catalog 无重复 ID", len(set(cat_ids)) == len(cat_ids))
    prio = {}
    for c in catalog:
        prio[c["优先级"]] = prio.get(c["优先级"], 0) + 1
    check("catalog 优先级分布 P0=39 P1=39 P2=26",
          prio == {"P0": 39, "P1": 39, "P2": 26}, str(prio))
    profiles = sorted({c["参考配置"] for c in catalog})
    check("catalog 含 13 个参考配置", len(profiles) == 13, str(len(profiles)))
    for p in profiles:
        has_p0 = any(c["参考配置"] == p and c["优先级"] == "P0" for c in catalog)
        if not has_p0:
            check(f"{p} 缺 P0 用例", False)
    check("每个参考配置都有 P0 用例", all(
        any(c["参考配置"] == p and c["优先级"] == "P0" for c in catalog) for p in profiles))
    print("catalog_sha256=" + hashlib.sha256(cat_path.read_bytes()).hexdigest())

    # ---- 种子覆盖
    check("seed-coverage 行数 104", len(seeds) == 104, str(len(seeds)))
    seed_ids = [s["seed_id"] for s in seeds]
    check("seed-coverage 与 catalog ID 集合相同", set(seed_ids) == set(cat_ids),
          f"缺 {sorted(set(cat_ids) - set(seed_ids))} 多 {sorted(set(seed_ids) - set(cat_ids))}")
    check("seed-coverage 无重复", len(set(seed_ids)) == len(seed_ids))
    total_w = sum(int(s["权重"]) for s in seeds)
    check("分母权重和 338", total_w == 338, str(total_w))
    cat_by_id = {c["ID"]: c for c in catalog}
    mismatch = [s["seed_id"] for s in seeds
                if s["操作原文"] != cat_by_id[s["seed_id"]]["操作"]
                or s["通过条件原文"] != cat_by_id[s["seed_id"]]["通过条件"]
                or s["profile"] != cat_by_id[s["seed_id"]]["参考配置"]
                or s["优先级"] != cat_by_id[s["seed_id"]]["优先级"]]
    check("种子原文与 catalog 逐字一致", not mismatch, str(mismatch[:5]))

    # ---- 子项映射
    case_ids = [c["case_id"] for c in cases]
    check("case-map 无重复 case_id", len(set(case_ids)) == len(case_ids),
          f"{len(case_ids)} 项")
    listed = []
    for s in seeds:
        listed.extend(s["子项ID列表"].split())
    check("子项 ID 列表与 case-map 一致", sorted(listed) == sorted(case_ids),
          f"列表 {len(listed)} / 表 {len(case_ids)}")
    check("每条种子至少一个子项", all(int(s["子项数"]) >= 1 for s in seeds))
    check("子项数与列表长度一致",
          all(int(s["子项数"]) == len(s["子项ID列表"].split()) for s in seeds))
    bad_op, bad_as = [], []
    for c in cases:
        src = cat_by_id[c["seed_id"]]
        op = c["操作"]
        if op not in src["操作"]:
            bad_op.append(c["case_id"])
        base = c["断言"].split("；拟定：")[0]
        if base not in src["通过条件"]:
            bad_as.append(c["case_id"])
    check("子项操作子句是 catalog 原文子串", not bad_op, str(bad_op[:5]))
    check("子项断言基句是 catalog 原文子串", not bad_as, str(bad_as[:5]))
    extra_bad = [c["case_id"] for c in cases
                 if c["拟定补充"] and not c["拟定补充"].startswith("拟定：")]
    check("拟定补充均以「拟定：」开头", not extra_bad, str(extra_bad[:5]))
    check("全部子项状态为 UNTESTED", all(c["状态"] == "UNTESTED" for c in cases))
    paths = {"菜单", "上下文菜单", "快捷键", "属性面板", "文件格式"}
    bad_path = [c["case_id"] for c in cases
                if not c["交互路径"]
                or any(p not in paths for p in c["交互路径"].split("/"))]
    check("交互路径取值限于第 03 节五条", not bad_path, str(bad_path[:5]))

    # ---- 计数
    mac = [c for c in counts if c["平台"] == "macOS"]
    win = [c for c in counts if c["平台"] == "Windows"]
    check("counts 覆盖 13 配置 × 2 平台", len(mac) == 13 and len(win) == 13,
          f"{len(mac)}/{len(win)}")
    check("counts 种子合计 104（macOS）", sum(int(c["种子数"]) for c in mac) == 104)
    check("counts 权重合计 338（macOS）", sum(int(c["权重和"]) for c in mac) == 338)
    check("counts 子项合计与 case-map 一致",
          sum(int(c["子项数"]) for c in mac) == len(cases),
          f'{sum(int(c["子项数"]) for c in mac)} vs {len(cases)}')
    check("counts 已验数全为 0", all(int(c["已验种子数"]) == 0 for c in counts))
    check("counts 通过权重全为 0", all(int(c["通过权重"]) == 0 for c in counts))

    # ---- 配置登记
    reg_ids = [p["profile_id"] for p in profs]
    check("profile-registry 含 13 个配置", len(set(reg_ids)) == 13, str(sorted(set(reg_ids))))
    wps_rows = [p for p in profs if p["profile_id"] == "WPS"]
    check("WPS 三组件分项登记", sorted(p["组件"] for p in wps_rows)
          == sorted(["整包", "文字", "表格", "演示"]), str([p["组件"] for p in wps_rows]))
    inv_installed = {p["profile_id"]: p["installed"] for p in inv["probes"]}
    bad_inst = [p["profile_id"] for p in profs
                if (p["本机安装"] == "是") != inv_installed[p["profile_id"]]]
    check("配置安装状态与实测登记一致", not bad_inst, str(bad_inst))
    for p in profs:
        for col in ("版本", "平台", "包内本地化", "系统界面语言", "授权可用性",
                    "插件集", "输入格式", "输出格式", "样本来源", "实际使用频次"):
            if not p[col].strip():
                check(f'{p["profile_id"]}/{p["组件"]} 缺 {col}', False)

    # ---- 缺口
    defined = {g["gap_id"] for g in gaps}
    used = set()
    for c in cases:
        used.update(c["缺口"].split(";"))
    for s in seeds:
        used.update(s["缺口"].split(";"))
    check("出现的缺口代码都有定义", used <= defined, str(sorted(used - defined)))
    check("缺口表含最小补证条件",
          all(g["最小补证条件"].strip() and g["解除方法"].strip() for g in gaps))

    # ---- 结果表
    with (man / "results-v1.tsv").open(encoding="utf-8") as f:
        header = f.readline().rstrip("\n").split("\t")
    check("results 表头符合 TEMPLATES 第 3 节", header == TEMPLATE_HEADER, str(header))
    check("results 行数与子项数一致", len(results) == len(cases),
          f"{len(results)} vs {len(cases)}")
    check("results 全部为 UNTESTED",
          all(r["function"] == "UNTESTED" and r["interaction"] == "UNTESTED"
              and r["visual"] == "UNTESTED" and r["roundtrip"] == "UNTESTED"
              for r in results))
    check("results 无 PASS 或 FAIL 冒充",
          not any(r["function"] in ("PASS", "FAIL") for r in results))

    # ---- 夹具散列
    fx = Path(args.fixtures)
    man_lines = (fx / "fixtures-manifest-v1.tsv").read_text(encoding="utf-8").splitlines()[1:]
    bad = []
    for ln in man_lines:
        rel, size, digest = ln.split("\t")
        p = fx / rel
        if not p.is_file() or p.stat().st_size != int(size) \
                or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            bad.append(rel)
    check("夹具清单散列与磁盘一致", not bad, f"{len(man_lines)} 项，异常 {bad}")

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"TOTAL {len(RESULTS)} FAILED {len(failed)}")
    if failed:
        for n in failed:
            print("  FAILED: " + n)
        sys.exit(1)


if __name__ == "__main__":
    main()
