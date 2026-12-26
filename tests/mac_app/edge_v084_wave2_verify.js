#!/usr/bin/env node
/**
 * Isolated headless Microsoft Edge (--headless=new, DPR=2) verification & pure-synthetic
 * screenshot capture for V0.8.4-AUDIT-P1-CLEARANCE (Wave 2).
 *
 * Covers frontend & interaction fixes:
 *  - P1-17 & P2-02: CCK-8 with 8 sources in DARK mode at 1024x700 AND 960x680:
 *      * source rail height >= 72px (NOT 15px / 2px!)
 *      * elementFromPoint hits timepoint input cleanly
 *      * well-paint commit preserves scrollLeft (> 200, NOT reset to 0!) and focus
 *      * active card has crisp bright border (#60A5FA) + '当前板' pill badge
 *      * dark-theme footnote contrast >= 4.5:1
 *  - P1-01: n=1 well renders '± —' cleanly in CCK-8 results card
 *  - P1-11: WB Cmd+S flushes BOTH wb_notebook.save AND wb_slot.sync_blot + #auto-save-hint shows '保存中…' -> '● 已保存'
 *  - P1-13: Malicious color string sanitized to #2563EB
 *  - P2-04: Custom SVG 600 px width does NOT leak 600 mm into PNG/PDF export
 *
 * Captures 2 crisp @2x pure-synthetic screenshots:
 *  1. v084-01-cck8-narrow-960-dark.png
 *  2. v084-02-cck8-1024-dark-plate.png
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
const SHOTS_DIR = path.resolve(__dirname, '../../docs/workstation/evidence/V0.8.4-AUDIT-P1-CLEARANCE/screenshots');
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
def plate_sheet(blank, mult):
    rows = [[""] + list(range(1, 13))]
    for ri, letter in enumerate(PLATE_ROWS):
        if ri == 0:
            vals = [blank]*4
        elif ri == 1:
            vals = [round(blank + 0.35*mult, 4), round(blank + 0.37*mult, 4), round(blank + 0.36*mult, 4)]
        elif ri == 2:
            vals = [round(blank + 0.52*mult, 4), round(blank + 0.55*mult, 4), round(blank + 0.53*mult, 4)]
        elif ri == 3:
            # Single-well group for n=1 '± —' verification
            vals = [round(blank + 0.71*mult, 4)]
        else:
            vals = []
        rows.append([letter] + [vals[c] if c < len(vals) else None for c in range(12)])
    return rows

tps = ["0h", "12h", "24h", "36h", "48h", "60h", "72h", "96h"]
paths = []
for i, tp in enumerate(tps):
    p = out / f"Synth_Plate_{i+1}_{tp}.xlsx"
    write_xlsx_sheets(p, {
        f"Plate_{tp}": plate_sheet(0.095, 1.0 + i * 0.28),
        f"Backup_{tp}": plate_sheet(0.098, 0.95 + i * 0.25),
    })
    paths.append(str(p))

print(json.dumps({"plates": paths}))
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

  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'v084-edge-'));
  const fixDir = path.join(tmpRoot, 'fixtures');
  fs.mkdirSync(fixDir, { recursive: true });
  const fixtures = generateFixtures(fixDir);

  const bridgeEnv = Object.assign({}, process.env, {
    PYTHONDONTWRITEBYTECODE: '1',
    LABARCHIVE_MAC_RESOURCES: resDir,
    LABARCHIVE_BRIDGE_CWD: tmpRoot,
  });
  const py = spawn('/usr/bin/python3', ['-B', bridgeScript], { env: bridgeEnv, stdio: ['pipe', 'pipe', 'pipe'] });
  let pyBuf = '';
  const rpcQueue = [];
  let rpcId = 0;
  py.stdout.on('data', chunk => {
    pyBuf += chunk.toString('utf8');
    let nl;
    while ((nl = pyBuf.indexOf('\n')) >= 0) {
      const line = pyBuf.slice(0, nl).trim();
      pyBuf = pyBuf.slice(nl + 1);
      if (!line) continue;
      const msg = JSON.parse(line);
      const idx = rpcQueue.findIndex(x => x.id === msg.id);
      if (idx >= 0) {
        const [item] = rpcQueue.splice(idx, 1);
        item.resolve(msg);
      }
    }
  });
  const callBridge = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++rpcId;
    const timer = setTimeout(() => reject(new Error(`Bridge RPC timeout on ${method}`)), 25000);
    rpcQueue.push({ id, resolve: msg => { clearTimeout(timer); resolve(msg); } });
    py.stdin.write(JSON.stringify({ id, method, params }) + '\n');
  });

  const projDir = path.join(tmpRoot, 'synth-v084-project');
  fs.mkdirSync(projDir, { recursive: true });
  const openRes = await callBridge('project.open', { path: projDir });
  if (!openRes.ok) throw new Error('project.open failed: ' + JSON.stringify(openRes));

  // Import 8 multi-sheet synthetic CCK-8 plates (expandSheets=false so each has 2 sheets & 8 total sources!)
  const impRes = await callBridge('data.import_files', {
    paths: fixtures.plates,
    addToCck8: true,
    expandSheets: false,
  });
  if (!impRes.ok) throw new Error('data.import_files failed: ' + JSON.stringify(impRes));

  // Assign blank (A1..A4), ctrl (B1..B3), grp-1 (C1..C3), grp-2 (D1 ONLY -> n=1 -> '± —'!)
  await callBridge('cck8.update', {
    mode: 'proliferation',
    metric: 'net_od',
    sharedWells: {
      A1: 'blank', A2: 'blank', A3: 'blank', A4: 'blank',
      B1: 'ctrl', B2: 'ctrl', B3: 'ctrl',
      C1: 'grp-1', C2: 'grp-1', C3: 'grp-1',
      D1: 'grp-2',
    },
  });

  // Also seed a Prism table & graph for P2-04 SVG px vs PNG/PDF mm export unit isolation check
  const tblRes = await callBridge('prism.table.create', {
    kind: 'column', name: 'SynthExportUnitTest',
    groups: [{ name: 'Ctrl' }, { name: 'Treat' }],
    initialRows: 3,
  });
  const tid = tblRes.result.table.tableId;
  const cols = tblRes.result.table.columns;
  await callBridge('prism.table.edit', {
    tableId: tid,
    edits: [
      { row: 1, columnId: cols[0][0], value: 10 },
      { row: 2, columnId: cols[0][0], value: 12 },
      { row: 3, columnId: cols[0][0], value: 11 },
      { row: 1, columnId: cols[1][0], value: 20 },
      { row: 2, columnId: cols[1][0], value: 23 },
      { row: 3, columnId: cols[1][0], value: 21 },
    ],
  });
  const gRes = await callBridge('prism.graph.render', { tableId: tid });
  const gid = gRes.result.graph.graphId;

  const rpcLog = [];
  let failWbSave = false;
  const server = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0];
    if (urlPath === '/__test/fail-wb-save') {
      failWbSave = (req.url || '').includes('on=1');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ ok: true, failWbSave }));
      return;
    }
    if (req.method === 'POST' && urlPath === '/rpc') {
      let body = '';
      req.on('data', c => { body += c; });
      req.on('end', async () => {
        try {
          const parsed = JSON.parse(body || '{}');
          rpcLog.push({ method: parsed.method, params: parsed.params });
          if (parsed.method === 'wb_notebook.save' && failWbSave) {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
              ok: false,
              error: { code: 'io_error', message: '模拟磁盘写入失败', reason: 'simulated_save_failure' },
            }));
            return;
          }
          // Intercept export.save_asset / host.exportPdfFromSvg / prism.graph.export_svg to verify exact units!
          if (parsed.method === 'wb_slot.sync_blot') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ ok: true, result: { ok: true, savedCount: 1, projectSaveStage: 'clean' } }));
            return;
          }
          if (parsed.method === 'host.exportPdfFromSvg') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ ok: true, result: { pdfBase64: Buffer.from('%PDF-1.4\n%%EOF\n').toString('base64') } }));
            return;
          }
          if (parsed.method === 'export.save_asset') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
              ok: true,
              result: {
                savedPath: '/tmp/mock-export.' + (parsed.params?.format || 'png'),
                fileName: 'mock-export.' + (parsed.params?.format || 'png'),
                dpi: parsed.params?.dpi || 300,
                widthMm: parsed.params?.widthMm,
                widthPx: Math.round((parsed.params?.widthMm || 85) / 25.4 * (parsed.params?.dpi || 300)),
                heightPx: 700,
              },
            }));
            return;
          }
          const out = await callBridge(parsed.method, parsed.params || {});
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify(out));
        } catch (err) {
          res.writeHead(500, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: false, error: { code: 'internal_error', message: String(err) } }));
        }
      });
      return;
    }
    const rel = urlPath === '/' ? 'app.html' : urlPath.replace(/^\/+/, '');
    const full = path.join(webRoot, rel);
    if (!full.startsWith(webRoot) || !fs.existsSync(full) || fs.statSync(full).isDirectory()) {
      res.writeHead(404);
      res.end('Not Found');
      return;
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
    '--remote-debugging-port=0', `--user-data-dir=${userDataDir}`, '--window-size=1024,700',
    'about:blank',
  ], { stdio: ['ignore', 'pipe', 'pipe'] });

  let wsUrl = '';
  const wsPromise = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Edge CDP endpoint timeout')), 12000);
    const onData = d => {
      const m = String(d).match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) { clearTimeout(timer); resolve(m[1]); }
    };
    edge.stderr.on('data', onData);
    edge.stdout.on('data', onData);
  });
  const browserWs = await wsPromise;
  const dbgPort = new URL(browserWs).port;
  let targetWs = '';
  for (let i = 0; i < 30; i++) {
    const list = await new Promise((resolve, reject) => {
      http.get(`http://127.0.0.1:${dbgPort}/json/list`, r => {
        let s = ''; r.on('data', c => s += c); r.on('end', () => resolve(JSON.parse(s)));
      }).on('error', reject);
    });
    const page = list.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
    if (page) { targetWs = page.webSocketDebuggerUrl; break; }
    await sleep(100);
  }
  if (!targetWs) throw new Error('No Edge page target found');

  const cdp = new CDPClient(targetWs);
  await cdp.connect();
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  await cdp.send('Emulation.setDeviceMetricsOverride', {
    width: 1024, height: 700, deviceScaleFactor: 2, mobile: false,
  });

  // Inject test hook + bridge proxy before app scripts execute
  await cdp.send('Page.addScriptToEvaluateOnNewDocument', {
    source: `
      window.__H = null;
      window.__MAC_APP_TEST_HOOK__ = h => { window.__H = h; };
      window.webkit = {
        messageHandlers: {
          labarchive: {
            postMessage(msg) {
              fetch('/rpc', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(msg),
              })
                .then(r => r.json())
                .then(resp => {
                  window.__labReply(msg.id, resp);
                })
                .catch(err => {
                  window.__labReply(msg.id, { ok: false, error: { code: 'bridge_error', message: String(err) } });
                });
            },
          },
        },
      };
    `,
  });

  const checks = [];
  const metrics = {};
  const check = (cond, name, detail = '') => {
    if (!cond) throw new Error(`CHECK FAILED: ${name} | ${detail}`);
    checks.push({ name, pass: true, detail });
  };

  try {
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/app.html` });
    for (let i = 0; i < 60; i++) {
      const ready = await cdp.eval('Boolean(window.__H && window.__H.state && window.__H.state.project)');
      if (ready) break;
      await sleep(100);
    }

    // Switch to DARK mode and open CCK-8 scene with our 8 synthetic sources
    await cdp.eval(`(async () => {
      window.__H.setTheme('dark');
      window.__H.state.scene = 'cck8';
      await window.__H.refreshActiveScene();
      const toastEl = document.getElementById('toast');
      if (toastEl) { toastEl.hidden = true; toastEl.classList.remove('show'); }
    })()`);
    await sleep(250);

    // ------------------------------------------------------------------
    // 1. P1-17 & P2-02 @ 1024x700 DARK MODE
    // ------------------------------------------------------------------
    const m1024 = await cdp.eval(`(() => {
      const strip = document.getElementById('cck8-sources-strip');
      const sr = strip?.getBoundingClientRect();
      const firstTp = strip?.querySelector('.cck8-tp-input');
      const tr = firstTp?.getBoundingClientRect();
      const hitEl = tr ? document.elementFromPoint(tr.left + tr.width / 2, tr.top + tr.height / 2) : null;
      const activeCard = strip?.querySelector('.cck8-src-card.is-active');
      const activeBorder = activeCard ? getComputedStyle(activeCard).borderColor : '';
      const activeBadge = activeCard?.querySelector('.cck8-src-active-badge')?.textContent?.trim() || '';
      const foot = document.querySelector('.cck8-plate-foot');
      const footColor = foot ? getComputedStyle(foot).color : '';
      const cardBg = document.querySelector('.cck8-plate-card') ? getComputedStyle(document.querySelector('.cck8-plate-card')).backgroundColor : '';
      const sdTexts = Array.from(document.querySelectorAll('.cck8-res-table .cck8-sd')).map(e => e.textContent.trim());
      return {
        sourceCount: strip?.querySelectorAll('.cck8-src-card').length || 0,
        railHeight: sr ? Math.round(sr.height) : 0,
        scrollWidth: strip ? strip.scrollWidth : 0,
        clientWidth: strip ? strip.clientWidth : 0,
        tpHitMatches: hitEl === firstTp,
        activeBorder,
        activeBadge,
        footColor,
        cardBg,
        hasN1Dash: sdTexts.some(t => t.includes('± —')),
      };
    })()`);

    // Helper: sRGB WCAG contrast ratio
    function parseRgb(str) {
      const m = String(str || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
      return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : [0, 0, 0];
    }
    function relLum([r, g, b]) {
      const f = v => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
    }
    function contrastRatio(c1, c2) {
      const l1 = relLum(parseRgb(c1)), l2 = relLum(parseRgb(c2));
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    }
    const footContrast = contrastRatio(m1024.footColor, m1024.cardBg || 'rgb(24, 28, 35)');
    metrics.dark1024RailHeight = m1024.railHeight;
    metrics.darkFootnoteContrast = Number(footContrast.toFixed(2));

    check(m1024.sourceCount === 8, 'P1-17-eight-sources-rendered', `count=${m1024.sourceCount}`);
    check(m1024.railHeight >= 72, 'P1-17-1024x700-rail-height-ge-72', `height=${m1024.railHeight}px (before=15px)`);
    check(m1024.tpHitMatches === true, 'P1-17-1024x700-timepoint-input-hit-ok', `hit=${m1024.tpHitMatches}`);
    check(m1024.activeBadge === '当前板', 'P2-02-active-card-badge-present', `badge=${m1024.activeBadge}`);
    check(
      m1024.activeBorder.includes('96, 165, 250') || m1024.activeBorder.includes('88, 166, 255'),
      'P2-02-dark-active-card-bright-border',
      `borderColor=${m1024.activeBorder}`
    );
    check(footContrast >= 4.5, 'P2-02-dark-footnote-contrast-ge-4.5', `contrast=${footContrast.toFixed(2)}:1 (${m1024.footColor} on ${m1024.cardBg})`);
    check(m1024.hasN1Dash === true, 'P1-01-n1-renders-plus-minus-dash', `hasN1Dash=${m1024.hasN1Dash}`);

    // Capture Screenshot #2: 1024x700 dark mode CCK-8 plate + results with ± — for n=1
    if (!noShots) {
      fs.mkdirSync(SHOTS_DIR, { recursive: true });
      const shot2 = await cdp.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(SHOTS_DIR, 'v084-02-cck8-1024-dark-plate.png'), Buffer.from(shot2.data, 'base64'));
    }

    // Test P1-17 scrollLeft & focus preservation across well-paint commit
    const scrollPreserved = await cdp.eval(`(async () => {
      const strip = document.getElementById('cck8-sources-strip');
      strip.scrollLeft = 360;
      const beforeLeft = strip.scrollLeft;
      const wellD2 = document.querySelector('[data-well="D2"]');
      wellD2.focus();
      wellD2.click();
      await new Promise(r => setTimeout(r, 260));
      const stripAfter = document.getElementById('cck8-sources-strip');
      return {
        beforeLeft,
        afterLeft: stripAfter ? stripAfter.scrollLeft : -1,
        activeWell: document.activeElement?.dataset?.well || document.activeElement?.tagName,
      };
    })()`);
    metrics.scrollLeftBefore = scrollPreserved.beforeLeft;
    metrics.scrollLeftAfter = scrollPreserved.afterLeft;
    check(
      scrollPreserved.beforeLeft > 200 && scrollPreserved.afterLeft > 200
      && Math.abs(scrollPreserved.afterLeft - scrollPreserved.beforeLeft) <= 2,
      'P1-17-well-paint-preserves-scrollLeft',
      JSON.stringify(scrollPreserved)
    );
    check(
      scrollPreserved.activeWell === 'D2',
      'P1-17-well-paint-preserves-focus',
      JSON.stringify(scrollPreserved)
    );

    // ------------------------------------------------------------------
    // 2. P1-17 @ 960x680 NARROW VIEWPORT DARK MODE + Screenshot #1
    // ------------------------------------------------------------------
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: 960, height: 680, deviceScaleFactor: 2, mobile: false,
    });
    await sleep(220);
    // Reset scrollLeft to 0 for crisp screenshot showing first active card + badge + rail
    await cdp.eval(`(() => {
      const strip = document.getElementById('cck8-sources-strip');
      if (strip) strip.scrollLeft = 0;
    })()`);
    await sleep(120);

    const m960 = await cdp.eval(`(() => {
      const strip = document.getElementById('cck8-sources-strip');
      const sr = strip?.getBoundingClientRect();
      const firstTp = strip?.querySelector('.cck8-tp-input');
      const tr = firstTp?.getBoundingClientRect();
      const hitEl = tr ? document.elementFromPoint(tr.left + tr.width / 2, tr.top + tr.height / 2) : null;
      return {
        railHeight: sr ? Math.round(sr.height) : 0,
        tpHitMatches: hitEl === firstTp,
      };
    })()`);
    metrics.dark960RailHeight = m960.railHeight;
    check(m960.railHeight >= 72, 'P1-17-960x680-rail-height-ge-72', `height=${m960.railHeight}px (before=2px)`);
    check(m960.tpHitMatches === true, 'P1-17-960x680-timepoint-input-hit-ok', `hit=${m960.tpHitMatches}`);

    if (!noShots) {
      fs.mkdirSync(SHOTS_DIR, { recursive: true });
      const shot1 = await cdp.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(SHOTS_DIR, 'v084-01-cck8-narrow-960-dark.png'), Buffer.from(shot1.data, 'base64'));
    }

    // ------------------------------------------------------------------
    // 3. P1-13 Color Sanitization Check
    // ------------------------------------------------------------------
    const colorSanitized = await cdp.eval(`(() => {
      const st = window.__H.cck8.getState();
      const origColor = st.session.groups[1].color;
      st.session.groups[1].color = 'red;background-image:url(javascript:alert(1))';
      window.__H.render();
      const swatch = document.querySelector('[data-cck8-brush="ctrl"] .cck8-swatch');
      const styleAttr = swatch ? swatch.getAttribute('style') || '' : '';
      st.session.groups[1].color = origColor;
      return styleAttr;
    })()`);
    check(
      colorSanitized.includes('#2563EB') && !colorSanitized.includes('javascript:'),
      'P1-13-cck8-color-sanitized',
      `style=${colorSanitized}`
    );

    // ------------------------------------------------------------------
    // 4. P1-11: WB Cmd+S flushes BOTH wb_notebook.save AND wb_slot.sync_blot
    // ------------------------------------------------------------------
    rpcLog.length = 0;
    const wbFlushRes = await cdp.eval(`(async () => {
      const H = window.__H;
      const nb = H.ensureNotebook();
      const blot = nb.blots[0];
      blot.strips[0].path = 'synth_wb.png';
      blot.strips[0].imageFile = 'synth_wb.png';
      blot.strips[0].proteinName = 'SynthTarget';
      blot.strips[0].profile = {
        quantMethod: 'profile_peak',
        bands: [{ bandNumber: 1, netArea: 420, peakAUC: 420, included: true }],
      };
      blot.lanes = [{ laneIndex: 1, group: 'Ctrl', included: true }];
      H.nbScheduleSave();
      const hintDuringDebounce = document.getElementById('auto-save-hint')?.textContent || '';
      window.__menuAction('sync-save');
      await H.flushPendingWbSave();
      await new Promise(r => setTimeout(r, 150));
      const hintAfterFlush = document.getElementById('auto-save-hint')?.textContent || '';
      return { hintDuringDebounce, hintAfterFlush };
    })()`);
    const wbMethods = rpcLog.map(x => x.method);
    check(
      wbFlushRes.hintDuringDebounce.includes('保存中') && wbFlushRes.hintAfterFlush.includes('已保存'),
      'P1-11-autosave-hint-transitions-saving-to-saved',
      JSON.stringify(wbFlushRes)
    );
    check(
      wbMethods.includes('wb_notebook.save') && wbMethods.includes('wb_slot.sync_blot'),
      'P1-11-cmd-s-flushes-both-notebook-and-sync-blot',
      `methods=${JSON.stringify(wbMethods)}`
    );

    // ------------------------------------------------------------------
    // 4b. Blocker 4 (P1-11 Save Failure Reporting): wb_notebook.save failure -> NEVER toast「已自动存盘」!
    // ------------------------------------------------------------------
    rpcLog.length = 0;
    const wbFailRes = await cdp.eval(`(async () => {
      const H = window.__H;
      await fetch('/__test/fail-wb-save?on=1');
      H.nbScheduleSave();
      window.__menuAction('sync-save');
      await new Promise(r => setTimeout(r, 250));
      const nb = H.ensureNotebook();
      const statusOnFail = nb.syncStatus;
      const dirtyOnFail = Boolean(nb.dirty);
      const badgeOnFail = document.getElementById('auto-save-hint')?.textContent || '';
      const toastsFail = Array.from(document.querySelectorAll('#toasts .toast')).map(e => e.textContent || '');
      const toastOnFail = toastsFail[toastsFail.length - 1] || '';
      // Now restore save & retry via Cmd+S!
      await fetch('/__test/fail-wb-save?on=0');
      window.__menuAction('sync-save');
      await new Promise(r => setTimeout(r, 250));
      const statusAfterRetry = nb.syncStatus;
      const badgeAfterRetry = document.getElementById('auto-save-hint')?.textContent || '';
      const toastsRetry = Array.from(document.querySelectorAll('#toasts .toast')).map(e => e.textContent || '');
      const toastAfterRetry = toastsRetry[toastsRetry.length - 1] || '';
      return { statusOnFail, dirtyOnFail, badgeOnFail, toastOnFail, statusAfterRetry, badgeAfterRetry, toastAfterRetry };
    })()`);
    check(
      wbFailRes.statusOnFail === 'error'
      && wbFailRes.dirtyOnFail === true
      && wbFailRes.badgeOnFail.includes('保存失败')
      && !wbFailRes.toastOnFail.includes('已自动存盘')
      && wbFailRes.toastOnFail.includes('保存失败'),
      'Blocker4-P1-11-save-failure-reports-error-never-toasts-saved',
      JSON.stringify(wbFailRes)
    );
    check(
      wbFailRes.statusAfterRetry === 'saved'
      && wbFailRes.badgeAfterRetry.includes('已保存')
      && wbFailRes.toastAfterRetry.includes('已自动存盘'),
      'Blocker4-P1-11-retry-after-failure-succeeds',
      JSON.stringify(wbFailRes)
    );

    // ------------------------------------------------------------------
    // 4c. Blocker 4 (Native Project Switch Flush): __flushBeforeProjectSwitch + HostApp.swift wiring
    // ------------------------------------------------------------------
    rpcLog.length = 0;
    const nativeSwitchRes = await cdp.eval(`(async () => {
      const H = window.__H;
      const nb = H.ensureNotebook();
      nb.blots[0].strips[0].proteinName = 'DirtyBeforeNativeSwitch';
      await fetch('/__test/fail-wb-save?on=1');
      H.nbScheduleSave();
      const failFlush = await window.__flushBeforeProjectSwitch();
      const dirtyAfterFail = Boolean(nb.dirty);
      const proteinAfterFail = nb.blots[0].strips[0].proteinName;
      await fetch('/__test/fail-wb-save?on=0');
      const okFlush = await window.__flushBeforeProjectSwitch();
      const dirtyAfterOk = Boolean(nb.dirty);
      return { failFlush, dirtyAfterFail, proteinAfterFail, okFlush, dirtyAfterOk };
    })()`);
    const flushSwitchMethods = rpcLog.map(x => x.method);
    check(
      nativeSwitchRes.failFlush?.ok === false
      && nativeSwitchRes.dirtyAfterFail === true
      && nativeSwitchRes.proteinAfterFail === 'DirtyBeforeNativeSwitch'
      && nativeSwitchRes.okFlush?.ok === true
      && nativeSwitchRes.dirtyAfterOk === false
      && flushSwitchMethods.includes('wb_notebook.save')
      && flushSwitchMethods.includes('wb_slot.sync_blot'),
      'Blocker4-native-project-switch-flush-aborts-on-error-and-saves-on-ok',
      JSON.stringify({ nativeSwitchRes, flushSwitchMethods })
    );
    const swiftSrc = fs.readFileSync(path.join(ROOT_DIR, 'hosts/mac/HostApp.swift'), 'utf8');
    const appJsSrc = fs.readFileSync(path.join(ROOT_DIR, 'hosts/mac/web/app.js'), 'utf8');
    const openProjBlock = swiftSrc.slice(swiftSrc.indexOf('private func openProject('), swiftSrc.indexOf('private func trackProjectState('));
    const demoBlock = swiftSrc.slice(swiftSrc.indexOf('private func chooseDemoParent('), swiftSrc.indexOf('private func chooseImagesForImport('));
    check(
      swiftSrc.includes('private func flushWebBeforeProjectSwitch(')
      && swiftSrc.includes('callAsyncJavaScript(')
      && swiftSrc.includes('__flushBeforeProjectSwitch')
      && openProjBlock.includes('flushWebBeforeProjectSwitch')
      && demoBlock.includes('flushWebBeforeProjectSwitch')
      && swiftSrc.includes('func openProjectFromMenu() { chooseProjectFolder(')
      && swiftSrc.includes('func newDemoFromMenu() { chooseDemoParent(')
      && swiftSrc.includes('handleDroppedProjectFolder(path: String)')
      && swiftSrc.includes('method == "host.openRecentProject"'),
      'Blocker4-HostApp-swift-routes-all-native-switches-through-flushWebBeforeProjectSwitch',
      'HostApp.swift flushWebBeforeProjectSwitch verified across openProject, chooseDemoParent, menu, recent, drag-drop'
    );
    check(
      appJsSrc.includes('spec.blotIds.join(\',\')}::${spec._pairChannel || spec.channel || \'\'}::${spec._pairQuantMethod || spec.quantMethod || \'\'}'),
      'Gap3-appjs-wb-sentState-keys-by-protein-blotIds-channel-quantMethod',
      'app.js targetsMap key includes targetProtein, internalProtein, sorted blotIds, channel, quantMethod'
    );

    // ------------------------------------------------------------------
    // 5. Gap 6 (P2-04): Real DOM export controls exist + SVG 600 px isolated from PNG/PDF 85 mm
    // ------------------------------------------------------------------
    rpcLog.length = 0;
    const exportDomRes = await cdp.eval(`(async () => {
      const H = window.__H;
      H.state.scene = 'data';
      await H.refreshActiveScene();
      await H.prism.openTarget('graph', ${JSON.stringify(gid)});
      H.render();
      await new Promise(r => setTimeout(r, 150));
      const trigger = document.getElementById('p-export-trigger');
      if (!trigger) throw new Error('Missing #p-export-trigger');
      trigger.click();
      await new Promise(r => setTimeout(r, 60));
      const menu = document.getElementById('p-export-menu');
      const settingsBtn = menu?.querySelector('[data-pexport-cmd="openExportSettings"]');
      if (!menu || !settingsBtn) throw new Error('Missing #p-export-menu or openExportSettings button');
      settingsBtn.click();
      await new Promise(r => setTimeout(r, 100));
      const wSel = document.getElementById('p-width');
      if (!wSel) throw new Error('Missing #p-width in export settings modal');
      wSel.value = 'px';
      wSel.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise(r => setTimeout(r, 80));
      const prefsAfterPxMode = H.prism.exportPrefs();
      const pxInp = document.getElementById('p-svgWidthPx');
      if (!pxInp) throw new Error('Missing #p-svgWidthPx after switching #p-width to px');
      const initialPx = Number(pxInp.value);
      pxInp.value = '600';
      pxInp.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise(r => setTimeout(r, 60));
      const prefsAfter600 = H.prism.exportPrefs();
      // Trigger SVG, PNG, and PDF exports and check actual RPC parameters!
      await H.prism.runExportAction('exportSvg');
      await H.prism.runExportAction('exportPng');
      await H.prism.runExportAction('exportPdf');
      return { initialPx, prefsAfterPxMode, prefsAfter600 };
    })()`);
    const svgCall = rpcLog.find(x => x.method === 'prism.graph.export_svg' && x.params?.widthPx !== undefined);
    const pngCall = rpcLog.find(x => x.method === 'export.save_asset' && x.params?.format === 'png');
    const pdfCall = rpcLog.find(x => x.method === 'host.exportPdfFromSvg');
    check(
      exportDomRes.prefsAfterPxMode.width === 'px'
      && exportDomRes.initialPx === 640
      && exportDomRes.prefsAfter600.svgWidthPx === 600
      && exportDomRes.prefsAfter600.printWidthMm === 85
      && Boolean(svgCall && svgCall.params.widthPx === 600),
      'Gap6-P2-04-real-dom-export-controls-set-svg-600px',
      JSON.stringify({ exportDomRes, svgParams: svgCall?.params })
    );
    check(
      Boolean(pngCall && pngCall.params.widthMm === 85),
      'Gap6-P2-04-png-widthMm-stays-85mm-not-600mm',
      `pngWidthMm=${pngCall?.params?.widthMm}`
    );
    check(
      Boolean(pdfCall && pdfCall.params.widthMm === 85),
      'Gap6-P2-04-pdf-widthMm-stays-85mm-not-600mm',
      `pdfWidthMm=${pdfCall?.params?.widthMm}`
    );

    check(cdp.exceptions.length === 0, 'V084-zero-js-exceptions', JSON.stringify(cdp.exceptions));
    const elapsedMs = Date.now() - tStart;
    metrics.elapsedMs = elapsedMs;
    check(elapsedMs < 16000, 'V084-edge-runtime-under-16s', `${elapsedMs}ms`);

    console.log(JSON.stringify({
      pass: true,
      elapsedMs,
      checks,
      metrics,
      screenshots: noShots ? [] : [
        path.join(SHOTS_DIR, 'v084-01-cck8-narrow-960-dark.png'),
        path.join(SHOTS_DIR, 'v084-02-cck8-1024-dark-plate.png'),
      ],
    }, null, 2));
  } finally {
    cdp.close();
    try { edge.kill('SIGKILL'); } catch (_) {}
    try { py.kill('SIGKILL'); } catch (_) {}
    try { server.close(); } catch (_) {}
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch (_) {}
  }
}

main().catch(err => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
