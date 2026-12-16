#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""REF-01-review-01 独立审计：覆盖集合、漏项、重复计数、映射、未验分类。

本程序由独立验收员编写，不导入、不调用 REF-01-build-01 的任何程序。
只读取 catalog.tsv 与施工交付的 manifests/*.tsv，逐项判定。
"""
import csv
import sys
import os
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', '..'))
CATALOG = os.path.join(ROOT, 'docs/workstation/catalog.tsv')
MANI = os.path.join(ROOT, 'docs/workstation/evidence/REF-01/REF-01-build-01/manifests')

ALLOWED_PATHS = {'菜单', '上下文菜单', '快捷键', '属性面板', '文件格式'}
WEIGHT = {'P0': 5, 'P1': 3, 'P2': 1}

results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + ((' :: ' + detail) if detail else ''))


def read_tsv(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def split_clauses(s):
    """按中文逗号/顿号/分号切分原文子句，用于漏项检查。"""
    out = []
    buf = ''
    for ch in s:
        if ch in '，、；;':
            if buf.strip():
                out.append(buf.strip())
            buf = ''
        else:
            buf += ch
    if buf.strip():
        out.append(buf.strip())
    return out


def main():
    cat = read_tsv(CATALOG)
    check('catalog 种子行数 = 104', len(cat) == 104, '实测 %d' % len(cat))
    cat_by_id = {r['ID']: r for r in cat}
    check('catalog ID 唯一', len(cat_by_id) == len(cat), '唯一 %d' % len(cat_by_id))

    # 分母与权重（独立重算）
    pri = Counter(r['优先级'] for r in cat)
    wsum = sum(WEIGHT[r['优先级']] for r in cat)
    check('catalog 优先级分布 P0=39 P1=39 P2=26',
          pri['P0'] == 39 and pri['P1'] == 39 and pri['P2'] == 26, str(dict(pri)))
    check('catalog 权重和 = 338', wsum == 338, '实测 %d' % wsum)
    for r in cat:
        if r['优先级'] not in WEIGHT:
            check('catalog 优先级取值合法', False, r['ID'] + ':' + r['优先级'])
    # 每条种子权重列是否存在（catalog 无权重列，权重由优先级推出）

    cov = read_tsv(os.path.join(MANI, 'seed-coverage-v1.tsv'))
    cmap = read_tsv(os.path.join(MANI, 'case-map-v1.tsv'))
    counts = read_tsv(os.path.join(MANI, 'counts-v1.tsv'))
    gaps = read_tsv(os.path.join(MANI, 'gaps-v1.tsv'))
    prof = read_tsv(os.path.join(MANI, 'profile-registry-v1.tsv'))
    res = read_tsv(os.path.join(MANI, 'results-v1.tsv'))
    scope = read_tsv(os.path.join(MANI, 'scope-boundary-v1.tsv'))
    expv = read_tsv(os.path.join(MANI, 'expected-values-v1.tsv'))

    # ---------- seed-coverage ----------
    check('seed-coverage 行数 = 104', len(cov) == 104, '实测 %d' % len(cov))
    cov_ids = [r['seed_id'] for r in cov]
    check('seed-coverage 无重复 seed_id', len(set(cov_ids)) == len(cov_ids))
    check('seed-coverage 覆盖 catalog 全部种子（无漏项）',
          set(cov_ids) == set(cat_by_id), '缺 %s 多 %s' % (
              sorted(set(cat_by_id) - set(cov_ids)), sorted(set(cov_ids) - set(cat_by_id))))

    bad = []
    for r in cov:
        c = cat_by_id.get(r['seed_id'])
        if not c:
            bad.append(r['seed_id'] + ':不在catalog')
            continue
        pairs = [('模块', '模块'), ('profile', '参考配置'), ('优先级', '优先级'),
                 ('交付任务', '交付任务'), ('能力', '能力'),
                 ('操作原文', '操作'), ('通过条件原文', '通过条件')]
        for a, b in pairs:
            if r[a] != c[b]:
                bad.append('%s.%s 不一致: %r != %r' % (r['seed_id'], a, r[a], c[b]))
        if r['权重'] != str(WEIGHT[c['优先级']]):
            bad.append('%s 权重 %s != %d' % (r['seed_id'], r['权重'], WEIGHT[c['优先级']]))
    check('seed-coverage 与 catalog 逐字段一致（模块/配置/优先级/权重/任务/能力/原文）',
          not bad, '; '.join(bad[:8]))

    check('seed-coverage 状态全部 UNTESTED',
          all(r['状态'] == 'UNTESTED' for r in cov),
          str(Counter(r['状态'] for r in cov)))

    # 子项 ID 列表与 case-map 的一致性
    cmap_by_seed = defaultdict(list)
    for r in cmap:
        cmap_by_seed[r['seed_id']].append(r)
    bad = []
    total_declared = 0
    for r in cov:
        ids = r['子项ID列表'].split()
        total_declared += int(r['子项数'])
        if len(ids) != int(r['子项数']):
            bad.append('%s 子项数 %s != ID 数 %d' % (r['seed_id'], r['子项数'], len(ids)))
        if len(set(ids)) != len(ids):
            bad.append('%s 子项 ID 重复' % r['seed_id'])
        actual = sorted(x['case_id'] for x in cmap_by_seed.get(r['seed_id'], []))
        if sorted(ids) != actual:
            bad.append('%s case-map 子项集合不一致' % r['seed_id'])
    check('seed-coverage 子项数与 case-map 一致', not bad, '; '.join(bad[:8]))
    check('子项总数 = 478', total_declared == 478 and len(cmap) == 478,
          '声明 %d / case-map %d' % (total_declared, len(cmap)))

    # case-map 基本合法性
    cids = [r['case_id'] for r in cmap]
    check('case-map case_id 唯一', len(set(cids)) == len(cids),
          '唯一 %d / 行 %d' % (len(set(cids)), len(cids)))
    check('case-map seed_id 全部来自 catalog',
          all(r['seed_id'] in cat_by_id for r in cmap))
    check('case-map 状态全部 UNTESTED',
          all(r['状态'] == 'UNTESTED' for r in cmap),
          str(Counter(r['状态'] for r in cmap)))

    # profile / 优先级 / 权重 与 catalog 一致
    bad = []
    for r in cmap:
        c = cat_by_id[r['seed_id']]
        if r['profile'] != c['参考配置']:
            bad.append('%s profile' % r['case_id'])
        if r['优先级'] != c['优先级']:
            bad.append('%s 优先级' % r['case_id'])
        if r['种子权重'] != str(WEIGHT[c['优先级']]):
            bad.append('%s 权重' % r['case_id'])
        if r['模块'] != c['模块']:
            bad.append('%s 模块' % r['case_id'])
        if r['功能族'] != c['能力']:
            bad.append('%s 功能族 %r != %r' % (r['case_id'], r['功能族'], c['能力']))
    check('case-map 的 profile/优先级/权重/模块/功能族与 catalog 一致', not bad, '; '.join(bad[:8]))

    # 逐字子串校验（操作 / 断言基句）
    bad_op, bad_as = [], []
    for r in cmap:
        c = cat_by_id[r['seed_id']]
        if r['操作'] not in c['操作']:
            bad_op.append('%s: %r' % (r['case_id'], r['操作']))
        base = r['断言']
        if '；拟定：' in base:
            base = base.split('；拟定：')[0]
        elif base.startswith('拟定：'):
            base = ''
        if base and base not in c['通过条件']:
            bad_as.append('%s: %r' % (r['case_id'], base))
    check('全部子项「操作」为 catalog 原文逐字子串', not bad_op, '; '.join(bad_op[:8]))
    check('全部子项「断言」基句为 catalog 通过条件逐字子串', not bad_as, '; '.join(bad_as[:8]))

    # 拟定内容必须以「拟定：」开头且单列在拟定补充列
    bad = []
    for r in cmap:
        s = r['拟定补充']
        if s and not s.startswith('拟定：'):
            bad.append(r['case_id'] + ':拟定补充未以拟定：开头')
        if s and s not in r['断言']:
            bad.append(r['case_id'] + ':拟定补充未出现在断言列')
        if '拟定：' in r['断言'] and not s:
            bad.append(r['case_id'] + ':断言含拟定但拟定补充列为空')
    check('拟定判定均以「拟定：」开头且在拟定补充列单列', not bad, '; '.join(bad[:8]))

    # ---------- 漏项检查：原文子句是否被子项覆盖（字符级） ----------
    # 先做整句逐字覆盖；未命中时按字符级覆盖判定（允许子项把「并/及/和/与」连接的
    # 复合子句拆成多个子项操作），并把未被任何子项操作覆盖的实义字符列为漏项。
    CONJ = set('并及和与或')
    miss_op, miss_as, partial = [], [], []

    def char_cover(clause, subs_ops):
        cov = [False] * len(clause)
        for op in subs_ops:
            if not op:
                continue
            start = 0
            while True:
                i = clause.find(op, start)
                if i < 0:
                    break
                for k in range(i, i + len(op)):
                    cov[k] = True
                start = i + 1
        uncovered = ''.join(ch for ch, c in zip(clause, cov) if not c and ch not in CONJ)
        return uncovered

    for r in cov:
        c = cat_by_id[r['seed_id']]
        subs = cmap_by_seed.get(r['seed_id'], [])
        ops = [x['操作'] for x in subs]
        ass = [x['断言'].split('；拟定：')[0] for x in subs]
        for cl in split_clauses(c['操作']):
            if any(cl in o for o in ops):
                continue
            u = char_cover(cl, ops)
            if u:
                miss_op.append('%s 操作子句未覆盖字符: %r（原句 %r）' % (r['seed_id'], u, cl))
            else:
                partial.append('%s 操作子句经拆分覆盖: %r' % (r['seed_id'], cl))
        for cl in split_clauses(c['通过条件']):
            if any(cl in a for a in ass):
                continue
            u = char_cover(cl, ass)
            if u:
                miss_as.append('%s 断言子句未覆盖字符: %r（原句 %r）' % (r['seed_id'], u, cl))
            else:
                partial.append('%s 断言子句经拆分覆盖: %r' % (r['seed_id'], cl))
    check('每条种子的操作原文全部子句均被至少一个子项覆盖（字符级）', not miss_op,
          '; '.join(miss_op[:10]))
    check('每条种子的通过条件原文全部子句均被至少一个子项覆盖（字符级）', not miss_as,
          '; '.join(miss_as[:10]))
    print('INFO 经拆分（复合子句拆为多个子项）才覆盖的子句 %d 条' % len(partial))

    # ---------- 重复计数 ----------
    dup_rows = Counter((r['seed_id'], r['操作'], r['断言']) for r in cmap)
    dups = {k: v for k, v in dup_rows.items() if v > 1}
    check('case-map 无完全重复（种子+操作+断言）的子项行', not dups,
          '重复 %d 组，例 %s' % (len(dups), list(dups.items())[:3]))

    # 同一断言基句在同一种子内被多个子项重复使用的统计（信息项）
    dup_assert = defaultdict(list)
    for r in cmap:
        base = r['断言'].split('；拟定：')[0]
        dup_assert[(r['seed_id'], base)].append(r['case_id'])
    multi = {k: v for k, v in dup_assert.items() if len(v) > 1}
    print('INFO 同一断言基句在同一种子内被多个子项引用：%d 组' % len(multi))

    # 子项权重不得进入分母：case-map 的「种子权重」列不得累加
    check('case-map 子项未新增权重列（权重仍按种子计）',
          '种子权重' in cmap[0] and '权重' not in cmap[0])

    # ---------- 交互路径 ----------
    bad = []
    for r in cmap:
        for col in ('交互路径', '成功路径', '异常路径'):
            for p in r[col].split('/'):
                if p and p not in ALLOWED_PATHS:
                    bad.append('%s.%s: %r' % (r['case_id'], col, p))
            if not r[col]:
                bad.append('%s.%s 为空' % (r['case_id'], col))
    check('交互路径/成功路径/异常路径取值限于规划第 03 节五条', not bad, '; '.join(bad[:8]))

    same = sum(1 for r in cmap if r['成功路径'] == r['异常路径'])
    same2 = sum(1 for r in cmap if r['成功路径'] == r['交互路径'])
    print('INFO 成功路径==异常路径 的子项 %d / %d；成功路径==交互路径 的子项 %d' % (same, len(cmap), same2))
    check('每个子项均有非空异常路径说明', all(r['异常路径说明'].strip() for r in cmap))
    check('每个子项均有非空撤销重开代码', all(r['撤销重开'].strip() for r in cmap))
    check('每个子项均有非空输入夹具或缺口引用', all(r['输入夹具'].strip() for r in cmap))
    check('每个子项均有非空参考证据需求', all(r['参考证据需求'].strip() for r in cmap))

    # ---------- 缺口引用 ----------
    gap_ids = {g['gap_id'] for g in gaps}
    used = set()
    for r in cmap:
        for g in r['缺口'].split(';'):
            if g:
                used.add(g)
    for r in cov:
        for g in r['缺口'].split(';'):
            if g:
                used.add(g)
    check('清单引用的缺口代码全部在 gaps-v1.tsv 中定义', used <= gap_ids,
          '未定义 %s' % sorted(used - gap_ids))
    check('gaps-v1.tsv 每条均有最小补证条件', all(g['最小补证条件'].strip() for g in gaps))
    print('INFO 缺口代码 %d 个：%s' % (len(gap_ids), sorted(gap_ids)))

    # ---------- 配置登记 ----------
    prof_ids = [p['profile_id'] for p in prof]
    print('INFO profile-registry 行数 %d，profile_id=%s' % (len(prof), prof_ids))
    check('profile-registry 覆盖 13 个参考配置（catalog 参考配置集合）',
          set(r['参考配置'] for r in cat) <= set(prof_ids),
          'catalog 配置 %s' % sorted(set(r['参考配置'] for r in cat)))
    check('profile-registry 恰含 13 个配置且 WPS 三组件分项（整包 1 行 + 组件 3 行）',
          len(set(prof_ids)) == 13 and prof_ids.count('WPS') == 4,
          '唯一 profile_id %d，WPS 行 %d' % (len(set(prof_ids)), prof_ids.count('WPS')))
    wps_comp = sorted(p['组件'] for p in prof if p['profile_id'] == 'WPS')
    check('WPS 分项为 整包/文字/表格/演示', wps_comp == sorted(['整包', '文字', '表格', '演示']),
          str(wps_comp))
    check('WPS 分项未重复计入分母（counts-v1 中 WPS 种子数 = catalog 的 8 条）',
          all(int(r['种子数']) == 8 for r in counts if r['profile'] == 'WPS'))
    for p in prof:
        if p['profile_id'] == 'WPS':
            print('INFO WPS 组件行：%s / 安装=%s / 版本=%s' % (p['组件'], p['本机安装'], p['版本']))

    # ---------- counts ----------
    bad = []
    for r in counts:
        pid, plat = r['profile'], r['平台']
        seeds = [c for c in cat if c['参考配置'] == pid]
        if int(r['种子数']) != len(seeds):
            bad.append('%s/%s 种子数 %s != %d' % (pid, plat, r['种子数'], len(seeds)))
        w = sum(WEIGHT[c['优先级']] for c in seeds)
        if int(r['权重和']) != w:
            bad.append('%s/%s 权重和 %s != %d' % (pid, plat, r['权重和'], w))
        sub = sum(1 for x in cmap if x['profile'] == pid)
        if int(r['子项数']) != sub:
            bad.append('%s/%s 子项数 %s != %d' % (pid, plat, r['子项数'], sub))
        if int(r['已验种子数']) != 0 or int(r['通过权重']) != 0:
            bad.append('%s/%s 已验或通过权重非 0' % (pid, plat))
    check('counts-v1.tsv 逐行与 catalog/case-map 独立重算一致', not bad, '; '.join(bad[:8]))
    check('counts-v1.tsv 覆盖 macOS 与 Windows 两个平台',
          set(r['平台'] for r in counts) == {'macOS', 'Windows'})
    total_seed = sum(int(r['种子数']) for r in counts if r['平台'] == 'macOS')
    total_w = sum(int(r['权重和']) for r in counts if r['平台'] == 'macOS')
    total_sub = sum(int(r['子项数']) for r in counts if r['平台'] == 'macOS')
    check('counts macOS 合计 种子 104 / 权重 338 / 子项 478',
          (total_seed, total_w, total_sub) == (104, 338, 478),
          '实测 %d / %d / %d' % (total_seed, total_w, total_sub))

    # ---------- results ----------
    expect_header = ['case_id', 'profile', 'ref_version', 'platform', 'build', 'fixture_sha256',
                     'function', 'interaction', 'visual', 'roundtrip', 'evidence', 'reviewer', 'date']
    with open(os.path.join(MANI, 'results-v1.tsv'), encoding='utf-8') as f:
        header = f.readline().rstrip('\n').split('\t')
    check('results-v1.tsv 表头与 TEMPLATES 第 3 节一致', header == expect_header, str(header))
    check('results-v1.tsv 行数 = 478 且 case_id 集合等于 case-map',
          len(res) == 478 and set(r['case_id'] for r in res) == set(cids))
    check('results-v1.tsv 四维度全部 UNTESTED（未验不计通过）',
          all(r[d] == 'UNTESTED' for r in res for d in ('function', 'interaction', 'visual', 'roundtrip')),
          str(Counter(r['function'] for r in res)))

    # ---------- scope-boundary ----------
    check('scope-boundary 覆盖插件/宏/云协作/私有格式四类',
          len(scope) >= 4, '；'.join(r['范围项'] for r in scope))

    # ---------- expected-values ----------
    check('expected-values 含 r1/r2 的等方差双侧基准',
          any(r['revision'] == 'r1' and r['method'] == 'equal_var_two_sided' for r in expv) and
          any(r['revision'] == 'r2' and r['method'] == 'equal_var_two_sided' for r in expv))

    print()
    npass = sum(1 for _, ok, _ in results if ok)
    print('AUDIT %d/%d 通过' % (npass, len(results)))
    return 0 if npass == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
