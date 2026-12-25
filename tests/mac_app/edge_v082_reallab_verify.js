#!/usr/bin/env node
/**
 * Isolated headless Microsoft Edge (--headless=new, DPR=2, 1280x800) verification
 * & pure-synthetic screenshot capture for V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY.
 *
 * Captures 2 crisp @2x pure-synthetic screenshots:
 *  1. v082-01-transwell-hsb-purple-mask.png
 *  2. v082-02-cck8-line-chart.png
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
const SHOTS_DIR = path.resolve(__dirname, '../../docs/workstation/evidence/V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY/screenshots');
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
      ws.addEventListener('close', () => { this.closed = true; });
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
  send(method, params = {}, timeoutMs = 20000) {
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

function generateSyntheticFixtures(outDir) {
  const pyCode = `
import json, sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(ROOT_DIR)})
from tests.mac_app.v082_reallab_format_checks import (
    _build_real_chinese_reader_sheet,
    _patch_xlsx_dimension_to_a1,
    _make_crystal_violet_transwell_48bit,
    _write_48bit_deflate_tiff,
)
from runtime.cck8_multisource import write_xlsx_sheets

out = Path(sys.argv[1])
specs = [
    ("26.12.22GeneX 过表达（24h）1.5h.xlsx",
     [0.0954, 0.0968, 0.0942, 0.0971, 0.0959, 0.0962],
     [0.2781, 0.2845, 0.2732, 0.2810, 0.2764, 0.2798],
     [0.3288, 0.3352, 0.3241, 0.3315, 0.3269, 0.3338]),
    ("26.12.23GeneX 过表达（48h）1.5h.xlsx",
     [0.0981, 0.0995, 0.0974, 0.1002, 0.0988, 0.0990],
     [0.6240, 0.6380, 0.6190, 0.6310, 0.6270, 0.6340],
     [0.8820, 0.9040, 0.8760, 0.8950, 0.8890, 0.9010]),
    ("26.12.24GeneX 过表达（72h）1.5h.xlsx",
     [0.1012, 0.1035, 0.0998, 0.1021, 0.1004, 0.1018],
     [1.1240, 1.1520, 1.1380, 1.1450, 1.1310, 1.1490],
     [1.5820, 1.6110, 1.5940, 1.6050, 1.5780, 1.6190]),
]
xlsx_paths = []
for fn, c, d, e in specs:
    p = out / fn
    write_xlsx_sheets(p, {"光度测试1": _build_real_chinese_reader_sheet(c, d, e)})
    _patch_xlsx_dimension_to_a1(p)
    xlsx_paths.append(str(p))

oe_arr, oe_gt = _make_crystal_violet_transwell_48bit(1200, 900, dense=True)
nc_arr, nc_gt = _make_crystal_violet_transwell_48bit(1200, 900, dense=False)
oe_tif = out / "Transwell_OE_48bit.tif"
nc_tif = out / "Transwell_NC_48bit.tif"
_write_48bit_deflate_tiff(oe_tif, oe_arr)
_write_48bit_deflate_tiff(nc_tif, nc_arr)
print(json.dumps({
    "xlsxPaths": xlsx_paths,
    "oeTif": str(oe_tif),
    "ncTif": str(nc_tif),
    "oeGtPct": round(oe_gt, 3),
    "ncGtPct": round(nc_gt, 3),
}))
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

  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'v082-edge-'));
  const fixDir = path.join(tmpRoot, 'fixtures');
  fs.mkdirSync(fixDir, { recursive: true });
  const fixtures = generateSyntheticFixtures(fixDir);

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
  fs.copyFileSync(fixtures.oeTif, path.join(projDir, 'images', 'Transwell_OE_48bit.tif'));
  fs.copyFileSync(fixtures.ncTif, path.join(projDir, 'images', 'Transwell_NC_48bit.tif'));
  const openResp = await callBridge('project.open', { path: projDir });
  if (!openResp.ok) throw new Error('project.open failed');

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
  try {
    const wsUrl = await wsPromise;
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
    const waitFor = async (expr, timeoutMs = 10000, label = expr) => {
      const t0 = Date.now();
      while (Date.now() - t0 < timeoutMs) {
        if (await cdp.eval(`Boolean(${expr})`)) return;
        await sleep(50);
      }
      throw new Error(`waitFor timeout (${label})`);
    };

    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/app.html` });
    await waitFor('!!window.__edgeHook', 8000, 'edgeHook');
    const summary = await callBridge('project.summary');
    await cdp.eval(`window.__projectOpened(${JSON.stringify(summary)})`);
    await waitFor('window.__edgeHook.state.scene === "hub"', 6000, 'hub loaded');

    // =========================================================================
    // Shot 1: Transwell「结晶紫面积 %」with HSB purple overlay rejecting gray pores
    // =========================================================================
    await cdp.eval(`document.querySelector('[data-hub-enter="transwell"]')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "wb" && window.__edgeHook.state.quant.mode === "transwell"', 6000, 'transwell mode');
    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      h.state.quant.group = 'OE';
      h.state.quant.sample = 'OE-Field1';
      await h.openImage('images/Transwell_OE_48bit.tif', 'gray');
      document.getElementById('btn-tw-mode-stain')?.click();
    })()`);
    await waitFor('document.getElementById("threshold-mask-img")?.naturalWidth > 0 && window.__edgeHook.state.quant.transwellStainResult?.stainAreaPct > 40', 10000, 'hsb purple overlay ready');
    // Save one measurement so records table & Send-to-Prism button are live!
    await cdp.eval(`(async () => {
      await window.__edgeHook.action('quant-measure');
      document.querySelectorAll('.toasts .toast').forEach(e => e.remove());
    })()`);
    await sleep(200);

    const twAudit = await cdp.eval(`(() => {
      const img = document.getElementById('wb-image');
      const mask = document.getElementById('threshold-mask-img');
      const ir = img.getBoundingClientRect();
      const mr = mask.getBoundingClientRect();
      const st = document.getElementById('stage');
      const cardText = document.getElementById('w1-live-card')?.innerText || '';
      return {
        maxDeltaPx: Number(Math.max(Math.abs(ir.left - mr.left), Math.abs(ir.top - mr.top), Math.abs(ir.width - mr.width), Math.abs(ir.height - mr.height)).toFixed(2)),
        overflowX: st ? st.scrollWidth - st.clientWidth : 999,
        stainPct: window.__edgeHook.state.quant.transwellStainResult?.stainAreaPct,
        hasLiveCardPct: cardText.includes('结晶紫阳性面积占比') && cardText.includes('%'),
      };
    })()`);
    assertCheck(
      twAudit.maxDeltaPx <= 1.0 && twAudit.overflowX <= 1 && twAudit.hasLiveCardPct && Math.abs(twAudit.stainPct - fixtures.oeGtPct) < 1.5,
      'V082-EDGE-01 Transwell HSB purple overlay aligns <=1px, zero overflow, live KPI card accurate',
      JSON.stringify(twAudit)
    );
    await saveShot('v082-01-transwell-hsb-purple-mask.png');

    // =========================================================================
    // Shot 2: CCK-8 Multi-Timepoint 24h / 48h / 72h Mean ± SD Line Chart in Prism
    // =========================================================================
    await cdp.eval(`document.getElementById('btn-exp-hub')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "hub" && !!document.getElementById("experiment-hub")', 5000, 'back to hub');
    await cdp.eval(`document.querySelector('[data-hub-enter="cck8"]')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "cck8" && !!document.getElementById("cck8-workspace")', 6000, 'entered cck8');

    const b64Files = fixtures.xlsxPaths.map(p => ({ name: path.basename(p), contentBase64: fs.readFileSync(p).toString('base64') }));
    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method: 'data.import_files', params: { files: ${JSON.stringify(b64Files)}, addToCck8: true, expandSheets: true } }) }).then(r => r.json());
      const sharedWells = {};
      for (let c = 3; c <= 8; c++) {
        sharedWells['C' + c] = 'blank';
        sharedWells['D' + c] = 'ctrl';
        sharedWells['E' + c] = 'grp-1';
      }
      const groups = [
        { id: 'blank', name: '空白 (Blank)', role: 'blank', color: '#94A3B8', dose: null },
        { id: 'ctrl', name: 'NC', role: 'control', color: '#475569', dose: 0 },
        { id: 'grp-1', name: 'GeneX-OE', role: 'treatment', color: '#2563EB', dose: 1 },
      ];
      await h.cck8.patch({ mode: 'proliferation', metric: 'net_od', chartStyle: 'line', groups, shareLayout: true, sharedWells });
    })()`);
    await waitFor('document.querySelectorAll(".cck8-src-card").length === 3 && document.getElementById("cck8-chart-style-sel")?.value === "line"', 6000, 'cck8 3 files + line style ready');
    await cdp.eval(`document.getElementById('btn-cck8-send-prism')?.click()`);
    await waitFor('window.__edgeHook.state.scene === "data" && !!document.querySelector(".prism-paper-canvas svg path[data-role=\\"grouped-line\\"]")', 10000, 'cck8 line chart in prism');
    await sleep(250);
    await cdp.eval(`document.querySelectorAll('.toasts .toast').forEach(e => e.remove())`);

    const lineAudit = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const txt = svg ? svg.textContent || '' : '';
      const st = document.getElementById('stage');
      return {
        lineCount: svg ? svg.querySelectorAll('path[data-role="grouped-line"]').length : 0,
        hasErrorBars: !!svg?.querySelector('g[data-role="error-bars"] line'),
        hasAllTimepoints: ['24h', '48h', '72h'].every(t => txt.includes(t)),
        hasBothGroups: txt.includes('NC') && txt.includes('GeneX-OE'),
        overflowX: st ? st.scrollWidth - st.clientWidth : 999,
      };
    })()`);
    assertCheck(
      lineAudit.lineCount === 2 && lineAudit.hasErrorBars && lineAudit.hasAllTimepoints && lineAudit.hasBothGroups && lineAudit.overflowX <= 1,
      'V082-EDGE-02 CCK-8 multi-timepoint 24h/48h/72h Mean ± SD line chart renders cleanly in Prism',
      JSON.stringify(lineAudit)
    );
    await saveShot('v082-02-cck8-line-chart.png');

    assertCheck(
      cdp.exceptions.length === 0 && cdp.consoleErrors.length === 0,
      'V082-EDGE-03 Zero JS exceptions & zero console errors',
      JSON.stringify({ exceptions: cdp.exceptions, consoleErrors: cdp.consoleErrors })
    );

    console.log(JSON.stringify({
      task: 'V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY',
      pass: true,
      checkCount: checks.length,
      checks,
      twAudit,
      lineAudit,
    }, null, 2));
  } finally {
    try { cdp?.close(); } catch (_) {}
    try { edge.kill('SIGKILL'); } catch (_) {}
    try { server.close(); } catch (_) {}
    try { await Promise.race([callBridge('runtime.close', {}), sleep(1500)]); } catch (_) {}
    try { bridge.kill('SIGTERM'); } catch (_) {}
    try { fs.rmSync(tmpRoot, { recursive: true, force: true }); } catch (_) {}
  }
}

main().catch(err => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
