#!/usr/bin/env python3
"""Independent cross-route normalized comparison: same root path (fixtures reset between routes),
same drive, compare events normalized per spec. Record raw and startup-event-aligned differences."""
import json, shutil, subprocess, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from c01_lib import TEMP_BASE, write, run_app, proc_exit, read_events, session_lock_state, sha256_file

root = TEMP_BASE / 'cmp-shared'
if root.exists():
    shutil.rmtree(root)
subprocess.run([sys.executable, str(HERE/'c01_fixtures.py'), str(root)], check=True, capture_output=True)
orig = {t: sha256_file(root/t/'记录.md') for t in ('甲','乙','丙')}
raw = {}
lines_all = []
for route in ('A','B'):
    for t in ('甲','乙','丙'):
        (root/t/'记录.md').unlink()
    subprocess.run([sys.executable, str(HERE/'c01_fixtures.py'), str(root)], check=True, capture_output=True)
    shutil.rmtree(root/'.adr01', ignore_errors=True)
    log = TEMP_BASE / ('cmp-%s.jsonl' % route)
    proc, _ = run_app(route, root, 'c1', [root/'甲/记录.md', root/'乙/记录.md'], log,
                      drive=HERE/'drive-full.json', quit_after_ms=30000)
    code, _, se = proc_exit(proc, timeout=40)
    ev = read_events(log)
    raw[route] = {'exit': code, 'stderr': se.strip(), 'events': ev}
    lines_all.append('%s exit=%d events=%d stderr=%s' % (route, code, len(ev), se.strip()[:200]))

def norm(ev):
    res=[]
    for e in ev:
        t=e.get('type')
        if t=='host.metrics': continue
        p=dict(e.get('payload') or {})
        if t=='host.note' and p.get('kind')!='dump': continue
        if t=='app.ready':
            p.pop('t_ready_ms',None)
        s=json.dumps(p,ensure_ascii=False,sort_keys=True).replace(str(root),'<ROOT>')
        res.append({'type':t,'window':e.get('window'),'docKey':e.get('docKey'),'rev':e.get('rev'),'payload':json.loads(s)})
    return res

evA, evB = norm(raw['A']['events']), norm(raw['B']['events'])
def diffs_of(x,y):
    d=[]
    for i in range(max(len(x),len(y))):
        a=x[i] if i<len(x) else None; b=y[i] if i<len(y) else None
        if a!=b: d.append((i,a,b))
    return d
raw_diffs=diffs_of(evA,evB)
ra=[i for i,e in enumerate(evA) if e['type']=='app.ready'][0]
rb=[i for i,e in enumerate(evB) if e['type']=='app.ready'][0]
extra_pre_ready_A=[(i,e) for i,e in enumerate(evA[:ra]) if e['type']=='window.key']
A_aligned=[e for i,e in enumerate(evA) if not (i<ra and e['type']=='window.key')]
aligned_diffs=diffs_of(A_aligned,evB)
lines=['# 两路线归一化事件对照（本会话独立实测：同一数据根路径、各自重置夹具与 .adr01 后重跑同一驱动）',
       '归一化：忽略 seq/t_mono_ms/instance/host；忽略 host.metrics 与非 dump host.note；app.ready 去掉 t_ready_ms；路径根替换为 <ROOT>。',
       'fixture_sha256=%s' % json.dumps(orig, ensure_ascii=False),
       'session=%s' % json.dumps(session_lock_state(), ensure_ascii=False),
       '原始序列：A 事件数=%d B 事件数=%d 完全一致=%s 差异数=%d' % (len(evA),len(evB),not raw_diffs,len(raw_diffs)),
       'A app.ready 前 window.key=%s；B app.ready 前 window.key=%s' % (
           json.dumps([(e['window'],e['payload']) for _,e in extra_pre_ready_A], ensure_ascii=False),
           json.dumps([e for e in evB[:rb] if e['type']=='window.key'], ensure_ascii=False)),
       '去除 A 在 app.ready 前额外发出的启动激活 window.key 后：A 事件数=%d B 事件数=%d 完全一致=%s 差异数=%d' % (
           len(A_aligned),len(evB),not aligned_diffs,len(aligned_diffs))]
lines += lines_all
lines.append('')
lines.append('## 对齐后差异')
for i,a,b in aligned_diffs:
    lines.append('DIFF index=%d\n  A=%s\n  B=%s' % (i,json.dumps(a,ensure_ascii=False,sort_keys=True),json.dumps(b,ensure_ascii=False,sort_keys=True)))
lines.append('')
lines.append('## 原始索引差异（因 A 多 1 条启动 window.key 而整体错位）')
for i,a,b in raw_diffs[:4]:
    lines.append('DIFF index=%d\n  A=%s\n  B=%s' % (i,json.dumps(a,ensure_ascii=False,sort_keys=True),json.dumps(b,ensure_ascii=False,sort_keys=True)))
lines.append('... 其余为同一错位，共 %d 处；对齐后仅剩上节所列差异。' % len(raw_diffs))
lines.append('')
lines.append('A 事件类型序列=%s' % [e['type'] for e in evA])
lines.append('B 事件类型序列=%s' % [e['type'] for e in evB])
write('21-cross-route-compare.txt','\n'.join(lines)+'\n')
print('\n'.join(lines[:9]))
print('RAW_DIFFS',len(raw_diffs),'ALIGNED_DIFFS',len(aligned_diffs))
raise SystemExit(0 if not aligned_diffs and not raw_diffs else 1)
