#!/usr/bin/env node
/**
 * Isolated headless Microsoft Edge (--headless=new, DPR=2, 1280x800 & 1180x760)
 * verification for V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE (v0.8.0 build 50).
 *
 * Verifies:
 *  1. Image #1 Critical Bug Fixes:
 *     - Threshold mask alignment on large 1344x1096 synthetic wound image:
 *       #threshold-mask-img bounding rect matches #wb-image within <= 1px on all 4 edges!
 *     - Zero duplicate header row ("记录编号"/"实验模式") in Spatial 测量记录 table!
 *  2. Experiment-Centric Project Hub (实验大厅):
 *     - Opening a project lands on scene === 'hub' showing all 3 clean categories
 *       (图像定量 4 项 / 酶标仪与表格 2 项 / Prism 汇总中心), zero overflow at 1280x800 & 1180x760,
 *       1-click entry into Wound / CCK-8 / Prism & 1-click return via #btn-exp-hub!
 *  3. CCK-8 Multi-File / Multi-Timepoint Excel E2E in Browser:
 *     - Batch imports 4 real .xlsx files (0h, 24h, 48h, 72h), renders all 4 source cards +
 *       8x12 interactive 96-well plate grid, assigns Blank/Control/Low/High wells with shared
 *       layout, computes multi-timepoint proliferation summary, clicks「一键生成 Prism 数据表与科研图 →」,
 *       verifies Prism SVG renders cleanly with all 4 timepoints!
 *  4. Universal Multi-File Excel/CSV Import in Prism:
 *     - Opens Prism's「导入 Excel/CSV」modal, imports 2 CSV files with timepoint_merge strategy,
 *       and verifies new grouped Prism table renders cleanly!
 *  5. Zero JS exceptions & zero console errors throughout!
 *
 * Captures 5 crisp high-DPI (@2x) pure-synthetic PNG screenshots in:
 *   docs/workstation/evidence/V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE/screenshots/
 */
'use strict';
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const zlib = require('zlib');
const { spawn, execFileSync } = require('child_process');

const EDGE_PATH = '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';
const DEFAULT_APP = path.resolve(__dirname, '../../构建/mac-app/实验档案工作站.app');
const ROOT_DIR = path.resolve(__dirname, '../..');
const SHOTS_DIR = path.resolve(__dirname, '../../docs/workstation/evidence/V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE/screenshots');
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
    this.closeReason = '';
  }
  _rejectAllPending(reason) {
    for (const [id, p] of this.pending.entries()) {
      this.pending.delete(id);
      p.reject(new Error(`CDP WebSocket closed (${reason}) while awaiting command ${id}`));
    }
  }
  async connect() {
    await new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener('open', resolve, { once: true });
      ws.addEventListener('error', reject, { once: true });
      ws.addEventListener('close', ev => {
        this.closed = true;
        this._rejectAllPending(this.closeReason || `code=${ev?.code ?? 'unknown'}`);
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
        if (msg.method === 'Inspector.detached') {
          this.closed = true;
          this.closeReason = msg.params?.reason || 'Inspector.detached';
          this._rejectAllPending(this.closeReason);
        } else if (msg.method === 'Runtime.exceptionThrown') {
          this.exceptions.push(msg.params?.exceptionDetails?.exception?.description || msg.params?.exceptionDetails?.text || 'Runtime exception');
        } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params?.type === 'error') {
          this.consoleErrors.push((msg.params.args || []).map(a => a.value ?? a.description ?? '').join(' '));
        }
      });
    });
  }
  send(method, params = {}, timeoutMs = 15000) {
    const id = ++this.seq;
    if (this.closed || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      const why = this.closeReason ? `, reason=${this.closeReason}` : '';
      return Promise.reject(new Error(`CDP WebSocket not open (readyState=${this.ws?.readyState}${why}) on ${method} (id=${id})`));
    }
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`CDP timeout after ${timeoutMs}ms on ${method} (id=${id})`));
        }
      }, timeoutMs);
      this.pending.set(id, {
        resolve: v => { clearTimeout(timer); resolve(v); },
        reject: e => { clearTimeout(timer); reject(e); },
      });
      try {
        this.ws.send(JSON.stringify({ id, method, params }));
      } catch (err) {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(err);
      }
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

function encodeGrayPng(w, h, raw) {
  const crcTab = [];
  for (let n = 0; n < 256; n++) {
    let k = n;
    for (let j = 0; j < 8; j++) k = (k & 1) ? (0xedb88320 ^ (k >>> 1)) : (k >>> 1);
    crcTab[n] = k >>> 0;
  }
  const crc = b => { let k = 0xffffffff; for (const x of b) k = crcTab[(k ^ x) & 255] ^ (k >>> 8); return (k ^ 0xffffffff) >>> 0; };
  const chunk = (t, data) => {
    const ty = Buffer.from(t), len = Buffer.alloc(4);
    len.writeUInt32BE(data.length, 0);
    const c = Buffer.alloc(4);
    c.writeUInt32BE(crc(Buffer.concat([ty, data])), 0);
    return Buffer.concat([len, ty, data, c]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8; ihdr[9] = 0;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw, { level: 1 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

function makeLargeWoundPng1344x1096() {
  // Large 1344x1096 synthetic cell scratch image (same large aspect/size that triggered the 52vh mask bug!)
  const w = 1344, h = 1096;
  const raw = Buffer.alloc((w + 1) * h);
  for (let y = 0; y < h; y++) {
    const rowOff = y * (w + 1);
    raw[rowOff] = 0;
    const wave = Math.round(28 * Math.sin(y / 90));
    const gapLeft = 490 + wave;
    const gapRight = 850 + wave;
    for (let x = 0; x < w; x++) {
      let v;
      if (x >= gapLeft && x <= gapRight) {
        // Bright cell-free scratch wound channel
        v = 232 + (((x * 7 + y * 13) & 7) - 3);
      } else {
        // Dense dark cell monolayer on left & right flanks
        const cellTex = ((Math.sin(x / 11) * Math.cos(y / 11)) * 28) | 0;
        v = Math.max(40, Math.min(130, 82 + cellTex));
      }
      raw[rowOff + 1 + x] = v;
    }
  }
  return encodeGrayPng(w, h, raw);
}

function generateFourCck8XlsxFiles(outDir) {
  const pyCode = `
import json, sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(ROOT_DIR)})
from runtime.cck8_multisource import PLATE_ROWS, write_xlsx_sheets

out_dir = Path(sys.argv[1])
specs = {
  "0h":  {"blank": 0.082, "ctrl": [0.285,0.291,0.280,0.288], "low": [0.284,0.281,0.287,0.283], "mid": [0.283,0.279,0.286,0.282], "high": [0.281,0.284,0.278,0.282]},
  "24h": {"blank": 0.085, "ctrl": [0.562,0.574,0.558,0.568], "low": [0.512,0.506,0.518,0.510], "mid": [0.448,0.442,0.455,0.446], "high": [0.372,0.366,0.378,0.370]},
  "48h": {"blank": 0.081, "ctrl": [0.985,1.005,0.978,0.994], "low": [0.835,0.822,0.846,0.831], "mid": [0.682,0.674,0.691,0.679], "high": [0.495,0.486,0.504,0.492]},
  "72h": {"blank": 0.084, "ctrl": [1.545,1.568,1.538,1.556], "low": [1.218,1.204,1.230,1.214], "mid": [0.915,0.902,0.928,0.910], "high": [0.618,0.608,0.626,0.614]},
}
paths = []
for tp, sp in specs.items():
    rows = [
        ["BioTek Synergy HTX", None, "CCK-8 Assay 450nm"],
        ["Timepoint", tp, "Wavelength", "450 nm"],
        [],
        [""] + list(range(1, 13)),
    ]
    rmap = {
        "A": [sp["blank"] + i*0.001 for i in range(4)],
        "B": sp["ctrl"],
        "C": sp["low"],
        "D": sp["mid"],
        "E": sp["high"],
    }
    for letter in PLATE_ROWS:
        vs = rmap.get(letter, [])
        rows.append([letter] + [round(vs[c], 4) if c < len(vs) else None for c in range(12)])
    p = out_dir / f"CCK8_{tp}.xlsx"
    write_xlsx_sheets(p, {"OD450": rows})
    paths.append(str(p))
print(json.dumps(paths))
`;
  const out = execFileSync('/usr/bin/python3', ['-B', '-c', pyCode, outDir], {
    env: Object.assign({}, process.env, { PYTHONDONTWRITEBYTECODE: '1' }),
    encoding: 'utf8',
  });
  return JSON.parse(out.trim());
}

async function main() {
  const args = process.argv.slice(2);
  const noShots = args.includes('--no-shots');
  const appPath = path.resolve(args.find(a => !a.startsWith('--')) || DEFAULT_APP);
  const webRoot = path.join(appPath, 'Contents/Resources/Web');
  const bridgeScript = path.join(appPath, 'Contents/Resources/AppRuntime/runtime/mac_bridge.py');
  const resDir = path.join(appPath, 'Contents/Resources');

  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'v080-edge-'));
  const xlsxDir = path.join(tmpRoot, 'cck8-xlsx');
  fs.mkdirSync(xlsxDir, { recursive: true });
  const cck8Paths = generateFourCck8XlsxFiles(xlsxDir);
  const csvA = path.join(xlsxDir, 'MultiSrc_24h.csv');
  const csvB = path.join(xlsxDir, 'MultiSrc_48h.csv');
  fs.writeFileSync(csvA, 'Control,Treatment\n12.4,18.6\n11.9,19.2\n12.8,18.9\n', 'utf8');
  fs.writeFileSync(csvB, 'Control,Treatment\n13.1,26.4\n12.7,27.1\n13.4,26.8\n', 'utf8');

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
  if (!demoResp.ok) throw new Error('project.create_demo failed: ' + JSON.stringify(demoResp));
  const projDir = demoResp.result.projectPath;
  fs.writeFileSync(path.join(projDir, 'images', 'Wound_1344x1096_0h.png'), makeLargeWoundPng1344x1096());
  const openResp = await callBridge('project.open', { path: projDir });
  if (!openResp.ok) throw new Error('project.open failed: ' + JSON.stringify(openResp));

  // Local HTTP server serving packaged Web + RPC proxy + test hook injection
  const server = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0];
    if (urlPath === '/rpc' && req.method === 'POST') {
      let body = '';
      req.on('data', c => body += c);
      req.on('end', async () => {
        try {
          const { method, params } = JSON.parse(body || '{}');
          const out = await callBridge(method, params || {});
          res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
          res.end(JSON.stringify(out));
        } catch (err) {
          res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
          res.end(JSON.stringify({ ok: false, error: { message: String(err) } }));
        }
      });
      return;
    }
    const rel = urlPath === '/' ? 'app.html' : urlPath.replace(/^\/+/, '');
    const filePath = path.join(webRoot, rel);
    if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404); res.end('Not found'); return;
    }
    const ext = path.extname(filePath).toLowerCase();
    let payload = fs.readFileSync(filePath);
    if (rel === 'app.html') {
      const shim = `<script>
        window.__MAC_APP_TEST_HOOK__ = h => { window.__edgeHook = h; };
        window.webkit = { messageHandlers: { labarchive: { postMessage(msg) {
          fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method: msg.method, params: msg.params || {} }) })
            .then(r => r.json())
            .then(resp => window.__labReply && window.__labReply(msg.id, resp))
            .catch(err => window.__labReply && window.__labReply(msg.id, { id: msg.id, ok: false, error: { message: String(err) } }));
        } } } };
      </script>`;
      payload = Buffer.from(payload.toString('utf8').replace('<head>', '<head>' + shim), 'utf8');
    }
    res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
    res.end(payload);
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;

  const userDataDir = path.join(tmpRoot, 'edge-profile');
  const edge = spawn(EDGE_PATH, [
    '--headless=new', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
    '--remote-debugging-port=0', `--user-data-dir=${userDataDir}`,
    '--window-size=1280,800', 'about:blank',
  ], { stdio: ['ignore', 'pipe', 'pipe'] });

  let wsUrl = '';
  const wsPromise = new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error('Edge DevTools WS URL timeout')), 12000);
    const onData = d => {
      const m = String(d).match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) { clearTimeout(t); resolve(m[1]); }
    };
    edge.stderr.on('data', onData);
    edge.stdout.on('data', onData);
  });

  const checks = [];
  const assertCheck = (cond, name, detail = '') => {
    if (!cond) throw new Error(`CHECK FAILED: ${name} | ${detail}`);
    checks.push({ name, pass: true, detail });
  };
  let cdp = null;
  const tStart = Date.now();
  try {
    wsUrl = await wsPromise;
    const listUrl = wsUrl.replace(/^ws:/, 'http:').replace(/\/devtools\/browser\/.*$/, '/json/list');
    const targets = await (await fetch(listUrl)).json();
    const pageTarget = targets.find(x => x.type === 'page') || targets[0];
    cdp = new CDPClient(pageTarget.webSocketDebuggerUrl);
    await cdp.connect();
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 2, mobile: false });

    const saveShot = async filename => {
      if (noShots) return;
      fs.mkdirSync(SHOTS_DIR, { recursive: true });
      const { data } = await cdp.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(SHOTS_DIR, filename), Buffer.from(data, 'base64'));
    };
    const waitFor = async (expr, timeoutMs = 8000, label = expr) => {
      const t0 = Date.now();
      while (Date.now() - t0 < timeoutMs) {
        if (await cdp.eval(`Boolean(${expr})`)) return;
        await sleep(45);
      }
      throw new Error(`waitFor timeout (${label})`);
    };

    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/app.html` });
    await waitFor('!!window.__edgeHook', 8000, 'edgeHook');
    const summary = await callBridge('project.summary');
    await cdp.eval(`window.__projectOpened(${JSON.stringify(summary)})`);
    await waitFor('window.__edgeHook.state.scene === "hub" && !!document.getElementById("experiment-hub")', 6000, 'experiment hub landed');
    await sleep(150);

    // =========================================================================
    // 1. EXPERIMENT HUB (Light & Dark, 1280x800 & 1180x760, zero overflow)
    // =========================================================================
    const hubCheck = await cdp.eval(`(() => {
      document.querySelectorAll('.toasts .toast').forEach(e => e.remove());
      const sections = [...document.querySelectorAll('[data-hub-section]')].map(s => s.dataset.hubSection);
      const cards = [...document.querySelectorAll('[data-hub-enter]')].map(c => c.dataset.hubEnter);
      const st = document.getElementById('stage');
      const tb = document.querySelector('.topbar');
      return {
        scene: window.__edgeHook.state.scene,
        sections,
        cards,
        stageOverflowX: st ? st.scrollWidth - st.clientWidth : 999,
        topbarOverflowX: tb ? tb.scrollWidth - tb.clientWidth : 999,
        hasHubBtn: !!document.getElementById('btn-exp-hub'),
      };
    })()`);
    assertCheck(
      hubCheck.scene === 'hub'
      && hubCheck.sections.join(',') === 'image,plate,prism'
      && hubCheck.cards.length === 7
      && hubCheck.stageOverflowX <= 1 && hubCheck.topbarOverflowX <= 1 && hubCheck.hasHubBtn,
      'V080-E01 Opening project lands on Experiment Hub (3 sections, 7 cards, 0px overflow at 1280x800)',
      JSON.stringify(hubCheck)
    );
    await saveShot('v080-02-experiment-hub-light.png');

    // Check 1180x760 zero overflow on Hub
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1180, height: 760, deviceScaleFactor: 2, mobile: false });
    await sleep(80);
    const hub1180 = await cdp.eval(`({ stOv: document.getElementById('stage').scrollWidth - document.getElementById('stage').clientWidth, tbOv: document.querySelector('.topbar').scrollWidth - document.querySelector('.topbar').clientWidth })`);
    assertCheck(hub1180.stOv <= 1 && hub1180.tbOv <= 1, 'V080-E02 Experiment Hub zero horizontal overflow at 1180x760', JSON.stringify(hub1180));

    // Dark mode Hub screenshot at 1280x800
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 2, mobile: false });
    await cdp.eval(`window.__edgeHook.setTheme('dark')`);
    await sleep(120);
    const darkBg = await cdp.eval(`getComputedStyle(document.querySelector('.hub-card')).backgroundColor`);
    assertCheck(darkBg === 'rgb(22, 27, 34)', 'V080-E03 Experiment Hub dark mode renders clean #161B22 cards', darkBg);
    await saveShot('v080-03-experiment-hub-dark.png');
    await cdp.eval(`window.__edgeHook.setTheme('light')`);
    await sleep(80);

    // =========================================================================
    // 2. IMAGE #1 CRITICAL BUGS: 1344x1096 Threshold Mask <=1px Alignment + Zero Duplicate Header Row
    // =========================================================================
    await cdp.eval(`document.querySelector('[data-hub-enter="wound"]')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "wb" && window.__edgeHook.state.quant.mode === "wound"', 6000, 'entered wound mode');
    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      await h.openImage('images/Wound_1344x1096_0h.png', 'gray');
      h.state.quant.woundMethod = 'threshold';
      h.state.quant.showThresholdMask = true;
      h.state.quant.thresholdLow = 160;
      h.state.quant.thresholdHigh = 255;
      h.state.roi = { x: 240, y: 180, width: 864, height: 736 };
      h.render();
      await h.refreshThresholdMask({ force: true });
      // Save one real wound measurement so the records table renders!
      await h.action('quant-measure');
      document.querySelectorAll('.toasts .toast').forEach(e => e.remove());
    })()`);
    await waitFor('document.getElementById("threshold-mask-img")?.naturalWidth > 0 && document.querySelectorAll(".result-work-card tbody tr").length >= 1', 8000, 'wound mask & record row');
    await sleep(160);

    const woundAudit = await cdp.eval(`(() => {
      const img = document.getElementById('wb-image');
      const mask = document.getElementById('threshold-mask-img');
      const ir = img.getBoundingClientRect();
      const mr = mask.getBoundingClientRect();
      const dLeft = Math.abs(ir.left - mr.left);
      const dTop = Math.abs(ir.top - mr.top);
      const dW = Math.abs(ir.width - mr.width);
      const dH = Math.abs(ir.height - mr.height);
      const bodyRows = [...document.querySelectorAll('.result-work-card tbody tr')].map(tr => tr.innerText.trim());
      const hasDupHeader = bodyRows.some(txt => txt.includes('记录编号') || txt.includes('实验模式'));
      return {
        imgRect: { w: Math.round(ir.width), h: Math.round(ir.height) },
        maskRect: { w: Math.round(mr.width), h: Math.round(mr.height) },
        maxDeltaPx: Number(Math.max(dLeft, dTop, dW, dH).toFixed(2)),
        dLeft: Number(dLeft.toFixed(2)), dTop: Number(dTop.toFixed(2)),
        dW: Number(dW.toFixed(2)), dH: Number(dH.toFixed(2)),
        recordCount: bodyRows.length,
        hasDupHeader,
      };
    })()`);
    assertCheck(
      woundAudit.maxDeltaPx <= 1.0 && woundAudit.imgRect.h > 400,
      'V080-E04 Image #1 Fix: 1344x1096 threshold mask matches #wb-image within <= 1px on all 4 edges',
      JSON.stringify(woundAudit)
    );
    assertCheck(
      woundAudit.recordCount >= 1 && !woundAudit.hasDupHeader,
      'V080-E05 Image #1 Fix: zero duplicate header row ("记录编号"/"实验模式") in 测量记录 table',
      JSON.stringify({ recordCount: woundAudit.recordCount, hasDupHeader: woundAudit.hasDupHeader })
    );
    await saveShot('v080-01-wound-mask-aligned.png');

    // Return to Hub in 1 click via #btn-exp-hub
    await cdp.eval(`document.getElementById('btn-exp-hub')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "hub" && !!document.getElementById("experiment-hub")', 5000, 'back to hub');
    assertCheck(true, 'V080-E06 1-click return to Experiment Hub via #btn-exp-hub');

    // =========================================================================
    // 3. CCK-8 MULTI-FILE / MULTI-TIMEPOINT EXCEL E2E IN BROWSER
    // =========================================================================
    await cdp.eval(`document.querySelector('[data-hub-enter="cck8"]')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "cck8" && !!document.getElementById("cck8-workspace")', 6000, 'entered cck8 workspace');

    // Batch import all 4 .xlsx files via RPC + update CCK-8 shared 96-well layout
    const cck8B64Files = cck8Paths.map(p => ({ name: path.basename(p), contentBase64: fs.readFileSync(p).toString('base64') }));
    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      const files = ${JSON.stringify(cck8B64Files)};
      await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method: 'data.import_files', params: { files, addToCck8: true, expandSheets: true } }) }).then(r => r.json());
      const sharedWells = {};
      for (let c = 1; c <= 4; c++) {
        sharedWells['A' + c] = 'blank';
        sharedWells['B' + c] = 'ctrl';
        sharedWells['C' + c] = 'grp-1';
        sharedWells['D' + c] = 'grp-2';
        sharedWells['E' + c] = 'grp-3';
      }
      await h.cck8.patch({ mode: 'proliferation', metric: 'net_od', shareLayout: true, sharedWells });
      document.querySelectorAll('.toasts .toast').forEach(e => e.remove());
    })()`);
    await waitFor('document.querySelectorAll(".cck8-src-card").length === 4 && document.querySelectorAll(".cck8-well.is-assigned").length === 20', 6000, 'cck8 4 sources + 20 assigned wells');
    await sleep(160);

    const cck8Check = await cdp.eval(`(() => {
      const srcCards = document.querySelectorAll('.cck8-src-card').length;
      const wellsTotal = document.querySelectorAll('.cck8-well').length;
      const wellsAssigned = document.querySelectorAll('.cck8-well.is-assigned').length;
      const resRows = document.querySelectorAll('.cck8-res-table tbody tr').length;
      const sendDisabled = document.getElementById('btn-cck8-send-prism')?.disabled;
      const st = document.getElementById('stage');
      return {
        srcCards, wellsTotal, wellsAssigned, resRows, sendDisabled,
        overflowX: st ? st.scrollWidth - st.clientWidth : 999,
      };
    })()`);
    assertCheck(
      cck8Check.srcCards === 4 && cck8Check.wellsTotal === 96 && cck8Check.wellsAssigned === 20
      && cck8Check.resRows === 4 && !cck8Check.sendDisabled && cck8Check.overflowX <= 1,
      'V080-E07 CCK-8 multi-file 96-well workspace renders 4 timepoint cards, 96 wells (20 assigned), live results & 0px overflow',
      JSON.stringify(cck8Check)
    );
    await saveShot('v080-04-cck8-multi-excel-plate96.png');

    // Click「一键生成 Prism 数据表与科研图 →」
    await cdp.eval(`document.getElementById('btn-cck8-send-prism')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "data" && !!document.querySelector(".prism-paper-canvas svg")', 10000, 'cck8 sent to prism svg');
    await sleep(220);
    await cdp.eval(`document.querySelectorAll('.toasts .toast').forEach(e => e.remove())`);

    const prismChartCheck = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const txt = svg ? svg.textContent || '' : '';
      return {
        hasSvg: !!svg,
        hasAllTimepoints: ['0h', '24h', '48h', '72h'].every(t => txt.includes(t)),
        svgRectCount: svg ? svg.querySelectorAll('rect').length : 0,
        svgLineCount: svg ? svg.querySelectorAll('path[data-role="grouped-line"]').length : 0,
      };
    })()`);
    assertCheck(
      prismChartCheck.hasSvg && prismChartCheck.hasAllTimepoints && (prismChartCheck.svgLineCount >= 4 || prismChartCheck.svgRectCount >= 8),
      'V080-E08 CCK-8「一键生成 Prism 数据表与科研图」renders clean multi-timepoint Prism SVG chart',
      JSON.stringify(prismChartCheck)
    );
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="series"]').click()`);
    await waitFor("!!document.getElementById('p-cs.lineWidth')", 4000, 'proliferation line inspector');
    const seriesCheck=await cdp.eval(`(()=>{
      const el=document.getElementById('p-cs.lineWidth');
      const valid=document.getElementById('p-series-select').options.length===4&&
        !!document.getElementById('p-cs.errorBars')&&!document.querySelector('.prism-inspector').textContent.includes('柱');
      el.value='2.9';el.dispatchEvent(new Event('change',{bubbles:true}));return valid;
    })()`);
    await waitFor(`document.querySelectorAll('[data-role="grouped-line"][stroke-width="2.9"]').length===4`,
      4000, 'four CCK-8 line widths');
    assertCheck(seriesCheck,'V085 CCK-8 four timepoints to editable line series, no bar controls');
    await saveShot('v080-05-cck8-to-prism-chart.png');

    // =========================================================================
    // 4. UNIVERSAL MULTI-EXCEL/CSV IMPORT IN PRISM MODAL
    // =========================================================================
    await cdp.eval(`window.__edgeHook.prism.openExcelImportModal('timepoint_merge')`);
    await waitFor('!!document.querySelector("[data-excel-import-modal]")', 4000, 'prism excel import modal');
    const csvPayload = [
      { name: 'MultiSrc_24h.csv', contentBase64: fs.readFileSync(csvA).toString('base64') },
      { name: 'MultiSrc_48h.csv', contentBase64: fs.readFileSync(csvB).toString('base64') },
    ];
    const mergeResp = await cdp.eval(`(async () => {
      const out = await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method: 'table.import_spreadsheets', params: { files: ${JSON.stringify(csvPayload)}, strategy: 'timepoint_merge', tableName: '双时间点合并导入', autoAnalyze: true, autoGraph: true } }) }).then(r => r.json());
      if (out.ok && out.result?.workspace) {
        await window.__edgeHook.prism.openTarget('table', out.result.tableIds[0], out.result.workspace);
        window.__edgeHook.render();
      }
      return { ok: out.ok, tableCount: out.result?.tables?.length || 0, kind: out.result?.tables?.[0]?.kind || '', gridPresent: !!document.querySelector('.prism-grid') };
    })()`);
    assertCheck(
      mergeResp.ok && mergeResp.tableCount === 1 && mergeResp.kind === 'grouped' && mergeResp.gridPresent,
      'V080-E09 Universal multi-file Excel/CSV import in Prism creates & renders merged grouped table',
      JSON.stringify(mergeResp)
    );

    assertCheck(
      cdp.exceptions.length === 0 && cdp.consoleErrors.length === 0,
      'V080-E10 Zero JS exceptions & zero console errors throughout V0.8.0 verification',
      JSON.stringify({ exceptions: cdp.exceptions, consoleErrors: cdp.consoleErrors })
    );

    const elapsedSec = Number(((Date.now() - tStart) / 1000).toFixed(2));
    console.log(JSON.stringify({
      task: 'V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE',
      pass: true,
      elapsedSec,
      checkCount: checks.length,
      checks,
      woundAudit,
      cck8Check,
      prismChartCheck,
    }, null, 2));
  } finally {
    try { cdp?.close(); } catch (_) {}
    try { edge.kill('SIGKILL'); } catch (_) {}
    try { server.close(); } catch (_) {}
    try { bridge.stdin.write(JSON.stringify({ id: ++seq, method: 'runtime.close', params: {} }) + '\n'); } catch (_) {}
    try { bridge.kill('SIGTERM'); } catch (_) {}
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch (_) {}
  }
}

main().catch(err => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
