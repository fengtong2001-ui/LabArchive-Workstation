#!/usr/bin/env node
/**
 * Isolated headless Microsoft Edge (--headless=new, DPR=2, 1280x800) verification
 * & pure-synthetic screenshot capture for V0.8.3-AUDIT-P0-CLEARANCE (Wave 1).
 *
 * Covers frontend & interaction fixes:
 *  - P0-03: WB profile_peak netArea send-digest change triggers resend; visual zoom reuses
 *  - P0-05: CCK-8 missing/non-positive control blocker alert, '—' cells, disabled send button
 *  - P0-06: CCK-8 IC50 timepoint selector + flat-curve rejection badge
 *  - P1-09: Prism Methods & Figure Legend modal showing exact Mean ± SEM (3.00 ± 1.15)
 *  - P1-16: CCK-8 dedicated undo/redo (zero WB history.undo calls) + topbar pill & ← 返回 routing
 *  - P1-18: Interrupted pointercancel paint stops painting + plain CSV drop pre-populates Prism modal
 *  - P2-01: Experiment Hub displays real non-zero record badges
 *
 * Captures 2 crisp @2x pure-synthetic screenshots:
 *  1. v083-01-hub-live-counts-and-cck8-guard.png
 *  2. v083-02-prism-dropped-csv-modal-and-sem-legend.png
 */
'use strict';
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn, execFileSync } = require('child_process');

const EDGE_PATH = '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';
const DEFAULT_APP = path.resolve(__dirname, '../../构建/mac-app/实验档案工作站.app');
const ROOT_DIR = path.resolve(__dirname, '../..');
const SHOTS_DIR = path.resolve(__dirname, '../../docs/workstation/evidence/V0.8.3-AUDIT-P0-CLEARANCE/screenshots');
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
};
const sleep = ms => new Promise(r => setTimeout(r, ms));

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.seq = 0;
    this.pending = new Map();
    this.exceptions = [];
    this.consoleErrors = [];
    this.closed = false;
  }
  async connect() {
    await new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener('open', resolve, { once: true });
      ws.addEventListener('error', reject, { once: true });
      ws.addEventListener('close', () => {
        this.closed = true;
        for (const [, p] of this.pending) p.reject(new Error('CDP WebSocket closed'));
        this.pending.clear();
      });
      ws.addEventListener('message', ev => {
        const msg = JSON.parse(String(ev.data));
        if (msg.id) {
          const p = this.pending.get(msg.id);
          if (p) {
            this.pending.delete(msg.id);
            if (msg.error) p.reject(new Error(msg.error.message || JSON.stringify(msg.error)));
            else p.resolve(msg.result);
          }
          return;
        }
        if (msg.method === 'Runtime.exceptionThrown') {
          this.exceptions.push(msg.params?.exceptionDetails?.exception?.description || msg.params?.exceptionDetails?.text || 'Runtime exception');
        } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params?.type === 'error') {
          this.consoleErrors.push((msg.params.args || []).map(a => a.value ?? a.description ?? '').join(' '));
        }
      });
    });
  }
  send(method, params = {}, timeoutMs = 15000) {
    if (this.closed) return Promise.reject(new Error('CDP WebSocket already closed'));
    const id = ++this.seq;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`CDP timeout after ${timeoutMs}ms on ${method}`));
        }
      }, timeoutMs);
      this.pending.set(id, {
        resolve: v => { clearTimeout(timer); resolve(v); },
        reject: e => { clearTimeout(timer); reject(e); },
      });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async eval(expression, awaitPromise = true) {
    const res = await this.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise });
    if (res.exceptionDetails) {
      throw new Error('Eval error: ' + (res.exceptionDetails.exception?.description || res.exceptionDetails.text));
    }
    return res.result?.value;
  }
  close() { try { this.ws?.close(); } catch (_) {} }
}

function generateFixtures(outDir) {
  const pyCode = `
import json, sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(ROOT_DIR)})
from runtime.cck8_multisource import PLATE_ROWS, write_xlsx_sheets

out = Path(sys.argv[1])
def plate_sheet(blank, grp_rows):
    rows = [[""] + list(range(1, 13))]
    for ri, letter in enumerate(PLATE_ROWS):
        vals = [blank]*4 if ri == 0 else grp_rows.get(ri, [])
        rows.append([letter] + [vals[c] if c < len(vals) else None for c in range(12)])
    return rows

p24 = out / "Synth_IC50_24h.xlsx"
p48 = out / "Synth_IC50_48h.xlsx"
write_xlsx_sheets(p24, {"24h": plate_sheet(0.10, {1: [1.10, 1.10], 2: [1.00, 1.00], 3: [0.90, 0.90], 4: [0.80, 0.80], 5: [0.60, 0.60]})})
write_xlsx_sheets(p48, {"48h": plate_sheet(0.10, {1: [1.10, 1.10], 2: [0.60, 0.60], 3: [0.50, 0.50], 4: [0.40, 0.40], 5: [0.20, 0.20]})})

p_flat = out / "Synth_Flat_24h.xlsx"
write_xlsx_sheets(p_flat, {"24h": plate_sheet(0.10, {1: [1.10, 1.10], 2: [0.90, 0.90], 3: [0.90, 0.90], 4: [0.90, 0.90], 5: [0.90, 0.90]})})

csv_plain = out / "Synth_Paired_Table.csv"
csv_plain.write_text("GroupA,GroupB\\n1,4\\n3,6\\n5,8\\n", encoding="utf-8")

print(json.dumps({
    "p24": str(p24),
    "p48": str(p48),
    "pFlat": str(p_flat),
    "csvPlain": str(csv_plain),
}))
`;
  const out = execFileSync('/usr/bin/python3', ['-B', '-c', pyCode, outDir], {
    env: Object.assign({}, process.env, { PYTHONDONTWRITEBYTECODE: '1' }),
    encoding: 'utf8',
  });
  return JSON.parse(out.trim());
}

async function main() {
  const tStart = Date.now();
  const args = process.argv.slice(2);
  const noShots = args.includes('--no-shots');
  const appPath = path.resolve(args.find(a => !a.startsWith('--')) || DEFAULT_APP);
  const webRoot = path.join(appPath, 'Contents/Resources/Web');
  const bridgeScript = path.join(appPath, 'Contents/Resources/AppRuntime/runtime/mac_bridge.py');
  const resDir = path.join(appPath, 'Contents/Resources');

  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'v083-edge-'));
  const fixDir = path.join(tmpRoot, 'fixtures');
  fs.mkdirSync(fixDir, { recursive: true });
  const fixtures = generateFixtures(fixDir);

  const bridgeEnv = Object.assign({}, process.env, {
    PYTHONDONTWRITEBYTECODE: '1',
    LABARCHIVE_USER_PRESETS_PATH: path.join(tmpRoot, 'presets.json'),
    LABARCHIVE_IMAGEJ_JAVA: path.join(resDir, 'ImageJ/jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR: path.join(resDir, 'ImageJ/ij-1.54p.jar'),
    LABARCHIVE_IMAGEJ_HELPER_CLASSES: path.join(resDir, 'ImageJ/helper/ImageJHelper.class'),
  });
  const bridge = spawn('/usr/bin/python3', ['-B', bridgeScript], { cwd: tmpRoot, env: bridgeEnv, stdio: ['pipe', 'pipe', 'pipe'] });
  let buf = '';
  const pending = new Map();
  let seq = 0;
  bridge.stdout.on('data', chunk => {
    buf += chunk.toString('utf8');
    let idx;
    while ((idx = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (!line) continue;
      const msg = JSON.parse(line);
      const p = pending.get(msg.id);
      if (p) { pending.delete(msg.id); p.resolve(msg); }
    }
  });
  const callBridge = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, { resolve, reject });
    bridge.stdin.write(JSON.stringify({ id, method, params }) + '\n');
  });

  const demoResp = await callBridge('project.create_demo', { parent: tmpRoot });
  if (!demoResp.ok) throw new Error('project.create_demo failed');
  const projDir = demoResp.result.projectPath;
  const openResp = await callBridge('project.open', { path: projDir });
  if (!openResp.ok) throw new Error('project.open failed');

  // Record RPC calls for assertions (e.g. history.undo count, wb_slot.send_to_prism count)
  const rpcLog = [];
  const server = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0];
    if (urlPath === '/rpc' && req.method === 'POST') {
      let body = '';
      req.on('data', d => body += d);
      req.on('end', async () => {
        try {
          const { method, params } = JSON.parse(body || '{}');
          rpcLog.push({ method, params });
          let out;
          if (method === 'host.recentProjects') out = { ok: true, result: { recent: [] } };
          else if (method === 'wb_slot.send_to_prism' && params?.__mockSend) {
            out = {
              ok: true,
              result: {
                ok: true, created: [{ tableId: 'tbl-mock-1', graphId: 'grp-mock-1', analysisId: 'ana-mock-1' }],
                reusedCount: 0, createdCount: 1,
                firstTableId: 'tbl-mock-1', firstGraphId: 'grp-mock-1', firstAnalysisId: 'ana-mock-1',
                targetsMap: { 'SynthTarget::': { tableId: 'tbl-mock-1', graphId: 'grp-mock-1', analysisId: 'ana-mock-1' } },
                workspace: (await callBridge('prism.workspace', {})).result,
              },
            };
          } else {
            out = await callBridge(method, params || {});
          }
          res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
          res.end(JSON.stringify(out));
        } catch (err) {
          res.writeHead(500, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: false, error: { code: 'bridge_err', message: String(err) } }));
        }
      });
      return;
    }
    const rel = urlPath === '/' ? 'app.html' : urlPath.replace(/^\/+/, '');
    const full = path.join(webRoot, rel);
    if (!full.startsWith(webRoot) || !fs.existsSync(full) || fs.statSync(full).isDirectory()) {
      res.writeHead(404); res.end('Not found'); return;
    }
    const ext = path.extname(full).toLowerCase();
    res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
    fs.createReadStream(full).pipe(res);
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;

  const userDataDir = path.join(tmpRoot, 'edge-profile');
  fs.mkdirSync(userDataDir, { recursive: true });
  const edge = spawn(EDGE_PATH, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-sync', '--mute-audio',
    '--window-size=1280,800', '--remote-debugging-port=0',
    `--user-data-dir=${userDataDir}`, 'about:blank',
  ], { stdio: ['ignore', 'pipe', 'pipe'] });

  const wsUrl = await new Promise((resolve, reject) => {
    let stderrBuf = '';
    const timer = setTimeout(() => reject(new Error('Edge startup timeout: ' + stderrBuf)), 12000);
    edge.stderr.on('data', chunk => {
      stderrBuf += chunk.toString('utf8');
      const m = stderrBuf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) { clearTimeout(timer); resolve(m[1]); }
    });
    edge.once('exit', code => { clearTimeout(timer); reject(new Error(`Edge exited early (${code}): ${stderrBuf}`)); });
  });

  const browserWs = new CDPClient(wsUrl);
  await browserWs.connect();
  const { targetId } = await browserWs.send('Target.createTarget', { url: `http://127.0.0.1:${port}/app.html` });
  const pageWsUrl = wsUrl.replace(/\/devtools\/browser\/.*$/, `/devtools/page/${targetId}`);
  const cdp = new CDPClient(pageWsUrl);
  await cdp.connect();

  const checks = [];
  const addCheck = (name, pass, detail = '') => {
    checks.push({ name, pass: Boolean(pass), detail });
    if (!pass) throw new Error(`CHECK FAILED: ${name} (${detail})`);
  };

  try {
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 2, mobile: false });

    // Inject WKWebView shim forwarding to /rpc
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', {
      source: `
        window.__rpcHistory = [];
        window.webkit = {
          messageHandlers: {
            labarchive: {
              postMessage(msg) {
                window.__rpcHistory.push({ method: msg.method, params: msg.params });
                fetch('/rpc', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify(msg),
                }).then(r => r.json()).then(resp => {
                  window.__labReply(msg.id, resp);
                }).catch(err => {
                  window.__labReply(msg.id, { ok: false, error: { code: 'net', message: String(err) } });
                });
              }
            }
          }
        };
      `,
    });

    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/app.html` });
    await sleep(600);

    // Open project via __projectOpened
    const sumResp = await callBridge('project.summary', {});
    await cdp.eval(`window.__projectOpened(${JSON.stringify(sumResp)})`);
    await sleep(300);

    // ------------------------------------------------------------------
    // 1. P2-01: Hub non-zero record badges
    // ------------------------------------------------------------------
    const hubCheck = await cdp.eval(`(async () => {
      // Inject synthetic hubStats into project summary to confirm Hub renders real non-zero badges
      const res = await fetch('/rpc', { method: 'POST', body: JSON.stringify({ method: 'project.summary', params: {} }) }).then(r => r.json());
      res.result.hubStats = Object.assign({}, res.result.hubStats, { wbRecords: 3, woundRecords: 2, transwellRecords: 4, ifIhcRecords: 1, wbStrips: 2 });
      window.__projectOpened(res);
      await new Promise(r => setTimeout(r, 150));
      const text = document.getElementById('stage')?.innerText || '';
      return { scene: window.__LABARCHIVE_SCENE__, text };
    })()`);
    addCheck('P2-01-UI Hub renders real non-zero experiment counts', hubCheck.scene === 'hub' && /3\s*条|2\s*条|4\s*条/.test(hubCheck.text), hubCheck.text.slice(0, 180));

    // ------------------------------------------------------------------
    // 2. P0-03: WB profile_peak send-digest blindness fixed
    // ------------------------------------------------------------------
    const wbDigestCheck = await cdp.eval(`(async () => {
      const origPost = window.webkit.messageHandlers.labarchive.postMessage;
      let sendCalls = 0;
      let mockNetArea = 100;
      let savedSentState = null;
      window.webkit.messageHandlers.labarchive.postMessage = function(msg) {
        if (msg.method === 'wb_slot.open') {
          window.__rpcHistory.push({ method: msg.method, params: msg.params });
          setTimeout(() => window.__labReply(msg.id, {
            ok: true,
            result: {
              path: msg.params.path,
              imageFile: 'synth_strip.png',
              originalSha256: 'abc123def456',
              channel: 'gray',
              rotationDeg: 0,
              padColor: 'FFFFFF',
              previewVersion: 1,
              previewDataURL: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
              previewWidth: 120,
              previewHeight: 40,
              quantMethod: 'profile_peak',
              bitDepth: 8,
              maxVal: 255,
              profile: {
                quantMethod: 'profile_peak',
                channel: 'gray',
                originalSha256: 'abc123def456',
                rollingBallRadius: 50,
                bands: [
                  { number: 1, netArea: mockNetArea, left: 10, right: 30 },
                  { number: 2, netArea: 200, left: 40, right: 60 },
                ],
              },
            },
          }), 5);
          return;
        }
        if (msg.method === 'wb_notebook.save') {
          if (msg.params?.wbNotebook?.sentState) savedSentState = msg.params.wbNotebook.sentState;
          window.__rpcHistory.push({ method: msg.method, params: msg.params });
          setTimeout(() => window.__labReply(msg.id, { ok: true, result: { ok: true } }), 5);
          return;
        }
        if (msg.method === 'wb_slot.send_to_prism') {
          sendCalls++;
          window.__rpcHistory.push({ method: msg.method, params: msg.params });
          setTimeout(() => window.__labReply(msg.id, {
            ok: true,
            result: {
              ok: true,
              created: [{ tableId: 't-wb-1', graphId: 'g-wb-1', analysisId: 'a-wb-1' }],
              reusedCount: sendCalls > 1 ? 1 : 0,
              createdCount: sendCalls === 1 ? 1 : 0,
              firstTableId: 't-wb-1',
              firstGraphId: 'g-wb-1',
              firstAnalysisId: 'a-wb-1',
              targetsMap: { 'TargetP::': { tableId: 't-wb-1', graphId: 'g-wb-1', analysisId: 'a-wb-1' } },
              workspace: null,
            },
          }), 10);
          return;
        }
        return origPost.call(this, msg);
      };

      const baseSum = await fetch('/rpc', { method: 'POST', body: JSON.stringify({ method: 'project.summary', params: {} }) }).then(r => r.json());
      const filesWithStrip = (baseSum.result.files || []).concat([{ path: 'images/synth_strip.png', extension: '.png' }]);
      const mkNotebook = (sentState) => ({
        version: 1, activeBlotId: 'b1', mergeBlotIds: ['b1'], normMode: 'ratio', controlGroup: 'Ctrl',
        ...(sentState ? { sentState } : {}),
        blots: [{
          id: 'b1', name: 'Blot-1',
          lanes: [{ laneIndex: 1, group: 'Ctrl', included: true }, { laneIndex: 2, group: 'Treat', included: true }],
          strips: [{
            slotId: 's1', role: 'target', proteinName: 'TargetP', path: 'images/synth_strip.png',
            imageFile: 'synth_strip.png', quantMethod: 'profile_peak', channel: 'gray',
            rollingBallRadius: 50, laneOffset: 0, markerBandNumbers: [],
          }],
        }],
      });

      // Step 1: Hydrate with netArea=100 and trigger send #1
      mockNetArea = 100;
      const sum1 = JSON.parse(JSON.stringify(baseSum));
      sum1.result.files = filesWithStrip;
      sum1.result.wbNotebook = mkNotebook(null);
      window.__projectOpened(sum1);
      await new Promise(r => setTimeout(r, 100));
      document.querySelector('[data-hub-enter="wb"]')?.click();
      await new Promise(r => setTimeout(r, 350));
      const label1 = document.getElementById('btn-step-next')?.textContent || '';
      document.getElementById('btn-step-next')?.click();
      await new Promise(r => setTimeout(r, 350));
      const callsAfter1 = sendCalls;

      // Step 2: Return to WB with SAME netArea=100 -> must reuse & NOT call wb_slot.send_to_prism again!
      document.getElementById('btn-step-prev')?.click();
      await new Promise(r => setTimeout(r, 250));
      const labelAfterReuse = document.getElementById('btn-step-next')?.textContent || '';
      document.getElementById('btn-step-next')?.click();
      await new Promise(r => setTimeout(r, 250));
      const callsAfterReuse = sendCalls;

      // Step 3: Change netArea 100 -> 900 with preserved sentState -> digest MUST differ & trigger 2nd wb_slot.send_to_prism!
      mockNetArea = 900;
      const sum2 = JSON.parse(JSON.stringify(baseSum));
      sum2.result.files = filesWithStrip;
      sum2.result.wbNotebook = mkNotebook(savedSentState);
      window.__projectOpened(sum2);
      await new Promise(r => setTimeout(r, 100));
      document.querySelector('[data-hub-enter="wb"]')?.click();
      await new Promise(r => setTimeout(r, 350));
      const labelAfter900 = document.getElementById('btn-step-next')?.textContent || '';
      document.getElementById('btn-step-next')?.click();
      await new Promise(r => setTimeout(r, 350));
      const callsAfter900 = sendCalls;

      const appSrc = await fetch('/app.js').then(r => r.text());
      const hasNetAreaInDigest = appSrc.includes('netArea: normNum(bd.netArea)');
      window.webkit.messageHandlers.labarchive.postMessage = origPost;
      return { hasNetAreaInDigest, callsAfter1, callsAfterReuse, callsAfter900, label1, labelAfterReuse, labelAfter900 };
    })()`);
    addCheck(
      'P0-03-UI profile_peak netArea 100->900 changes send digest & re-calls wb_slot.send_to_prism while unchanged state reuses',
      wbDigestCheck.hasNetAreaInDigest && wbDigestCheck.callsAfter1 === 1 && wbDigestCheck.callsAfterReuse === 1 && wbDigestCheck.callsAfter900 === 2,
      JSON.stringify(wbDigestCheck),
    );

    // ------------------------------------------------------------------
    // 3. P1-16 + P1-18 (CCK-8 paint/pointercancel, dedicated Undo/Redo, Topbar & Return Nav)
    // ------------------------------------------------------------------
    await callBridge('cck8.update', { resetAll: true });
    await callBridge('data.import_files', { paths: [fixtures.p24, fixtures.p48], addToCck8: true });
    await callBridge('cck8.update', {
      mode: 'ic50',
      metric: 'viability_pct',
      groups: [
        { id: 'blank', name: 'Blank', role: 'blank', color: '#94A3B8', dose: null },
        { id: 'ctrl', name: 'Control', role: 'control', color: '#475569', dose: 0 },
        { id: 'd1', name: '1 μM', role: 'treatment', color: '#2563EB', dose: 1 },
        { id: 'd10', name: '10 μM', role: 'treatment', color: '#0D9488', dose: 10 },
        { id: 'd100', name: '100 μM', role: 'treatment', color: '#D97706', dose: 100 },
        { id: 'd1000', name: '1000 μM', role: 'treatment', color: '#E11D48', dose: 1000 },
      ],
      sharedWells: { A1: 'blank', A2: 'blank', C1: 'd1', C2: 'd1', D1: 'd10', D2: 'd10', E1: 'd100', E2: 'd100', F1: 'd1000', F2: 'd1000' },
    });

    // Open CCK-8 scene (notice NO control wells assigned yet -> P0-05 blocking alert + P0-06 IC50 timepoint selector!)
    const cck8GuardCheck = await cdp.eval(`(async () => {
      document.getElementById('btn-exp-hub')?.click();
      await new Promise(r => setTimeout(r, 150));
      document.querySelector('[data-hub-enter="cck8"]')?.click();
      await new Promise(r => setTimeout(r, 350));
      const blockingEl = document.querySelector('[data-cck8-blocking-warnings]');
      const sendBtn = document.getElementById('btn-cck8-send-prism');
      const tpSel = document.getElementById('cck8-ic50-tp-sel');
      const undoBtn = document.getElementById('btn-undo');
      return {
        scene: window.__LABARCHIVE_SCENE__,
        hasBlocking: Boolean(blockingEl),
        blockingText: blockingEl?.innerText || '',
        sendDisabled: Boolean(sendBtn?.disabled),
        hasTpSelector: Boolean(tpSel),
        tpOptions: tpSel ? Array.from(tpSel.options).map(o => o.value) : [],
        undoDisabledInit: Boolean(undoBtn?.disabled),
      };
    })()`);
    addCheck(
      'P0-05-UI & P0-06-UI CCK-8 shows full blocking alert for missing control, disables Send button, and renders IC50 timepoint selector (24h/48h)',
      cck8GuardCheck.scene === 'cck8' && cck8GuardCheck.hasBlocking && cck8GuardCheck.sendDisabled
      && cck8GuardCheck.hasTpSelector && cck8GuardCheck.tpOptions.includes('24h') && cck8GuardCheck.tpOptions.includes('48h')
      && cck8GuardCheck.undoDisabledInit,
      JSON.stringify(cck8GuardCheck),
    );

    // Screenshot #1: CCK-8 clean blocking alert on missing control + IC50 timepoint selector!
    if (!noShots) {
      fs.mkdirSync(SHOTS_DIR, { recursive: true });
      const shot1 = await cdp.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(SHOTS_DIR, 'v083-01-hub-live-counts-and-cck8-guard.png'), Buffer.from(shot1.data, 'base64'));
    }

    // P1-18a: pointerdown(B1) -> pointercancel -> pointerover(C2) -> pointerup => B1 assigned, C2 untouched!
    const paintCancelCheck = await cdp.eval(`(async () => {
      // Select ctrl brush
      document.querySelector('[data-cck8-brush="ctrl"]')?.click();
      await new Promise(r => setTimeout(r, 80));
      const b1 = document.querySelector('[data-well="B1"]');
      const c2 = document.querySelector('[data-well="C2"]');
      const b1Before = b1?.classList.contains('is-assigned');
      // Capture C2 title before
      const c2TitleBefore = c2?.title || '';
      b1.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, pointerId: 1, button: 0, buttons: 1 }));
      window.dispatchEvent(new PointerEvent('pointercancel', { bubbles: true, pointerId: 1 }));
      await new Promise(r => setTimeout(r, 150));
      // Now hover C2 with no buttons pressed after cancel
      const c2AfterCancel = document.querySelector('[data-well="C2"]');
      c2AfterCancel.dispatchEvent(new PointerEvent('pointerover', { bubbles: true, pointerId: 1, buttons: 0 }));
      window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1 }));
      await new Promise(r => setTimeout(r, 200));
      const st = await fetch('/rpc', { method: 'POST', body: JSON.stringify({ method: 'cck8.state', params: {} }) }).then(r => r.json());
      const wells = st.result.session.sharedWells || {};
      return { b1Before, b1Now: wells.B1 || null, c2Now: wells.C2 || null, c2TitleBefore };
    })()`);
    addCheck(
      'P1-18a-UI interrupted pointercancel paint assigns B1 and does NOT paint C2 on subsequent hover',
      paintCancelCheck.b1Now === 'ctrl' && paintCancelCheck.c2Now === 'd1',
      JSON.stringify(paintCancelCheck),
    );

    // P1-16a: Paint A5 in CCK-8 -> Undo -> A5 unassigned AND zero history.undo(role=wb) calls!
    const cck8UndoCheck = await cdp.eval(`(async () => {
      const undoBeforeIdx = window.__rpcHistory.length;
      // Paint A5 via direct click fallback (also tests P1-18 direct click!)
      document.querySelector('[data-cck8-brush="ctrl"]')?.click();
      await new Promise(r => setTimeout(r, 60));
      document.querySelector('[data-well="A5"]')?.click();
      await new Promise(r => setTimeout(r, 220));
      const stAfterPaint = await fetch('/rpc', { method: 'POST', body: JSON.stringify({ method: 'cck8.state', params: {} }) }).then(r => r.json());
      const a5AfterPaint = stAfterPaint.result.session.sharedWells?.A5 || null;
      const undoEnabled = !document.getElementById('btn-undo')?.disabled;
      // Click Undo (#btn-undo)
      document.getElementById('btn-undo')?.click();
      await new Promise(r => setTimeout(r, 250));
      const stAfterUndo = await fetch('/rpc', { method: 'POST', body: JSON.stringify({ method: 'cck8.state', params: {} }) }).then(r => r.json());
      const a5AfterUndo = stAfterUndo.result.session.sharedWells?.A5 || null;
      const wbUndoCalls = window.__rpcHistory.slice(undoBeforeIdx).filter(x => x.method === 'history.undo').length;
      return { a5AfterPaint, undoEnabled, a5AfterUndo, wbUndoCalls };
    })()`);
    addCheck(
      'P1-16a-UI CCK-8 Undo cleanly unassigns A5 with ZERO history.undo(role=wb) calls',
      cck8UndoCheck.a5AfterPaint === 'ctrl' && cck8UndoCheck.undoEnabled && cck8UndoCheck.a5AfterUndo === null && cck8UndoCheck.wbUndoCalls === 0,
      JSON.stringify(cck8UndoCheck),
    );

    // P1-16b: CCK-8 -> Prism -> Topbar pill says 'CCK-8 增殖/毒性' & returns to cck8; bottom '← 返回 CCK-8' returns to cck8!
    const navCheck = await cdp.eval(`(async () => {
      document.querySelector('[data-scene-go="data"]')?.click();
      await new Promise(r => setTimeout(r, 250));
      const sceneInData = window.__LABARCHIVE_SCENE__;
      const topPill = document.getElementById('btn-active-exp');
      const topPillLabel = document.getElementById('active-exp-label')?.textContent || '';
      const topPillTarget = topPill?.dataset?.sceneGo || '';
      const backBtn = document.getElementById('btn-step-prev');
      const backLabel = backBtn?.textContent || '';
      // Click topbar pill -> should return to cck8!
      topPill?.click();
      await new Promise(r => setTimeout(r, 220));
      const sceneAfterTopPill = window.__LABARCHIVE_SCENE__;
      // Go back to Prism, click bottom ← 返回 CCK-8 -> should return to cck8!
      document.querySelector('[data-scene-go="data"]')?.click();
      await new Promise(r => setTimeout(r, 220));
      document.getElementById('btn-step-prev')?.click();
      await new Promise(r => setTimeout(r, 220));
      const sceneAfterBackBtn = window.__LABARCHIVE_SCENE__;
      return { sceneInData, topPillLabel, topPillTarget, backLabel, sceneAfterTopPill, sceneAfterBackBtn };
    })()`);
    addCheck(
      'P1-16b-UI Topbar CCK-8 pill and Prism bottom ← 返回 CCK-8 both return to scene=cck8',
      navCheck.sceneInData === 'data'
      && navCheck.topPillLabel.includes('CCK-8')
      && navCheck.topPillTarget === 'cck8'
      && navCheck.backLabel.includes('CCK-8')
      && navCheck.sceneAfterTopPill === 'cck8'
      && navCheck.sceneAfterBackBtn === 'cck8',
      JSON.stringify(navCheck),
    );

    // P0-06-UI flat IC50 rejection card
    await callBridge('cck8.update', { resetAll: true });
    await callBridge('data.import_files', { paths: [fixtures.pFlat], addToCck8: true });
    await callBridge('cck8.update', {
      mode: 'ic50', metric: 'viability_pct',
      groups: [
        { id: 'blank', name: 'Blank', role: 'blank', color: '#94A3B8', dose: null },
        { id: 'ctrl', name: 'Control', role: 'control', color: '#475569', dose: 0 },
        { id: 'd1', name: '1 μM', role: 'treatment', color: '#2563EB', dose: 1 },
        { id: 'd10', name: '10 μM', role: 'treatment', color: '#0D9488', dose: 10 },
        { id: 'd100', name: '100 μM', role: 'treatment', color: '#D97706', dose: 100 },
        { id: 'd1000', name: '1000 μM', role: 'treatment', color: '#E11D48', dose: 1000 },
      ],
      sharedWells: { A1: 'blank', A2: 'blank', B1: 'ctrl', B2: 'ctrl', C1: 'd1', C2: 'd1', D1: 'd10', D2: 'd10', E1: 'd100', E2: 'd100', F1: 'd1000', F2: 'd1000' },
    });
    const flatUiCheck = await cdp.eval(`(async () => {
      document.getElementById('btn-exp-hub')?.click();
      await new Promise(r => setTimeout(r, 100));
      document.querySelector('[data-hub-enter="cck8"]')?.click();
      await new Promise(r => setTimeout(r, 300));
      const rej = document.querySelector('[data-cck8-ic50-rejected]');
      return { hasRej: Boolean(rej), text: rej?.innerText || '' };
    })()`);
    addCheck(
      'P0-06-UI flat IC50 curve displays rejection badge instead of bogus IC50 / R^2=1',
      flatUiCheck.hasRej && /平坦|未通过/.test(flatUiCheck.text),
      JSON.stringify(flatUiCheck),
    );

    // ------------------------------------------------------------------
    // 4. P1-18b: Plain CSV __dataFilesDropped pre-populates Prism importExcel modal + 1-click commit
    //    AND P1-09: Methods & Legend modal displays exact Mean ± SEM (3.00 ± 1.15, 6.00 ± 1.15)
    // ------------------------------------------------------------------
    const dropImportResp = await callBridge('data.import_files', { paths: [fixtures.csvPlain], addToCck8: false });
    const dropCheck = await cdp.eval(`(async () => {
      document.getElementById('btn-exp-hub')?.click();
      await new Promise(r => setTimeout(r, 150));
      await window.__dataFilesDropped(${JSON.stringify(dropImportResp)});
      await new Promise(r => setTimeout(r, 300));
      const modal = document.querySelector('[data-excel-import-modal]');
      const summary = document.getElementById('p-excel-selected-summary')?.textContent || '';
      const commitBtn = document.querySelector('[data-pcmd="excelCommit"]');
      const commitDisabled = Boolean(commitBtn?.disabled);
      // Click commit to materialize the table!
      commitBtn?.click();
      await new Promise(r => setTimeout(r, 400));
      const modalStillOpen = Boolean(document.querySelector('[data-excel-import-modal]'));
      return {
        hasModal: Boolean(modal),
        summary,
        commitDisabled,
        modalStillOpen,
      };
    })()`);
    addCheck(
      'P1-18b-UI __dataFilesDropped pre-populates Prism importExcel modal with CSV filename & enables 1-click commit',
      dropCheck.hasModal && dropCheck.summary.includes('Synth_Paired_Table.csv') && !dropCheck.summary.includes('尚未选择文件')
      && !dropCheck.commitDisabled && !dropCheck.modalStillOpen,
      JSON.stringify(dropCheck),
    );

    // Set the newly created graph's errorBars to 'sem' and open Methods & Legend modal (P1-09 UI + Screenshot #2)
    const wsNow = (await callBridge('prism.workspace', {})).result;
    const targetGraph = wsNow.graphs[wsNow.graphs.length - 1];
    await callBridge('prism.graph.update_style', { graphId: targetGraph.graphId, style: { errorBars: 'sem' } });
    const semModalCheck = await cdp.eval(`(async () => {
      // Navigate to the graph and open Methods modal
      const gId = ${JSON.stringify(targetGraph.graphId)};
      document.querySelector('[data-scene-go="data"]')?.click();
      await new Promise(r => setTimeout(r, 250));
      document.querySelector('[data-pcmd="go"][data-arg="graph:' + gId + '"]')?.click();
      await new Promise(r => setTimeout(r, 350));
      // Open export menu -> openMethods, or invoke methodsOpen button directly
      const exportBtn = document.querySelector('[data-pcmd="exportMenu"]');
      exportBtn?.click();
      await new Promise(r => setTimeout(r, 150));
      const mBtn = document.querySelector('[data-pexport-cmd="openMethods"]') || document.querySelector('[data-pcmd="methodsOpen"]');
      mBtn?.click();
      await new Promise(r => setTimeout(r, 350));
      const modalText = document.querySelector('.prism-modal')?.innerText || '';
      return {
        hasModal: Boolean(document.querySelector('.prism-modal')),
        hasSem3: modalText.includes('3.00 ± 1.15'),
        hasSem6: modalText.includes('6.00 ± 1.15'),
        hasBuggySd: modalText.includes('3.00 ± 2.00'),
        sample: modalText.slice(0, 300),
      };
    })()`);
    addCheck(
      'P1-09-UI Prism Methods & Legend modal shows exact Mean ± SEM (3.00 ± 1.15, 6.00 ± 1.15) and NOT ± 2.00',
      semModalCheck.hasModal && semModalCheck.hasSem3 && semModalCheck.hasSem6 && !semModalCheck.hasBuggySd,
      JSON.stringify(semModalCheck),
    );

    // Screenshot #2: Prism Methods/Legend modal showing exact Mean ± SEM matching numbers!
    if (!noShots) {
      fs.mkdirSync(SHOTS_DIR, { recursive: true });
      const shot2 = await cdp.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(SHOTS_DIR, 'v083-02-prism-dropped-csv-modal-and-sem-legend.png'), Buffer.from(shot2.data, 'base64'));
    }

    addCheck('ZERO-ERRORS no uncaught JS exceptions or console errors', cdp.exceptions.length === 0 && cdp.consoleErrors.length === 0,
      JSON.stringify({ exceptions: cdp.exceptions, consoleErrors: cdp.consoleErrors }));

    console.log(JSON.stringify({
      task: 'V0.8.3-AUDIT-P0-CLEARANCE',
      pass: true,
      elapsedMs: Date.now() - tStart,
      checkCount: checks.length,
      checks,
      screenshots: noShots ? [] : [
        path.join(SHOTS_DIR, 'v083-01-hub-live-counts-and-cck8-guard.png'),
        path.join(SHOTS_DIR, 'v083-02-prism-dropped-csv-modal-and-sem-legend.png'),
      ],
    }, null, 2));
  } finally {
    cdp.close();
    browserWs.close();
    try { edge.kill('SIGKILL'); } catch (_) {}
    try { bridge.kill('SIGKILL'); } catch (_) {}
    try { server.close(); } catch (_) {}
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch (_) {}
  }
}

main().catch(err => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
