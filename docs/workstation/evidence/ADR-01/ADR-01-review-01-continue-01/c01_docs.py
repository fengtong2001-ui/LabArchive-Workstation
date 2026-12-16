#!/usr/bin/env python3
import hashlib, re, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
cand=ROOT/'experiments/ADR-01/00-CANDIDATES.md'
adr=ROOT/'experiments/ADR-01/ADR-01-DECISION.md'
mat=ROOT/'docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03/CAPABILITY-MATRIX.md'
spec=ROOT/'experiments/ADR-01/spec/adr01-spec-v1.md'
texts={p.name:p.read_text(encoding='utf-8') for p in (cand,adr,mat,spec)}
res=[]
def chk(name, ok, detail=''):
    res.append((bool(ok),name,detail))
    return bool(ok)
def has(t,*terms):
    return all(x in t for x in terms)
c=texts['00-CANDIDATES.md']; a=texts['ADR-01-DECISION.md']; m=texts['CAPABILITY-MATRIX.md']; s=texts['adr01-spec-v1.md']
chk('candidates.sections', all(x in c for x in ['## 1.','## 2. 候选路线','## 3. 同一逻辑数据','## 4. 兼容策略','## 5. 迁移与退出策略']))
chk('candidates.two_real_routes', has(c,'Swift + WKWebView','Tauri','原生 AppKit') and 'B\'' in c)
chk('candidates.not_shell_swap', has(c,'同宿主换壳') or has(c,'不算换壳'))
chk('candidates.route_exit_and_trial_exit', has(c,'路线级退出') and has(c,'删除 `experiments/ADR-01/`'))
chk('candidates.pre_impl_note', has(c,'实现前记录'))
chk('adr.recommendation_finite', has(a,'建议（有限路线）') and has(a,'不构成生产发布') and has(a,'不阻断 ADR-02'))
chk('adr.no_premature_release', has(a,'未验','办公引擎','Windows','人工 UI'))
chk('adr.s05_gate', has(a,'第 05 节准入','硬门槛','不上传原始内容','可隔离写入'))
chk('adr.weights', has(a,'保真度','30','可联动','25','交互','20','性能','15','维护成本','10','85.00','75.00'))
chk('adr.hardware_software_samples', has(a,'macOS 27.2.1','Apple M4','N=30','Apple Swift 6.4','cargo 1.98.1'))
chk('adr.second_platform_risk', has(a,'第二平台风险','Windows','WebView2','WinUI','WIN-01'))
chk('adr.native_bridge_boundary', has(a,'原生桥边界','HostApp.swift','host.rs','AdrCore.swift','adr_core.rs'))
chk('adr.min_file_auth', has(a,'最小文件授权','--root','--open','唯一写盘路径','save'))
chk('adr.offline_proof', has(a,'sandbox-exec','deny network*','CONNECT_OK','CONNECT_FAIL'))
chk('adr.resource_release', has(a,'资源释放与关窗顺序','isReleasedWhenClosed=false','stopLoading','CloseRequested'))
chk('adr.engine_swap_drill', has(a,'宿主桥','撤换演练','ADR-02','未做'))
chk('adr.failure_rollback', has(a,'失败回退','失败回退与重开条件','停用其写入路径'))
chk('adr.license_pending', has(a,'许可','公证','Developer ID','Apache-2.0','法务'))
chk('adr.ui_gap_s28', has(a,'录屏','三档','可访问性','第 28 节'))
chk('adr.b_prime_untested', has(a,"B'",'未实现、未测'))
chk('adr.spec_shared', has(s,'窗口标题必须显示文件名、docKey 与 fingerprint 前 8 位','keyWindow','deny network*','torn'))
chk('matrix.all_rows', all(x in m for x in ['离线从源独立构建两目标','并行双实例','冷启动至可操作','关窗、释放与重开恢复草稿','实际断网沙箱启动','身份错配拒绝提交','峰值内存','可分发体积与动态依赖','原生桥/平台 API 边界','第二平台（Windows）','真实办公引擎','录屏','分发给最终用户','备选原生 AppKit']))
chk('matrix.unverified_marked', has(m,'| 24 | 第二平台（Windows）宿主可行性 | UNTESTED | UNTESTED |')
    and has(m,'| 25 | 真实办公引擎/真实 XLSX/DOCX/PPTX 保真与联动 | UNTESTED | UNTESTED |')
    and has(m,'UNTESTED/LIMITED') and has(m,'| 28 | 备选原生 AppKit 路线 B\' | 未启用 | 未启用 |'))
chk('matrix.states_pass_for_runtime', has(m,'| 6 | 冷启动至可操作（N=30，P95 第 29 样本） | PASS | PASS |'))
# static dedicated API scope: only host adapters/shared bridge mention platform APIs; core no hits (boundary step duplicates)
for rel,terms in [('experiments/ADR-01/route-a-wkwebview/HostApp.swift',['NSApplication','WKWebView']),('experiments/ADR-01/route-b-tauri/src/host.rs',['tauri::','NSApplication'])]:
    t=(ROOT/rel).read_text(); chk('adapter_api_'+Path(rel).stem, all(x in t for x in terms))
chk('shared_page_bridge_limited', 'adrPost' in (ROOT/'experiments/ADR-01/shared-web/bridge.js').read_text())
lines=['# 文档、能力矩阵与边界独立审计（本会话）',
       '文件：experiments/ADR-01/00-CANDIDATES.md sha256=%s' % hashlib.sha256(cand.read_bytes()).hexdigest(),
       '文件：experiments/ADR-01/ADR-01-DECISION.md sha256=%s' % hashlib.sha256(adr.read_bytes()).hexdigest(),
       '文件：docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03/CAPABILITY-MATRIX.md sha256=%s' % hashlib.sha256(mat.read_bytes()).hexdigest(),
       '文件：experiments/ADR-01/spec/adr01-spec-v1.md sha256=%s' % hashlib.sha256(spec.read_bytes()).hexdigest(), '']
for ok,n,d in res: lines.append('%s\t%s\t%s' % ('PASS' if ok else 'FAIL', n, d))
lines += ['', '运行时注记（与文档声明对照）：',
          'CAPABILITY-MATRIX 第 6 项与 ADR 第 14 节声称两路线启动激活对齐、可操作 30/30；本会话解锁 Aqua 会话独立实测 B 直接启动 N=30 可操作 0/30（app.ready keyWindow="" appActive=false），A 30/30，见 18-measure-startup.txt 与 21-cross-route-compare.txt。',
          'OBS：窗口标题 payload 与 Info 仍为 文件名 · docKey，未含规格第 2 节要求的 fingerprint 前 8 位（本会话 10/16 窗口事件复核，与上一轮 OBS-ADR01-R01 一致）。',
          'LIM：候选文件宣称“实现前记录”，文件未纳入版本控制，无法独立证明写作时序。']
(HERE/'22-static-doc-audit.txt').write_text('\n'.join(lines)+'\n')
for ok,n,d in res: print('PASS' if ok else 'FAIL',n,d)
print('TOTAL', sum(1 for ok,_,_ in res if ok),'/',len(res))
raise SystemExit(0 if all(ok for ok,_,_ in res) else 1)
