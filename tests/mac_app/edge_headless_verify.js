#!/usr/bin/env node
'use strict';

/**
 * MAC-APP-12C real headless Microsoft Edge DOM/ComputedStyle/latency/input verification.
 * Never opens a visible browser window. Uses Node 24 stdlib (http, fs, child_process, WebSocket)
 * and loads the real packaged Web assets backed by the real mac_bridge.py process.
 */
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const zlib = require('zlib');
const { spawn } = require('child_process');

const EDGE_PATH = '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';
const DEFAULT_APP = path.resolve(__dirname, '../../构建/mac-app/实验档案工作站.app');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
};

function makeWbStripPng(w = 800, h = 220, equal = false, target = false) {
  const raw = Buffer.alloc((w + 1) * h);
  const centers = [160, 320, 480, 640];
  for (let y = 0; y < h; y++) {
    raw[y * (w + 1)] = 0;
    for (let x = 0; x < w; x++) {
      let v = 236;
      for (let i = 0; i < centers.length; i++) {
        const dx = Math.abs(x - centers[i]);
        const dy = Math.abs(y - 110);
        if (dx < 34 && dy < 20) {
          v -= Math.round((target ? [90, 114, 158, 167][i] : 110 + i * 12) * (1 - dx / 40) * (1 - dy / 26));
        }
      }
      if (equal) {
        v = x >= 120 && x < 650 && y >= 80 && y < 300 ? 236 : 0;
        if (y >= 170 && y < 210 && [193,321,449,577].some(c => x >= c-30 && x < c+30)) v = 50;
      }
      raw[y * (w + 1) + 1 + x] = Math.max(0, Math.min(255, v));
    }
  }
  const crcTab = [];
  for (let n = 0; n < 256; n++) {
    let k = n;
    for (let j = 0; j < 8; j++) k = k & 1 ? 0xedb88320 ^ (k >>> 1) : k >>> 1;
    crcTab[n] = k >>> 0;
  }
  const crc = b => {
    let k = 0xffffffff;
    for (const x of b) k = crcTab[(k ^ x) & 255] ^ (k >>> 8);
    return (k ^ 0xffffffff) >>> 0;
  };
  const chunk = (t, data) => {
    const ty = Buffer.from(t);
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length, 0);
    const c = Buffer.alloc(4);
    c.writeUInt32BE(crc(Buffer.concat([ty, data])), 0);
    return Buffer.concat([len, ty, data, c]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0);
  ihdr.writeUInt32BE(h, 4);
  ihdr[8] = 8;
  ihdr[9] = 0;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function removeDirSafe(dir) {
  for (let i = 0; i < 6; i++) {
    try { fs.rmSync(dir, { recursive: true, force: true }); return; }
    catch (_) { const t = Date.now() + 120; while (Date.now() < t) { /* backoff */ } }
  }
}

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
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
        const why = this.closeReason || `code=${ev?.code ?? 'unknown'}`;
        this._rejectAllPending(why);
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
  send(method, params = {}, timeoutMs = 20000) {
    const id = ++this.seq;
    const hint = params?.expression ? ' expr=' + String(params.expression).slice(0, 80).replace(/\s+/g, ' ') : '';
    if (this.closed || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      const why = this.closeReason ? `, reason=${this.closeReason}` : '';
      return Promise.reject(new Error(`CDP WebSocket not open (readyState=${this.ws?.readyState}${why}) on ${method} (id=${id})${hint}`));
    }
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`CDP timeout after ${timeoutMs}ms on ${method} (id=${id})${hint}`));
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
  async mouse(type, x, y, button = 'left', buttons = 1, clickCount = 1) {
    await this.send('Input.dispatchMouseEvent', { type, x: Math.round(x), y: Math.round(y), button, buttons, clickCount });
  }
  async clickAt(x, y, button = 'left') {
    const btnMask = button === 'right' ? 2 : 1;
    await this.mouse('mouseMoved', x, y, 'none', 0, 0);
    await this.mouse('mousePressed', x, y, button, btnMask, 1);
    await this.mouse('mouseReleased', x, y, button, 0, 1);
  }
  async drag(x0, y0, x1, y1, steps = 8, button = 'left') {
    const btnMask = button === 'right' ? 2 : 1;
    await this.mouse('mouseMoved', x0, y0, 'none', 0, 0);
    await this.mouse('mousePressed', x0, y0, button, btnMask, 1);
    for (let i = 1; i <= steps; i++) {
      const f = i / steps;
      await this.mouse('mouseMoved', x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, button, btnMask, 0);
      await sleep(10);
    }
    await this.mouse('mouseReleased', x1, y1, button, 0, 1);
  }
  close() { try { this.ws?.close(); } catch (_) {} }
}

async function runEdgeVerify(appPath = DEFAULT_APP, scenario = null) {
  if (!fs.existsSync(EDGE_PATH)) throw new Error('Microsoft Edge not found at ' + EDGE_PATH);
  const resources = path.join(appPath, 'Contents/Resources');
  const webRoot = path.join(resources, 'Web');
  const ij = path.join(resources, 'ImageJ');
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'mac12c-edge-'));

  const env = {
    ...process.env, TMPDIR: tmp, PYTHONDONTWRITEBYTECODE: '1',
    LABARCHIVE_USER_PRESETS_PATH: path.join(tmp, 'user_presets.json'),
    LABARCHIVE_UPDATER_PREFS_PATH: path.join(tmp, 'updater_prefs.json'),
    LABARCHIVE_IMAGEJ_JAVA: path.join(ij, 'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR: path.join(ij, 'ij-1.54p.jar'),
    LABARCHIVE_IMAGEJ_HELPER_CLASSES: path.join(ij, 'helper/ImageJHelper.class'),
    PYTHONPATH: path.join(resources, 'AppRuntime'),
  };
  const bridge = spawn('/usr/bin/python3', ['-B', path.join(resources, 'AppRuntime/runtime/mac_bridge.py')], { env });
  let rpcBuf = '';
  let bridgeStderr = '';
  const rpcPending = new Map();
  let rpcSeq = 10;
  const bridgeErrors = [];
  const rpcTimings = [];
  const bridgeExit = new Promise(resolve => bridge.on('exit', resolve));
  bridge.stderr.on('data', chunk => {
    bridgeStderr += chunk.toString();
    if (bridgeStderr.length > 4096) bridgeStderr = bridgeStderr.slice(-4096);
  });
  bridge.stdout.on('data', chunk => {
    rpcBuf += chunk.toString();
    let idx;
    while ((idx = rpcBuf.indexOf('\n')) >= 0) {
      const line = rpcBuf.slice(0, idx);
      rpcBuf = rpcBuf.slice(idx + 1);
      if (!line.trim()) continue;
      let msg;
      try { msg = JSON.parse(line); } catch (_) { continue; }
      if (msg.error) bridgeErrors.push(msg.error);
      const fn = rpcPending.get(msg.id);
      if (fn) { rpcPending.delete(msg.id); fn(msg); }
    }
  });
  const callBridge = (method, params = {}) => new Promise(resolve => {
    const id = ++rpcSeq;
    const t0 = performance.now();
    rpcPending.set(id, msg => {
      rpcTimings.push({ method, ms: Math.round((performance.now() - t0) * 100) / 100, previewUnchanged: !!msg?.result?.previewUnchanged });
      resolve(msg);
    });
    bridge.stdin.write(JSON.stringify({ id, method, params }) + '\n');
  });

  const bridgeShim = `<script>
window.__edgeHook = null;
window.__hostCopies = [];
window.__rpcMethods = [];
window.__MAC_APP_TEST_HOOK__ = h => { window.__edgeHook = h; };
window.webkit = {
  messageHandlers: {
    labarchive: {
      postMessage(msg) {
        if (msg && msg.method) window.__rpcMethods.push(msg.method);
        if (window.__failNextSync && msg.method === 'wb_slot.sync_blot') {
          window.__failNextSync=false;
          Promise.resolve().then(()=>window.__labReply(msg.id,{ok:false,error:{message:'simulated save failure'}}));
          return;
        }
        if (msg && msg.method === 'host.copyToClipboard') {
          window.__hostCopies.push({ t: performance.now(), params: msg.params || {} });
          if (msg.id) {
            Promise.resolve().then(() => window.__labReply?.(msg.id, { ok: true, result: { copied: true, mode: msg.params?.mode, dpi: msg.params?.dpi } }));
          }
          return;
        }
        if (msg && String(msg.method || '').startsWith('host.')) {
          if (msg.id) window.__labReply?.(msg.id, { ok: true, result: {} });
          return;
        }
        fetch('/rpc', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ method: msg.method, params: msg.params || {} })
        }).then(r => r.json()).then(res => {
          window.__labReply?.(msg.id, res);
        }).catch(err => {
          window.__labReply?.(msg.id, { ok: false, error: { message: String(err) } });
        });
      }
    }
  }
};
</script>`;

  const server = http.createServer((req, res) => {
    const urlPath = (req.url || '/').split('?')[0];
    if (req.method === 'POST' && urlPath === '/rpc') {
      let body = '';
      req.on('data', d => { body += d.toString(); });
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
    const filePath = path.join(webRoot, path.normalize(rel));
    if (!filePath.startsWith(webRoot) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404); res.end('Not found'); return;
    }
    const ext = path.extname(filePath).toLowerCase();
    let content = fs.readFileSync(filePath);
    if (rel === 'app.html') {
      const html = content.toString('utf8').replace('<script src="prism.js">', bridgeShim + '\n<script src="prism.js">');
      content = Buffer.from(html, 'utf8');
    }
    res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
    res.end(content);
  });

  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;

  let edge = null;
  let cdp = null;
  let edgeSessionSeq = 0;
  const allExceptions = [];
  const allConsoleErrors = [];
  const checks = [];

  const closeEdgeSession = async () => {
    if (cdp) {
      if (cdp.exceptions.length) allExceptions.push(...cdp.exceptions.splice(0));
      if (cdp.consoleErrors.length) allConsoleErrors.push(...cdp.consoleErrors.splice(0));
      try { cdp.close(); } catch (_) {}
      cdp = null;
    }
    if (edge) {
      const proc = edge;
      edge = null;
      if (proc.exitCode === null) {
        try { proc.kill('SIGTERM'); } catch (_) {}
        await Promise.race([new Promise(r => proc.once('exit', r)), sleep(2000)]);
        if (proc.exitCode === null) {
          try { proc.kill('SIGKILL'); } catch (_) {}
          await Promise.race([new Promise(r => proc.once('exit', r)), sleep(1000)]);
        }
      }
    }
  };

  // Start a fresh headless Edge session so no single windowless GUI app instance
  // approaches macOS loginwindow's 30s Background Task Management (BTM) force-quit limit.
  const openEdgeSession = async (width = 1360, height = 960) => {
    await closeEdgeSession();
    const edgeProfile = path.join(tmp, `edge-profile-${++edgeSessionSeq}`);
    fs.mkdirSync(edgeProfile, { recursive: true });
    edge = spawn(EDGE_PATH, [
      '--headless=new', '--disable-gpu', '--disable-dev-shm-usage',
      '--no-first-run', '--no-default-browser-check', '--disable-extensions',
      '--disable-background-networking', '--disable-component-update',
      '--disable-background-timer-throttling', '--disable-backgrounding-occluded-windows',
      '--disable-renderer-backgrounding', '--disable-ipc-flooding-protection',
      '--disable-sync', '--metrics-recording-only',
      `--window-size=${width},${height}`, '--remote-debugging-port=0',
      '--user-data-dir=' + edgeProfile, 'about:blank',
    ], { stdio: ['ignore', 'ignore', 'pipe'] });

    const wsBrowser = await new Promise((resolve, reject) => {
      let errText = '';
      const timer = setTimeout(() => reject(new Error('Edge CDP startup timeout: ' + errText)), 15000);
      edge.stderr.on('data', d => {
        const s = d.toString();
        errText = (errText + s).slice(-8192);
        const m = s.match(/DevTools listening on (ws:\/\/[^\s]+)/);
        if (m) { clearTimeout(timer); resolve(m[1]); }
      });
      edge.once('exit', code => { clearTimeout(timer); reject(new Error('Edge exited early: ' + code + ' ' + errText)); });
    });

    const dbgPort = new URL(wsBrowser).port;
    const targets = await (await fetch(`http://127.0.0.1:${dbgPort}/json/list`)).json();
    const pageTarget = targets.find(t => t.type === 'page') || targets[0];
    cdp = new CDPClient(pageTarget.webSocketDebuggerUrl);
    await cdp.connect();
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false });

    const loadedP = new Promise((resolve, reject) => {
      const handler = ev => {
        const m = JSON.parse(String(ev.data));
        if (m.method === 'Page.loadEventFired') { cdp.ws.removeEventListener('message', handler); resolve(); }
      };
      cdp.ws.addEventListener('message', handler);
      cdp.ws.addEventListener('close', () => reject(new Error('CDP WebSocket closed before Page.loadEventFired')), { once: true });
    });
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/app.html` });
    await loadedP;
  };
  const shotDir = process.env.EDGE_SHOT_DIR || '';
  const shotPrefix = process.env.EDGE_SHOT_PREFIX || '';
  if (shotDir) fs.mkdirSync(shotDir, { recursive: true });
  const saveShot = async (name) => {
    if (!shotDir || (shotPrefix && !name.startsWith(shotPrefix))) return;
    for (let attempt = 0; attempt < 2; attempt++) {
      await cdp.eval(`new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))`).catch(() => {});
      let timer = null;
      try {
        const shot = await Promise.race([
          cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true }),
          new Promise((_, rej) => { timer = setTimeout(() => rej(new Error('captureScreenshot timeout')), 10000); }),
        ]);
        if (shot?.data) {
          fs.writeFileSync(path.join(shotDir, name), Buffer.from(shot.data, 'base64'));
          return;
        }
      } catch (err) {
        if (attempt === 1) throw err;
      } finally {
        if (timer) clearTimeout(timer);
      }
    }
  };
  const assertCheck = (ok, label, detail = '') => {
    if (!ok) throw new Error(`EDGE_FAIL: ${label}${detail ? ' -> ' + detail : ''}`);
    checks.push(label);
  };

  try {
    const created = await callBridge('project.create_demo', { parent: tmp });
    if (!created.ok) throw new Error('project.create_demo failed');
    const rootDir = created.result.projectPath;
    fs.writeFileSync(path.join(rootDir, 'images/edge_wb.png'), makeWbStripPng(800, 220));
    fs.writeFileSync(path.join(rootDir, 'images/align.png'), makeWbStripPng(800,600,true));
    created.result.files.push({ path: 'images/align.png', extension: '.png', bytes: 100 });
    created.result.files.push({ path: 'images/edge_wb.png', extension: '.png', bytes: 100 });

    // A deskewed copy of the denominator produces constant ratios. Give the
    // Welch summary test independent target intensities with nonzero variance.
    fs.writeFileSync(path.join(rootDir, 'images/TargetA.png'), makeWbStripPng(800,220,false,true));
    created.result.files.push({path:'images/TargetA.png',extension:'.png',bytes:100});
    await openEdgeSession(1360, 960);
    if (scenario) return await scenario({cdp, callBridge, created, rootDir, checks, assertCheck, saveShot, bridgeErrors, rpcTimings, sleep});
    if (process.env.CLOUD_SHOTS === '1') {
      await cdp.eval('window.__edgeHook.startup.catch(()=>{})');
      await cdp.eval('window.__edgeHook.acceptProject(null)');
      await sleep(3400);
      assertCheck(await cdp.eval('!!document.querySelector("#welcome-open") && document.querySelector("#cloud-badge").hidden'), 'welcome without project');
      await saveShot('01-welcome.png');
      await cdp.send('Emulation.setDeviceMetricsOverride', {width:1440,height:1320,deviceScaleFactor:1,mobile:false});
      await cdp.eval(`(() => {
        const h = window.__edgeHook;
        h.acceptProject(${JSON.stringify(created.result)});
        document.querySelector('#cloud-badge').click();
      })()`);
      for(let i=0;i<60 && !await cdp.eval('!!document.querySelector("#cloud-mode")');i++) await sleep(50);
      assertCheck(await cdp.eval('!!document.querySelector("#cloud-mode") && !document.querySelector("#cloud-badge").hidden'), 'cloud cards and badge');
      await cdp.eval(`document.querySelector('#cloud-panel').scrollIntoView({block:'center'})`);
      await sleep(3500);
      assertCheck(await cdp.eval(`document.querySelector('[data-cloud="sync"]').getBoundingClientRect().bottom < innerHeight - 35`), 'sync controls in viewport');
      await saveShot('02-step4-cloud.png');
      return {pass:true,checks};
    }
    await sleep(300);

    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      await h.startup.catch(() => {});
      h.acceptProject(${JSON.stringify(created.result)});
      h.state.scene = 'wb';
      h.state.quant.wbLayout = 'notebook';
      h.render();
      await h.nbOpenStripImage('blot-1-internal-1', 'images/edge_wb.png');
    })()`);
    await sleep(120);

    // 1. Verify ALL redundant buttons are absent!
    const uiClean = await cdp.eval(`(() => {
      const txt = document.getElementById('stage').textContent || '';
      return {
        hasPanBtn: txt.includes('拖动画布'),
        hasCopyRef: txt.includes('一键照搬') || txt.includes('套用同胶框布局'),
        hasMoveAll: txt.includes('整排平移'),
        hasClearBtn: !!document.querySelector('[data-nb-clear-boxes]'),
      };
    })()`);
    assertCheck(!uiClean.hasPanBtn && !uiClean.hasCopyRef && !uiClean.hasMoveAll && !uiClean.hasClearBtn, 'edge zero redundant buttons rendered', JSON.stringify(uiClean));

    // Scroll strip cleanly into view and draw 1st box + stamp 2nd & 3rd boxes!
    const sr = await cdp.eval(`(() => {
      const ov = document.querySelector('[data-nb-box-overlay="blot-1-internal-1"]');
      ov.scrollIntoView({ block: 'center' });
      const r = ov.getBoundingClientRect();
      return { left: r.left, top: r.top, width: r.width, height: r.height };
    })()`);
    await cdp.drag(sr.left + sr.width * 0.14, sr.top + sr.height * 0.34, sr.left + sr.width * 0.26, sr.top + sr.height * 0.66, 8);
    await cdp.eval(`(async () => { const s = window.__edgeHook.ensureNotebook().blots[0].strips[0]; for (let i=0;i<60&&s.profile.bands.length<1;i++) await new Promise(r=>setTimeout(r,20)); })()`);
    const sr2 = await cdp.eval(`(() => { const r = document.querySelector('[data-nb-box-overlay="blot-1-internal-1"]').getBoundingClientRect(); return { left:r.left, top:r.top, width:r.width, height:r.height }; })()`);
    await cdp.clickAt(sr2.left + sr2.width * 0.40, sr2.top + sr2.height * 0.50);
    await sleep(60);
    await cdp.clickAt(sr2.left + sr2.width * 0.60, sr2.top + sr2.height * 0.50);
    await cdp.eval(`(async () => { const s = window.__edgeHook.ensureNotebook().blots[0].strips[0]; for (let i=0;i<60&&s.profile.bands.length<3;i++) await new Promise(r=>setTimeout(r,20)); })()`);
    const count3 = await cdp.eval(`document.querySelectorAll('[data-nb-box-drag]').length`);
    assertCheck(count3 === 3, 'edge draw 1st + stamp 2nd & 3rd boxes = 3 boxes', String(count3));

    // Resize SE handle on box 1 -> all 3 boxes resize uniformly, zero scroll jump!
    const b1 = await cdp.eval(`(() => { const r = document.querySelector('[data-nb-box-drag="1"]').getBoundingClientRect(); return { cx: r.left+r.width/2, cy: r.top+r.height/2 }; })()`);
    await cdp.clickAt(b1.cx, b1.cy);
    await sleep(40);
    const seBefore = await cdp.eval(`(() => {
      const wc = document.querySelector('.work-content');
      const r = document.querySelector('[data-nb-box-handle="se"][data-nb-box-num="1"]').getBoundingClientRect();
      const s = window.__edgeHook.ensureNotebook().blots[0].strips[0];
      return { x: r.left+r.width/2, y: r.top+r.height/2, boxW: s.profile.boxW, scrollTop: wc?wc.scrollTop:0 };
    })()`);
    await cdp.drag(seBefore.x, seBefore.y, seBefore.x + 16, seBefore.y + 10, 6);
    await cdp.eval(`(async () => { const s = window.__edgeHook.ensureNotebook().blots[0].strips[0]; for (let i=0;i<60&&s.profile.boxW===${seBefore.boxW};i++) await new Promise(r=>setTimeout(r,20)); })()`);
    const rsOut = await cdp.eval(`(() => {
      const s = window.__edgeHook.ensureNotebook().blots[0].strips[0];
      const wc = document.querySelector('.work-content');
      return { wSet: [...new Set(s.profile.bands.map(b=>b.box.width))], hSet: [...new Set(s.profile.bands.map(b=>b.box.height))], boxW: s.profile.boxW, scrollTop: wc?wc.scrollTop:0 };
    })()`);
    assertCheck(rsOut.boxW > seBefore.boxW && rsOut.wSet.length === 1 && rsOut.hSet.length === 1 && Math.abs(rsOut.scrollTop - seBefore.scrollTop) <= 4, 'edge SE handle resizes all 3 boxes uniformly with zero scroll jump', JSON.stringify(rsOut));

    // 2. 4x layout zoom check (no CSS scale transform, crisp constant pixels!)
    await cdp.eval(`window.__edgeHook.nbSetCardZoom('blot-1-internal-1', 4)`);
    await sleep(60);
    const zoom4 = await cdp.eval(`(() => {
      const vp = document.querySelector('[data-nb-card-viewport="blot-1-internal-1"]');
      const world = document.querySelector('[data-nb-card-world="blot-1-internal-1"]');
      const box = document.querySelector('[data-nb-box-drag="1"]');
      const tr = box.querySelector('.wb-nb-ubox-tag').getBoundingClientRect();
      const dr = box.querySelector('.wb-nb-ubox-del').getBoundingClientRect();
      return {
        worldTransform: getComputedStyle(world).transform,
        overflowX: getComputedStyle(vp).overflowX,
        scrollWidth: vp.scrollWidth, clientWidth: vp.clientWidth,
        borderTopPx: parseFloat(getComputedStyle(box).borderTopWidth),
        tagH: tr.height, delW: dr.width, delH: dr.height,
        delOpacity: parseFloat(getComputedStyle(box.querySelector('.wb-nb-ubox-del')).opacity),
      };
    })()`);
    assertCheck(zoom4.worldTransform === 'none' && zoom4.overflowX === 'auto' && zoom4.scrollWidth > zoom4.clientWidth && zoom4.borderTopPx <= 2.5 && zoom4.tagH <= 24 && zoom4.delW <= 24 && zoom4.delH <= 24 && zoom4.delOpacity >= 0.7, 'edge 4x layout zoom crisp constant pixels & overflow:auto', JSON.stringify(zoom4));

    // 3. 3x zoom REAL RIGHT-BUTTON DRAG 120px -> pans scrollLeft & does NOT open context menu!
    await cdp.eval(`window.__edgeHook.nbSetCardZoom('blot-1-internal-1', 3)`);
    await sleep(60);
    const rpStart = await cdp.eval(`(() => {
      const vp = document.querySelector('[data-nb-card-viewport="blot-1-internal-1"]');
      vp.scrollIntoView({ block: 'center' });
      const r = vp.getBoundingClientRect();
      return { x: r.left + r.width * 0.65, y: r.top + r.height * 0.5, sl0: vp.scrollLeft };
    })()`);
    await cdp.drag(rpStart.x, rpStart.y, rpStart.x - 120, rpStart.y, 8, 'right');
    await sleep(80);
    const rpAfter = await cdp.eval(`(() => {
      const vp = document.querySelector('[data-nb-card-viewport="blot-1-internal-1"]');
      return { scrollLeft: vp.scrollLeft, menuOpen: !!document.getElementById('wb-nb-ctx-menu') };
    })()`);
    assertCheck(rpAfter.scrollLeft >= rpStart.sl0 + 40 && !rpAfter.menuOpen, 'edge right-button drag 120px pans scrollLeft without opening menu', JSON.stringify({ rpStart, rpAfter }));

    // Reset zoom to 1x, short right-click (<4px) on box 1 -> opens custom nested context menu!
    await cdp.eval(`window.__edgeHook.nbSetCardZoom('blot-1-internal-1', 1)`);
    await sleep(50);
    const bxPos = await cdp.eval(`(() => { const r = document.querySelector('[data-nb-box-drag="1"]').getBoundingClientRect(); return { x: r.left + r.width/2, y: r.top + r.height/2 }; })()`);
    await cdp.clickAt(bxPos.x, bxPos.y, 'right');
    await sleep(50);
    const menuInfo = await cdp.eval(`(() => {
      const m = document.getElementById('wb-nb-ctx-menu');
      const txt = m ? m.textContent : '';
      return { open: !!m, txt };
    })()`);
    assertCheck(
      menuInfo.open && menuInfo.txt.includes('删除此框') && menuInfo.txt.includes('标为 Marker') &&
      menuInfo.txt.includes('清空全部框') && menuInfo.txt.includes('自动找条带') && menuInfo.txt.includes('切换测量方式'),
      'edge short right-click on box opens full custom context menu', JSON.stringify(menuInfo)
    );

    // 4. Nested submenu: 切换测量方式 -> 波峰切分（旧版） -> 等宽框逐道（推荐）!
    const subBtn = await cdp.eval(`(() => { const r = document.querySelector('[data-nb-ctx-sub="qmethod"]').getBoundingClientRect(); return { x: r.left+r.width/2, y: r.top+r.height/2 }; })()`);
    await cdp.mouse('mouseMoved', subBtn.x, subBtn.y, 'none', 0, 0);
    await sleep(60);
    const ppBtn = await cdp.eval(`(() => {
      const b = document.querySelector('[data-nb-ctx="qmethod|profile_peak"]');
      const r = b ? b.getBoundingClientRect() : null;
      return r ? { x: r.left+r.width/2, y: r.top+r.height/2 } : null;
    })()`);
    assertCheck(!!ppBtn, 'edge hovering 切换测量方式 opens nested submenu');
    const switchStart = performance.now();
    await cdp.clickAt(ppBtn.x, ppBtn.y);
    const card = '[data-nb-canvas="blot-1-internal-1"] [data-nb-strip-overlay]';
    const curve = '[data-nb-profile-svg="blot-1-internal-1"]';
    const line = card + ' [data-nb-split-drag]';
    const hit = curve + ' .wb-split-hit';
    const strip = 'window.__edgeHook.ensureNotebook().blots[0].strips[0]';
    const lines = () => cdp.eval(strip + '.profile.boundaries.slice(1,-1)');
    const point = (sel, ratio=.5) => cdp.eval(`(() => {
      const el=document.querySelector(${JSON.stringify(sel)});
      if (!el) throw Error('Missing '+${JSON.stringify(sel)});
      el.scrollIntoView({block:'center'});
      const r=el.getBoundingClientRect();
      return [r.left+r.width*${ratio},r.top+r.height*.57];
    })()`);
    async function until(test, label) {
      for (let i=0;i<100;i++) {
        if (await test()) return;
        await sleep(3);
      }
      throw Error('No response: '+label+' '+JSON.stringify(await lines()));
    }
    await until(()=>cdp.eval(strip+'.quantMethod==="profile_peak"'), 'peak switch');
    // V0.2.1: Switching to profile_peak immediately enters direct-draw mode with drawer collapsed & ONLY 1 strip image!
    const peakInit = await cdp.eval(`(() => {
      const s = ${strip};
      const cardEl = document.querySelector('[data-nb-strip="blot-1-internal-1"]');
      const drawEl = document.querySelector('[data-nb-peak-draw="blot-1-internal-1"]');
      const hintEl = document.querySelector('[data-nb-card-hint="blot-1-internal-1"]');
      const toolsEl = cardEl?.querySelector('.wb-nb-card-tools');
      const cardImgs = document.querySelectorAll('[data-nb-strip="blot-1-internal-1"] img').length;
      const dupImgs = document.querySelectorAll('.wb-nb-drawer-strip').length;
      const stEl = document.getElementById('nb-status');
      const cR = cardEl.getBoundingClientRect(), hR = hintEl.getBoundingClientRect();
      const dCS = drawEl ? getComputedStyle(drawEl) : null;
      return {
        drawMode: !!s.peakDrawMode, expanded: !!s.expanded, hasDrawEl: !!drawEl,
        hintText: hintEl?.textContent || '',
        hintNoClip: hintEl.scrollWidth <= hintEl.clientWidth + 2 && hR.left >= cR.left - 1 && hR.right <= cR.right + 1,
        zoomBtns: cardEl.querySelectorAll('[data-nb-card-zoom]').length,
        drawBorderStyle: dCS ? dCS.borderTopStyle : '',
        pillHidden: !!drawEl?.querySelector('[data-nb-peak-pill]')?.hidden,
        staleValsHidden: !cardEl.querySelector('.wb-nb-lane-values'),
        hasVp: !!cardEl.querySelector('[data-nb-card-viewport]'),
        cardImgs, dupImgs,
        statusTxt: stEl?.textContent || '',
      };
    })()`);
    assertCheck(peakInit.drawMode && !peakInit.expanded && peakInit.hasDrawEl &&
      peakInit.hintText.includes('按住左键在条带上直接拉出一个大方框') && peakInit.hintNoClip &&
      peakInit.zoomBtns === 3 && peakInit.hasVp &&
      peakInit.drawBorderStyle === 'none' && peakInit.pillHidden && peakInit.staleValsHidden &&
      peakInit.cardImgs === 1 && peakInit.dupImgs === 0,
      'edge V0.2.2 switching to profile_peak opens unclipped full-width hint, zoom controls, zero pre-drawn border, single image & collapsed drawer',
      JSON.stringify(peakInit));
    assertCheck(!peakInit.statusTxt.includes('✅'),
      'edge V0.2.1 topbar #nb-status contains zero lonely ✅ emoji', JSON.stringify(peakInit.statusTxt));
    // Drag big ROI box directly on the image to generate curve & split lines!
    const initDrawBox = await cdp.eval(`(() => {
      const el = document.querySelector('[data-nb-peak-draw="blot-1-internal-1"]');
      el.scrollIntoView({ block: 'center' });
      const r = el.getBoundingClientRect();
      return { x0: r.left + r.width * 0.02, x1: r.left + r.width * 0.98, y0: r.top + r.height * 0.12, y1: r.top + r.height * 0.88 };
    })()`);
    const drawStart = performance.now();
    await cdp.drag(initDrawBox.x0, initDrawBox.y0, initDrawBox.x1, initDrawBox.y1, 6);
    await until(()=>cdp.eval(`!${strip}.peakDrawMode && !!document.querySelector('${curve}') && !!document.querySelector('${card}')`), 'peak curve after big-box draw');
    const peakMs = {switch:performance.now()-switchStart, drawToCurve:performance.now()-drawStart};
    const peakSingle = await cdp.eval(`(() => {
      const cardImgs = document.querySelectorAll('[data-nb-strip="blot-1-internal-1"] img').length;
      const dupImgs = document.querySelectorAll('.wb-nb-drawer-strip').length;
      const imgR = document.getElementById('nb-img-blot-1-internal-1').getBoundingClientRect();
      const cvR = document.querySelector('${curve}').getBoundingClientRect();
      return { cardImgs, dupImgs, curveBelow: cvR.top >= imgR.bottom - 2, curveH: cvR.height };
    })()`);
    assertCheck(peakSingle.cardImgs === 1 && peakSingle.dupImgs === 0 && peakSingle.curveBelow && peakSingle.curveH > 0,
      'edge V0.2.1 peak card renders single main strip image + curve directly underneath (zero duplicate drawer image)',
      JSON.stringify(peakSingle));
    // Expand drawer explicitly to check auto-crop toggle AND confirm still zero duplicate drawer image!
    await cdp.eval(`document.querySelector('[data-nb-toggle-drawer="blot-1-internal-1"]').click()`);
    await sleep(60);
    assertCheck(await cdp.eval('window.__edgeHook.state.userPresets.wbAutoCrop===true && !document.querySelector(".wb-nb-topbar #nb-auto-crop-toggle") && document.querySelector(".wb-nb-drawer #nb-auto-crop-toggle").checked && document.querySelectorAll(".wb-nb-drawer-strip").length===0 && document.querySelectorAll("[data-nb-strip=\\"blot-1-internal-1\\"] img").length===1'), 'edge default auto-crop in drawer with zero duplicate strip image');
    // V0.2.2: Auto-crop toggle label must stay compact (never stretched full-row width)!
    const toggleW = await cdp.eval(`document.querySelector('.wb-nb-drawer #nb-auto-crop-toggle')?.closest('label')?.getBoundingClientRect().width || 9999`);
    assertCheck(toggleW > 60 && toggleW < 280,
      'edge V0.2.2 drawer auto-crop toggle stays compact (<280px)', JSON.stringify(toggleW));
    // Test V0.2.1 hover thumbnail preview image picker!
    const pickerOpenInfo = await cdp.eval(`(() => {
      const btn = document.querySelector('[data-nb-strip="blot-1-internal-1"] [data-nb-open-picker="blot-1-internal-1"]');
      btn.scrollIntoView({ block: 'center' });
      btn.click();
      const menu = document.getElementById('wb-nb-img-picker');
      const items = Array.from(menu?.querySelectorAll('[data-nb-pick-item]') || []);
      return { open: !!menu, count: items.length, paths: items.map(b => b.dataset.nbPickItem) };
    })()`);
    assertCheck(pickerOpenInfo.open && pickerOpenInfo.count >= 2,
      'edge V0.2.1 custom image picker menu opens with project images', JSON.stringify(pickerOpenInfo));
    await cdp.eval(`document.querySelectorAll('#wb-nb-img-picker [data-nb-pick-item]')[0].dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }))`);
    await sleep(160);
    const thumb1 = await cdp.eval(`(() => {
      const c = document.getElementById('wb-nb-thumb-preview');
      const img = c?.querySelector('img');
      const r = c?.getBoundingClientRect();
      return c ? { path: c.dataset.thumbPath, srcOk: /^data:image\\/png;base64,/.test(img?.getAttribute('src') || ''), w: r.width, h: r.height, left: r.left, right: r.right, top: r.top, bottom: r.bottom, vw: window.innerWidth, vh: window.innerHeight } : null;
    })()`);
    assertCheck(thumb1 && thumb1.srcOk && thumb1.w >= 160 && thumb1.left >= 0 && thumb1.right <= thumb1.vw && thumb1.top >= 0 && thumb1.bottom <= thumb1.vh,
      'edge V0.2.1 hovering image item shows thumbnail preview card inside viewport', JSON.stringify(thumb1));
    await cdp.eval(`document.querySelectorAll('#wb-nb-img-picker [data-nb-pick-item]')[1].dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }))`);
    await sleep(160);
    const thumb2Path = await cdp.eval(`document.getElementById('wb-nb-thumb-preview')?.dataset?.thumbPath || ''`);
    assertCheck(thumb2Path && thumb2Path !== thumb1.path,
      'edge V0.2.1 hovering second image updates thumbnail preview', JSON.stringify({ p1: thumb1.path, p2: thumb2Path }));
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(40);
    const pickerClosed = await cdp.eval(`!document.getElementById('wb-nb-img-picker') && !document.getElementById('wb-nb-thumb-preview')`);
    assertCheck(pickerClosed, 'edge V0.2.1 Escape closes image picker and thumbnail preview card');
    await cdp.clickAt(...await point('#nb-auto-crop-toggle'));
    await until(()=>cdp.eval('window.__edgeHook.state.userPresets.wbAutoCrop===false'),'disable auto-crop');
    assertCheck(true,'edge drawer disables auto-crop');
    const count = async n => until(async()=> (await lines()).length===n,'line count '+n);
    const initial = await lines();
    const pos = await point(card,.055);
    const startAdd = performance.now();
    await cdp.clickAt(...pos);
    await count(initial.length+1);
    peakMs.add=performance.now()-startAdd;
    assertCheck(peakMs.add<50,'edge add <50ms',JSON.stringify(peakMs));
    async function dragPeak(sel) {
      const before=await lines();
      const [x,y]=await point(sel);
      await cdp.drag(x,y,x+40,y,6);
      await until(async()=> (await lines())[0]>before[0],'drag '+sel);
      const after=await lines();
      assertCheck(after.length===before.length && after[0]>before[0],'edge drag +40px '+sel);
    }
    await dragPeak(line);
    const doubleDelete=async()=>{
      const n=(await lines()).length;
      const [x,y]=await point(hit);
      await cdp.clickAt(x,y);
      await cdp.mouse('mousePressed',x,y,'left',1,2);
      await cdp.mouse('mouseReleased',x,y,'left',0,2);
      await count(n-1);
    };
    await doubleDelete();
    assertCheck(true,'edge double-click deletes SVG line');
    for(let n=initial.length;n>1;n--){
      await cdp.clickAt(...await point(line),'right');
      await count(n-1);
    }
    if ((await lines()).length) await doubleDelete();
    await count(0);
    await cdp.clickAt(...await point(curve+' [data-nb-surface]',.35));
    await count(1);
    assertCheck(true,'edge zero internal lines and re-add');
    await dragPeak(hit);
    const manual = await lines();
    for(const [key,value] of [['baseline','none'],['sensitivity',.4]]) {
      await cdp.eval(`(() => {
        if (!document.querySelector('[data-nb-opt$="|${key}"]')) {
          document.querySelector('[data-nb-drawer-tab$="|bg"]')?.click();
        }
        const el=document.querySelector('[data-nb-opt$="|${key}"]'); el.value='${value}'; el.dispatchEvent(new Event('change',{bubbles:true}));
      })()`);
      await until(()=>cdp.eval(strip+'.profile.'+key+'==='+JSON.stringify(value)),key);
      assertCheck(JSON.stringify(await lines())===JSON.stringify(manual),'edge preserves manual line '+key);
    }
    await cdp.eval(`document.querySelector('[data-nb-drawer-tab$="|geom"]')?.click()`);
    for (const key of ['Delete','Backspace']) {
      await cdp.clickAt(...await point(hit));
      await cdp.send('Input.dispatchKeyEvent',{type:'keyDown',key,code:key,windowsVirtualKeyCode:key==='Delete'?46:8});
      await cdp.send('Input.dispatchKeyEvent',{type:'keyUp',key,code:key,windowsVirtualKeyCode:key==='Delete'?46:8});
      await count(0);
      assertCheck(true,'edge selected line '+key);
      await cdp.clickAt(...await point(card,.35));
      await count(1);
    }
    await cdp.clickAt(...await point(curve+' .wb-split-del-hit'));
    await count(0);
    assertCheck(true,'edge top delete control');
    const rotation = await cdp.eval(`(async () => {
      const h=window.__edgeHook, id='blot-1-internal-1';
      await h.nbOpenStripImage(id,'images/align.png',{autoCrop:true,quantMethod:'profile_peak',padColor:'000000'});
      await h.nbUpdateStrip(id,{equalSplitCount:4});
      const read=()=>{const s=${strip}; return {roi:s.cropRoi,auto:s.autoCropped,angle:s.rotationDeg,
        cuts:s.profile.boundaries,areas:s.profile.bands.map(b=>b.netArea)};};
      const ref=read();
      await h.nbUpdateStrip(id,{rotationDeg:-3});
      await document.getElementById('nb-img-'+id).decode();
      return [ref,read()];
    })()`);
    const [ref,moved]=rotation;
    assertCheck(ref.auto && moved.auto && moved.angle===-3 && ref.roi.x!==moved.roi.x &&
      moved.cuts.length===5 && moved.cuts.every((x,i)=>Math.abs(x-moved.roi.x-i*(moved.roi.width-1)/4)<=1) &&
      moved.areas.length===4 && ref.areas.length===4 && moved.areas.every((a,i)=>Math.abs(a/ref.areas[i]-1)<.1),
      'auto crop rotation retains equal bands',JSON.stringify(rotation));
    const geometry=()=>cdp.eval(`(() => {
      const img=document.getElementById('nb-img-blot-1-internal-1'), c=img.closest('[data-nb-canvas]');
      const rect=e=>e.getBoundingClientRect(), r=rect(img);
      const delta=sel=>{const b=rect(c.querySelector(sel));return ['left','width','top','height'].map(k=>b[k]-r[k]);};
      const center=e=>rect(e).left+rect(e).width/2;
      const xs=[r.left,...Array.from(c.querySelectorAll('[data-nb-split-drag]'),e=>{
        const style=getComputedStyle(e,'::before');
        return rect(e).left+parseFloat(style.left)+new DOMMatrix(style.transform).m41+parseFloat(style.borderLeftWidth)/2;
      }),r.right];
      const bubbles=Array.from(c.querySelectorAll('.wb-nb-bubble'),center);
      return {width:r.width,canvas:rect(c).width,overlay:c.querySelector('.wb-nb-strip-overlay')?delta('.wb-nb-strip-overlay'):[],layer:delta('.wb-nb-bubble-layer').slice(0,2),
        xs,bubbles,inside:bubbles.length===xs.length-1 && bubbles.every((b,i)=>xs[i]<b && b<xs[i+1])};
    })()`);
    const g=await geometry();
    assertCheck(g.canvas>1000 && g.width>300 && g.width<=g.canvas && g.overlay.every(d=>Math.abs(d)<=1),'peak overlay pixels',JSON.stringify(g));
    assertCheck(g.layer.every(d=>Math.abs(d)<=1),'peak bubble pixels',JSON.stringify(g));
    assertCheck(g.inside,'peak bubbles between cuts',JSON.stringify(g));
    const click=await point('#nb-img-blot-1-internal-1',.35);
    await cdp.clickAt(...click);
    await count(4);
    const added=(await lines()).filter(x=>!moved.cuts.includes(x));
    const ratio=(added[0]-moved.roi.x)/(moved.roi.width-1);
    const post=await geometry();
    const error=Math.abs(post.xs[2]-click[0]);
    assertCheck(added.length===1 && Math.abs(ratio-.35)<=.01 && error<=3 && post.inside,'peak real click',JSON.stringify({added,ratio,error,post}));
    await cdp.eval("window.__statusBefore=document.getElementById('nb-status'); void 0");
    await sleep(500);
    const saved=await cdp.eval("window.__statusBefore===document.getElementById('nb-status') && /已自动存盘/.test(window.__statusBefore.textContent) && !/正在自动保存/.test(window.__statusBefore.textContent)");
    assertCheck(saved,'peak saved locally after 500ms');
    await cdp.send('Emulation.setDeviceMetricsOverride',{width:1120,height:900,deviceScaleFactor:1,mobile:false});
    await sleep(100);
    const resized=await geometry();
    assertCheck(resized.canvas!==g.canvas && [...resized.overlay,...resized.layer].every(d=>Math.abs(d)<=1) && resized.inside,
      'peak resize alignment',JSON.stringify(resized));
    await cdp.send('Emulation.setDeviceMetricsOverride',{width:1360,height:960,deviceScaleFactor:1,mobile:false});
    await cdp.eval(`(async()=>{
      window.__failNextSync=true;
      await window.__edgeHook.nbUpdateStrip('blot-1-internal-1',{sensitivity:.5});
      window.__statusBefore=document.getElementById('nb-status');
    })()`);
    await sleep(500);
    const errorShown=await cdp.eval("!window.__failNextSync && window.__statusBefore===document.getElementById('nb-status') && /自动保存失败/.test(window.__statusBefore.textContent)");
    assertCheck(errorShown,'simulated sync error updates only status');
    const alignment={rotation,g,ratio,error,post,saved,resized,errorShown};
    await cdp.eval(`window.__edgeHook.nbOpenStripImage('blot-1-internal-1','images/edge_wb.png',{quantMethod:'profile_peak',padColor:'FFFFFF'})`);
    // Switch back to uniform_box via right-click menu on blank canvas.
    const blankPos = await cdp.eval(`(() => {
      const st = document.querySelector('[data-nb-canvas="blot-1-internal-1"]');
      st.scrollIntoView({ block: 'center' });
      const r = st.getBoundingClientRect();
      return { x: r.left + r.width * 0.85, y: r.top + r.height * 0.2 };
    })()`);
    // In profile_peak mode call via hook/menu helper to switch back cleanly, then verify menu on uniform_box.
    await cdp.eval(`window.__edgeHook.nbUpdateStrip('blot-1-internal-1', { quantMethod: 'uniform_box', autoDetectBoxes: true })`);
    await cdp.eval(`(async () => { const s = window.__edgeHook.ensureNotebook().blots[0].strips[0]; for (let i=0;i<60&&(s.quantMethod!=='uniform_box'||s.profile.bands.length<3);i++) await new Promise(r=>setTimeout(r,20)); })()`);
    const qmBack = await cdp.eval(`({ qm: window.__edgeHook.ensureNotebook().blots[0].strips[0].quantMethod, n: window.__edgeHook.ensureNotebook().blots[0].strips[0].profile.bands.length })`);
    assertCheck(qmBack.qm === 'uniform_box' && qmBack.n >= 3, 'edge switched back to uniform_box with boxes', JSON.stringify(qmBack));
    const uniform=await geometry();
    assertCheck(uniform.layer.every(d=>Math.abs(d)<=1) && uniform.bubbles.length===qmBack.n,'uniform bubble alignment',JSON.stringify(uniform));
    alignment.uniformLayer=uniform.layer;

    // 5. Real click corner X delete latency: DOM < 50ms & RPC < 100ms, rapid double delete with ZERO resurrection!
    const rpcIdxBeforeDel = rpcTimings.length;
    const delLat = await cdp.eval(`(() => {
      const n0 = document.querySelectorAll('[data-nb-box-drag]').length;
      const btn = document.querySelector('[data-nb-box-del="1"]');
      const t0 = performance.now();
      btn.click();
      const n1 = document.querySelectorAll('[data-nb-box-drag]').length;
      const domMs = performance.now() - t0;
      const btn2 = document.querySelector('[data-nb-box-del="1"]');
      const t2 = performance.now();
      btn2.click();
      const n2 = document.querySelectorAll('[data-nb-box-drag]').length;
      const domMs2 = performance.now() - t2;
      return { n0, n1, n2, domMs: Math.round(domMs*100)/100, domMs2: Math.round(domMs2*100)/100 };
    })()`);
    await sleep(160);
    const delRpcs = rpcTimings.slice(rpcIdxBeforeDel).filter(r => r.method === 'wb_slot.update');
    const afterRapid = await cdp.eval(`document.querySelectorAll('[data-nb-box-drag]').length`);
    assertCheck(
      delLat.n1 === delLat.n0 - 1 && delLat.domMs < 50 &&
      delLat.n2 === delLat.n0 - 2 && delLat.domMs2 < 50 &&
      afterRapid === delLat.n0 - 2 &&
      delRpcs.length >= 2 && delRpcs.every(r => r.ms < 100 && r.previewUnchanged),
      'edge 0ms optimistic rapid double-delete (<50ms DOM, <100ms zero-reencode RPC, zero resurrection)',
      JSON.stringify({ delLat, afterRapid, delRpcs })
    );

    // 6. Real right-click menu -> 清空全部框: DOM -> 0 in <50ms & RPC <100ms!
    const bxLeft = await cdp.eval(`(() => { const r = document.querySelector('[data-nb-box-drag="1"]').getBoundingClientRect(); return { x: r.left+r.width/2, y: r.top+r.height/2 }; })()`);
    await cdp.clickAt(bxLeft.x, bxLeft.y, 'right');
    await sleep(50);
    const rpcIdxBeforeClr = rpcTimings.length;
    const clrLat = await cdp.eval(`(() => {
      const btn = document.querySelector('[data-nb-ctx="clear-boxes"]');
      const t0 = performance.now();
      btn.click();
      const nAfter = document.querySelectorAll('[data-nb-box-drag]').length;
      return { nAfter, domMs: Math.round((performance.now()-t0)*100)/100 };
    })()`);
    await sleep(120);
    const clrRpcs = rpcTimings.slice(rpcIdxBeforeClr).filter(r => r.method === 'wb_slot.update');
    assertCheck(
      clrLat.nAfter === 0 && clrLat.domMs < 50 &&
      clrRpcs.length >= 1 && clrRpcs[0].ms < 100 && clrRpcs[0].previewUnchanged,
      'edge context-menu clear-all clears DOM in <50ms and zero-reencode RPC <100ms',
      JSON.stringify({ clrLat, clrRpcs })
    );

    // 7. Drawer hides baseline select in uniform_box; +0.5° gives 0ms CSS preview & stays 0 boxes!
    const drawerPos = await cdp.eval(`(() => { const b = document.querySelector('[data-nb-toggle-drawer="blot-1-internal-1"]'); b.scrollIntoView({block:'center'}); const r = b.getBoundingClientRect(); return { x: r.left+r.width/2, y: r.top+r.height/2 }; })()`);
    if (!await cdp.eval(strip+'.expanded')) await cdp.clickAt(drawerPos.x, drawerPos.y);
    await sleep(60);
    const hasBaseline = await cdp.eval(`!!document.querySelector('[data-nb-opt="blot-1-internal-1|baseline"]')`);
    assertCheck(!hasBaseline, 'edge uniform_box drawer hides unused baseline select');
    const rotPos = await cdp.eval(`(() => { const b = document.querySelector('[data-nb-rot="blot-1-internal-1|0.5"]'); b.scrollIntoView({block:'center'}); const r = b.getBoundingClientRect(); return { x: r.left+r.width/2, y: r.top+r.height/2 }; })()`);
    await cdp.clickAt(rotPos.x, rotPos.y);
    const rotImmediate = await cdp.eval(`(() => { const img = document.getElementById('nb-img-blot-1-internal-1'); return { inlineTransform: img?img.style.transform:'', computed: img?getComputedStyle(img).transform:'none' }; })()`);
    assertCheck(/rotate\(0\.50?deg\)/.test(rotImmediate.inlineTransform) && rotImmediate.computed !== 'none', 'edge +0.5° applies 0ms CSS preview', JSON.stringify(rotImmediate));
    await sleep(420);
    const rotFinal = await cdp.eval(`(() => { const s = window.__edgeHook.ensureNotebook().blots[0].strips[0]; const img = document.getElementById('nb-img-blot-1-internal-1'); return { rotationDeg: s.rotationDeg, bandCount: s.profile.bands.length, inlineTransform: img?img.style.transform:'' }; })()`);
    assertCheck(Math.abs(rotFinal.rotationDeg - 0.5) < 1e-6 && rotFinal.bandCount === 0 && rotFinal.inlineTransform === '', 'edge rotation finishes 0.5° keeping 0 boxes & clearing preview', JSON.stringify(rotFinal));

    // 8. MAC-APP-13: WB preview SVG right-click -> Prism unified 导出 ▾ + white-paper ctx + ⌘⇧C + latency gates!
    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      await h.nbUpdateStrip('blot-1-internal-1', { quantMethod: 'uniform_box', autoDetectBoxes: true });
      const b = h.ensureNotebook().blots[0];
      b.lanes.forEach((l, i) => { l.group = i < 2 ? '对照组' : '实验组'; l.included = true; });
      await h.nbOpenStripImage('blot-1-target-1', 'images/TargetA.png', { initialEmpty: false });
      b.strips[0].proteinName = 'GAPDH';
      b.strips[1].proteinName = 'TargetA';
      h.render();
    })()`);
    await sleep(120);
    const wbSvgPos = await cdp.eval(`(() => {
      const s = document.querySelector('.wb-nb-preview-svg');
      if (!s) return null;
      s.scrollIntoView({ block: 'center' });
      const r = s.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    })()`);
    assertCheck(!!wbSvgPos, 'edge WB live preview SVG rendered');
    const source = await cdp.eval(`(() => {
      const raw = document.querySelector('.wb-nb-preview-svg metadata')?.textContent;
      return raw && window.__rpcMethods.includes('wb.notebook.compute') &&
        document.querySelector('#nb-results-section').textContent.includes('NumPy') &&
        JSON.parse(raw).engineProvenance.versions.numpy;
    })()`);
    assertCheck(!!source,'edge WB backend provenance visible and embedded in SVG');
    await saveShot('06-wb-statistics.png');
    await cdp.clickAt(wbSvgPos.x, wbSvgPos.y, 'right');
    await sleep(50);
    const wbVecBtn = await cdp.eval(`(() => {
      const b = document.querySelector('[data-nb-svg-copy="vector"]');
      const r = b ? b.getBoundingClientRect() : null;
      return r ? { x: r.left + r.width / 2, y: r.top + r.height / 2, txt: b.textContent } : null;
    })()`);
    assertCheck(!!wbVecBtn && wbVecBtn.txt.includes('矢量图'), 'edge WB preview SVG right-click menu opens', JSON.stringify(wbVecBtn));
    await cdp.clickAt(wbVecBtn.x, wbVecBtn.y, 'left');
    await cdp.eval(`(async () => { for (let i=0;i<60&&window.__hostCopies.length<1;i++) await new Promise(r=>setTimeout(r,20)); })()`);
    const wbCopy = await cdp.eval(`window.__hostCopies[0] ? { mode: window.__hostCopies[0].params.mode, hasSvg: String(window.__hostCopies[0].params.svgText||'').includes('<svg'), hasWhiteBg: String(window.__hostCopies[0].params.svgText||'').includes('#ffffff'), hasPng: String(window.__hostCopies[0].params.pngBase64||'').startsWith('data:image/png;base64,') } : null`);
    assertCheck(wbCopy && wbCopy.mode === 'vector' && wbCopy.hasSvg && wbCopy.hasWhiteBg && wbCopy.hasPng, 'edge WB preview SVG copies vector with white backing & PNG fallback', JSON.stringify(wbCopy));

    // Send to Prism graph view!
    await cdp.eval(`window.__edgeHook.nbSendToPrism()`);
    await cdp.eval(`(async () => { for (let i=0;i<80&&!document.getElementById('p-export-trigger');i++) await new Promise(r=>setTimeout(r,25)); })()`);
    await sleep(120);
    const prismBar = await cdp.eval(`(() => {
      const triggers = document.querySelectorAll('#p-export-trigger').length;
      const tbHtml = (document.getElementById('stage').innerHTML || '').split('<div class="prism-view-body')[0];
      const primaries = (tbHtml.match(/pux-btn-primary/g) || []).length;
      const hasOldDpi = !!document.getElementById('p-dpi');
      const trig = document.getElementById('p-export-trigger');
      const tr = trig.getBoundingClientRect();
      return { triggers, primaries, hasOldDpi, text: trig.textContent.trim(), rectW: tr.width, rectH: tr.height };
    })()`);
    assertCheck(prismBar.triggers === 1 && prismBar.primaries === 1 && !prismBar.hasOldDpi && prismBar.text.includes('导出') && prismBar.rectH <= 40, 'edge Prism toolbar consolidated to single 导出 ▾ primary button', JSON.stringify(prismBar));

    // Open 导出 ▾ menu -> assert <30ms DOM open + all 5 items + 300/600 DPI toggle!
    const expOpen = await cdp.eval(`(() => {
      const trig = document.getElementById('p-export-trigger');
      const t0 = performance.now();
      trig.click();
      const menu = document.getElementById('p-export-menu');
      const openMs = Math.round((performance.now() - t0) * 100) / 100;
      const txt = menu ? menu.textContent : '';
      return { open: !!menu, openMs, txt };
    })()`);
    assertCheck(expOpen.open && expOpen.openMs < 30 && expOpen.txt.includes('复制矢量图到剪贴板') && expOpen.txt.includes('⌘⇧C') && expOpen.txt.includes('复制高清位图到剪贴板') && expOpen.txt.includes('导出 SVG 矢量文件') && expOpen.txt.includes('导出 PDF 矢量文件') && expOpen.txt.includes('导出 PNG 高清文件') && expOpen.txt.includes('300 DPI') && expOpen.txt.includes('600 DPI'), 'edge 导出 ▾ menu opens <30ms with all 5 items & DPI toggle', JSON.stringify(expOpen));

    // Switch to 600 DPI -> menu stays OPEN!
    const dpiSwitch = await cdp.eval(`(() => {
      const b600 = document.querySelector('[data-pexport-dpi="600"]');
      b600.click();
      return { menuStillOpen: !!document.getElementById('p-export-menu'), active600: b600.classList.contains('is-active') };
    })()`);
    assertCheck(dpiSwitch.menuStillOpen && dpiSwitch.active600, 'edge switching 600 DPI keeps export menu open', JSON.stringify(dpiSwitch));

    // Switch back to 300 DPI -> real click 复制矢量图到剪贴板 -> <250ms end-to-end!
    await cdp.eval(`document.querySelector('[data-pexport-dpi="300"]').click()`);
    const vecStart = await cdp.eval(`(() => { window.__hostCopies = []; const t0 = performance.now(); document.querySelector('[data-pexport-cmd="copyVector"]').click(); return t0; })()`);
    const vecRes = await cdp.eval(`(async () => {
      for (let i=0;i<100&&window.__hostCopies.length<1;i++) await new Promise(r=>setTimeout(r,10));
      await new Promise(r=>setTimeout(r,20));
      const c = window.__hostCopies[0];
      return c ? { elapsedMs: Math.round((c.t - ${vecStart})*100)/100, mode: c.params.mode, dpi: c.params.dpi, hasSvg: String(c.params.svgText||'').includes('<svg'), hasPng: String(c.params.pngBase64||'').startsWith('data:image/png;base64,'), toastText: document.getElementById('toasts')?.textContent || '' } : null;
    })()`);
    assertCheck(vecRes && vecRes.mode === 'vector' && vecRes.dpi === 300 && vecRes.hasSvg && vecRes.hasPng && vecRes.elapsedMs < 250 && vecRes.toastText.includes('Adobe Illustrator'), 'edge vector copy sends SVG+PNG <250ms with Illustrator toast', JSON.stringify(vecRes));

    // 300 DPI bitmap copy <250ms!
    await cdp.eval(`document.getElementById('p-export-trigger').click()`);
    const bmpStart = await cdp.eval(`(() => { window.__hostCopies = []; const t0 = performance.now(); document.querySelector('[data-pexport-cmd="copyBitmap"]').click(); return t0; })()`);
    const bmpRes = await cdp.eval(`(async () => {
      for (let i=0;i<100&&window.__hostCopies.length<1;i++) await new Promise(r=>setTimeout(r,10));
      const c = window.__hostCopies[0];
      return c ? { elapsedMs: Math.round((c.t - ${bmpStart})*100)/100, mode: c.params.mode, dpi: c.params.dpi, hasPng: String(c.params.pngBase64||'').startsWith('data:image/png;base64,') } : null;
    })()`);
    assertCheck(bmpRes && bmpRes.mode === 'bitmap' && bmpRes.dpi === 300 && bmpRes.hasPng && bmpRes.elapsedMs < 250, 'edge 300 DPI bitmap copy <250ms', JSON.stringify(bmpRes));

    // 600 DPI bitmap copy!
    await cdp.eval(`document.getElementById('p-export-trigger').click(); document.querySelector('[data-pexport-dpi="600"]').click(); window.__hostCopies = []; document.querySelector('[data-pexport-cmd="copyBitmap"]').click();`);
    const bmp600 = await cdp.eval(`(async () => {
      for (let i=0;i<120&&window.__hostCopies.length<1;i++) await new Promise(r=>setTimeout(r,15));
      const c = window.__hostCopies[0];
      return c ? { mode: c.params.mode, dpi: c.params.dpi, hasPng: String(c.params.pngBase64||'').startsWith('data:image/png;base64,') } : null;
    })()`);
    assertCheck(bmp600 && bmp600.mode === 'bitmap' && bmp600.dpi === 600 && bmp600.hasPng, 'edge 600 DPI bitmap copy payload', JSON.stringify(bmp600));

    // White-paper right-click menu (<30ms) + copyVector + submenu SVG export!
    const pPaper = await cdp.eval(`(() => {
      const el = document.querySelector('.prism-paper-canvas');
      el.scrollIntoView({ block: 'center' });
      const r = el.getBoundingClientRect();
      return { x: r.left + r.width * 0.25, y: r.top + r.height * 0.25 };
    })()`);
    const pCtxOpen = await cdp.eval(`(() => {
      const el = document.querySelector('.prism-paper-canvas');
      const t0 = performance.now();
      el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: ${pPaper.x}, clientY: ${pPaper.y} }));
      const m = document.getElementById('p-paper-ctx-menu');
      return { open: !!m, openMs: Math.round((performance.now()-t0)*100)/100, txt: m?m.textContent:'' };
    })()`);
    assertCheck(pCtxOpen.open && pCtxOpen.openMs < 30 && pCtxOpen.txt.includes('复制矢量图') && pCtxOpen.txt.includes('复制高清位图') && pCtxOpen.txt.includes('导出文件'), 'edge Prism white-paper right-click menu opens <30ms', JSON.stringify(pCtxOpen));
    await cdp.eval(`window.__hostCopies = []; document.querySelector('#p-paper-ctx-menu [data-pexport-cmd="copyVector"]').click();`);
    const pCtxVec = await cdp.eval(`(async () => { for (let i=0;i<100&&window.__hostCopies.length<1;i++) await new Promise(r=>setTimeout(r,15)); return window.__hostCopies[0]?.params?.mode || null; })()`);
    assertCheck(pCtxVec === 'vector', 'edge white-paper context menu triggers vector copy');
    // Re-open -> submenu -> SVG export!
    await cdp.eval(`document.querySelector('.prism-paper-canvas').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: ${pPaper.x}, clientY: ${pPaper.y} })); document.querySelector('[data-pexport-sub="files"]').click();`);
    await sleep(40);
    await cdp.eval(`document.querySelector('#p-paper-ctx-sub [data-pexport-cmd="exportSvg"]').click();`);
    await sleep(160);
    const svgExportBar = await cdp.eval(`document.querySelector('.prism-export-bar')?.textContent || ''`);
    assertCheck(svgExportBar.includes('.svg'), 'edge white-paper submenu exports SVG file', svgExportBar);

    // ⌘⇧C shortcut triggers vector copy!
    await cdp.eval(`window.__hostCopies = []; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'c', metaKey: true, shiftKey: true, bubbles: true, cancelable: true }));`);
    const scVec = await cdp.eval(`(async () => { for (let i=0;i<100&&window.__hostCopies.length<1;i++) await new Promise(r=>setTimeout(r,15)); return window.__hostCopies[0]?.params?.mode || null; })()`);
    assertCheck(scVec === 'vector', 'edge Cmd+Shift+C shortcut copies vector');

    // 8B. V0.2.0-DIRECT-UX checks: Prism direct manipulation, seamless in-chart edit, bar ctx menu, Excel border fix!
    // (a) Zero data-direct-handle inside <svg>, HTML overlay handles present outside SVG.
    const directGeom = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const ov = document.getElementById('p-direct-overlay');
      const svgHandles = svg ? svg.querySelectorAll('[data-direct-handle]').length : -1;
      const ovHandles = ov ? ov.querySelectorAll('[data-direct-handle]').length : 0;
      const hasBar = !!ov?.querySelector('[data-direct-handle="bar-right"]');
      const hasX = !!ov?.querySelector('[data-direct-handle="x-axis-end"]');
      const hasY = !!ov?.querySelector('[data-direct-handle="y-axis-end"]');
      const hasCorner = !!ov?.querySelector('[data-direct-handle="plot-corner"]');
      const restOpacity = hasBar ? parseFloat(getComputedStyle(ov.querySelector('[data-direct-handle="bar-right"]')).opacity) : -1;
      return { svgHandles, ovHandles, hasBar, hasX, hasY, hasCorner, restOpacity };
    })()`);
    assertCheck(directGeom.svgHandles === 0 && directGeom.ovHandles >= 4 && directGeom.hasBar && directGeom.hasX && directGeom.hasY && directGeom.hasCorner && directGeom.restOpacity === 0,
      'edge V0.2.0 zero SVG handles, HTML overlay handles hidden at rest', JSON.stringify(directGeom));

    // (b) Seamless in-chart title edit hides underlying <text>, transparent dashed input, restores visibility on Enter.
    const titlePos = await cdp.eval(`(() => {
      const n = document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]');
      n.scrollIntoView({ block: 'center' });
      const r = n.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, orig: n.textContent };
    })()`);
    await cdp.mouse('mousePressed', titlePos.x, titlePos.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', titlePos.x, titlePos.y, 'left', 0, 2);
    await sleep(60);
    const titleEditInfo = await cdp.eval(`(() => {
      const inp = document.getElementById('p-canvas-edit');
      const n = document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]');
      if (!inp || !n) return null;
      const cs = getComputedStyle(inp);
      return {
        hiddenText: n.style.visibility,
        bg: cs.backgroundColor,
        borderStyle: cs.borderTopStyle,
        boxShadow: cs.boxShadow,
        fs: parseFloat(cs.fontSize),
        val: inp.value,
      };
    })()`);
    assertCheck(titleEditInfo && titleEditInfo.hiddenText === 'hidden' &&
      (titleEditInfo.bg === 'rgba(0, 0, 0, 0)' || titleEditInfo.bg === 'transparent') &&
      titleEditInfo.borderStyle === 'dashed' && titleEditInfo.boxShadow === 'none' && titleEditInfo.fs >= 11,
      'edge V0.2.0 seamless in-chart title hides underlying SVG text with transparent dashed input', JSON.stringify(titleEditInfo));
    await cdp.eval(`(() => {
      const inp = document.getElementById('p-canvas-edit');
      inp.value = 'V020 无缝标题';
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    })()`);
    await sleep(160);
    const titleAfter = await cdp.eval(`(() => {
      const n = document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]');
      return { vis: n ? n.style.visibility : null, txt: n ? n.textContent : '', open: !!document.getElementById('p-canvas-edit') };
    })()`);
    assertCheck(!titleAfter.open && titleAfter.vis !== 'hidden' && titleAfter.txt === 'V020 无缝标题',
      'edge V0.2.0 seamless title edit commits & restores visibility', JSON.stringify(titleAfter));

    // (c) Direct drag bar-right edge updates barWidthPct & syncs inspector slider; drag x-axis-end updates plotWidth.
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="series"]')?.click()`);
    await sleep(60);
    const barHandlePt = await cdp.eval(`(() => {
      const h = document.querySelector('#p-direct-overlay [data-direct-handle="bar-right"]');
      h.scrollIntoView({ block: 'center' });
      const r = h.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, slider0: Number(document.getElementById('p-s.barWidthPct')?.value || 62) };
    })()`);
    await cdp.drag(barHandlePt.x, barHandlePt.y, barHandlePt.x + 26, barHandlePt.y, 6);
    await sleep(200);
    const barAfter = await cdp.eval(`Number(document.getElementById('p-s.barWidthPct')?.value || 0)`);
    assertCheck(barAfter !== barHandlePt.slider0 && barAfter >= 25 && barAfter <= 95,
      'edge V0.2.0 dragging bar edge updates barWidthPct & inspector slider', JSON.stringify({ before: barHandlePt.slider0, after: barAfter }));

    const xHandlePt = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const h = document.querySelector('#p-direct-overlay [data-direct-handle="x-axis-end"]');
      h.scrollIntoView({ block: 'center' });
      const r = h.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, vb0: svg.getAttribute('viewBox') };
    })()`);
    await cdp.drag(xHandlePt.x, xHandlePt.y, xHandlePt.x + 48, xHandlePt.y, 6);
    await sleep(220);
    const vbAfter = await cdp.eval(`document.querySelector('.prism-paper-canvas svg')?.getAttribute('viewBox') || ''`);
    assertCheck(vbAfter && vbAfter !== xHandlePt.vb0,
      'edge V0.2.0 dragging X-axis endpoint updates SVG plotWidth viewBox', JSON.stringify({ before: xHandlePt.vb0, after: vbAfter }));

    // (d) Right-click bar opens bar-specific menu (color + rename), NOT blank-paper export menu; color item opens #p-color-popover!
    const barCenter = await cdp.eval(`(() => {
      const b = document.querySelector('.prism-paper-canvas svg rect[data-role="bar"]');
      b.scrollIntoView({ block: 'center' });
      const r = b.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, name: b.getAttribute('data-group-name') };
    })()`);
    await cdp.clickAt(barCenter.x, barCenter.y, 'right');
    await sleep(60);
    const barMenuInfo = await cdp.eval(`(() => {
      const m = document.getElementById('p-bar-ctx-menu');
      const paper = document.getElementById('p-paper-ctx-menu');
      return { open: !!m, paperOpen: !!paper, txt: m ? m.textContent : '' };
    })()`);
    assertCheck(barMenuInfo.open && !barMenuInfo.paperOpen && barMenuInfo.txt.includes('颜色') && barMenuInfo.txt.includes('重命名'),
      'edge V0.2.0 right-click bar opens bar color/rename menu', JSON.stringify(barMenuInfo));
    await cdp.eval(`document.querySelector('#p-bar-ctx-menu [data-pbar-ctx="color"]').click()`);
    await sleep(60);
    const colorPopOpen = await cdp.eval(`!!document.getElementById('p-color-popover')`);
    assertCheck(colorPopOpen, 'edge V0.2.0 bar context menu opens anchored color popover');
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
    await sleep(40);

    // (e) Double-click X-axis group label renames group seamlessly; double-click y-tick-max edits max.
    const glPos = await cdp.eval(`(() => {
      const n = document.querySelector('.prism-paper-canvas svg text[data-role="group-label"]');
      if (!n) return null;
      n.scrollIntoView({ block: 'center' });
      const r = n.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, orig: n.textContent };
    })()`);
    assertCheck(!!glPos, 'edge V0.2.0 SVG exposes group-label for double-click rename');
    await cdp.mouse('mousePressed', glPos.x, glPos.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', glPos.x, glPos.y, 'left', 0, 2);
    await sleep(60);
    const glHidden = await cdp.eval(`document.querySelector('.prism-paper-canvas svg text[data-role="group-label"]')?.style.visibility === 'hidden'`);
    await cdp.eval(`(() => {
      const inp = document.getElementById('p-canvas-edit');
      inp.value = 'VehicleGrp';
      inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    })()`);
    await sleep(220);
    const glRenamed = await cdp.eval(`Array.from(document.querySelectorAll('.prism-paper-canvas svg text[data-role="group-label"]')).map(n => n.textContent)`);
    assertCheck(glHidden && glRenamed.includes('VehicleGrp'), 'edge V0.2.0 X-axis group-label rename updates table & SVG', JSON.stringify({ glHidden, glRenamed }));

    // (e2) V0.2.0-P1-POLISH (build 26): P1-4 unchanged y-tick-max blur stays auto; Esc zero residual draft; SVG redraw re-hides <text>.
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="axes"]')?.click()`);
    await sleep(60);
    const yTickPos = await cdp.eval(`(() => {
      const n = document.querySelector('.prism-paper-canvas svg text[data-role="y-tick-max"]');
      if (!n) return null;
      n.scrollIntoView({ block: 'center' });
      const r = n.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, rpcLen: window.__rpcMethods.length };
    })()`);
    assertCheck(!!yTickPos, 'edge P1-4 y-tick-max node present');
    await cdp.mouse('mousePressed', yTickPos.x, yTickPos.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', yTickPos.x, yTickPos.y, 'left', 0, 2);
    await sleep(50);
    await cdp.eval(`document.getElementById('p-canvas-edit')?.dispatchEvent(new FocusEvent('focusout', { bubbles: true }))`);
    await sleep(140);
    const yBlurCheck = await cdp.eval(`({
      rpcs: window.__rpcMethods.slice(${yTickPos.rpcLen}).filter(m => m === 'prism.graph.update_style').length,
      rangeVal: document.getElementById('p-range')?.value || '',
    })`);
    assertCheck(yBlurCheck.rpcs === 0 && yBlurCheck.rangeVal === 'auto',
      'edge P1-4 unchanged y-tick-max blur sends zero RPC and stays auto', JSON.stringify(yBlurCheck));

    const escTitlePos = await cdp.eval(`(() => {
      const n = document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]');
      n.scrollIntoView({ block: 'center' });
      const r = n.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, orig: n.textContent, rpcLen: window.__rpcMethods.length };
    })()`);
    await cdp.mouse('mousePressed', escTitlePos.x, escTitlePos.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', escTitlePos.x, escTitlePos.y, 'left', 0, 2);
    await sleep(50);
    await cdp.eval(`(() => {
      const inp = document.getElementById('p-canvas-edit');
      inp.value = '不应保存草稿';
      inp.dispatchEvent(new Event('input', { bubbles: true }));
    })()`);
    await sleep(250);
    assertCheck(await cdp.eval(`document.querySelector('#env-tag').innerText.includes('Prism · SciPy / NumPy')`), 'prism engine provenance');
    await saveShot('engine-prism.png');
    const escMidRpcs = await cdp.eval(`window.__rpcMethods.slice(${escTitlePos.rpcLen}).filter(m => m === 'prism.graph.update_style').length`);
    await cdp.eval(`document.getElementById('p-canvas-edit').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(120);
    const escAfter = await cdp.eval(`({
      open: !!document.getElementById('p-canvas-edit'),
      txt: document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]')?.textContent || '',
      rpcs: window.__rpcMethods.slice(${escTitlePos.rpcLen}).filter(m => m === 'prism.graph.update_style').length,
    })`);
    assertCheck(escMidRpcs === 0 && !escAfter.open && escAfter.txt === escTitlePos.orig && escAfter.rpcs === 0,
      'edge P1-4 Esc cancels canvas edit with zero RPC and zero residual draft', JSON.stringify({ escMidRpcs, escAfter, orig: escTitlePos.orig }));

    // Trigger 180ms opacity redraw, immediately double-click title, verify freshly swapped SVG still hides chart-title!
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="series"]')?.click()`);
    await sleep(60);
    await cdp.eval(`(() => {
      const op = document.getElementById('p-s.barFillOpacity');
      op.value = '0.55';
      op.dispatchEvent(new Event('input', { bubbles: true }));
    })()`);
    await cdp.mouse('mousePressed', escTitlePos.x, escTitlePos.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', escTitlePos.x, escTitlePos.y, 'left', 0, 2);
    await sleep(280);
    const redrawVis = await cdp.eval(`({
      open: !!document.getElementById('p-canvas-edit'),
      vis: document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]')?.style.visibility || '',
    })`);
    await cdp.eval(`document.getElementById('p-canvas-edit')?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(60);
    assertCheck(redrawVis.open && redrawVis.vis === 'hidden',
      'edge P1-4 SVG redraw while editing keeps chart-title hidden (zero ghosting)', JSON.stringify(redrawVis));

    // (e3) V0.2.0-P1-POLISH (build 26): P1-5 cancelled drag restores SVG & inspector slider; opacity + drag within 180ms preserves opacity!
    const snapDrag = await cdp.eval(`(() => {
      const h = document.querySelector('#p-direct-overlay [data-direct-handle="bar-right"]');
      const bar = document.querySelector('.prism-paper-canvas svg rect[data-role="bar"]');
      h.scrollIntoView({ block: 'center' });
      const r = h.getBoundingClientRect();
      return {
        x: r.left + r.width / 2, y: r.top + r.height / 2,
        w0: bar.getAttribute('width'), x0: bar.getAttribute('x'),
        sl0: document.getElementById('p-s.barWidthPct')?.value || '',
        pv0: document.getElementById('pv-s-barWidthPct')?.textContent || '',
      };
    })()`);
    await cdp.mouse('mousePressed', snapDrag.x, snapDrag.y, 'left', 1, 1);
    await cdp.mouse('mouseMoved', snapDrag.x + 28, snapDrag.y, 'left', 1, 0);
    await sleep(25);
    await cdp.eval(`document.dispatchEvent(new PointerEvent('pointercancel', { pointerId: 1, bubbles: true }))`);
    await sleep(60);
    const snapAfter = await cdp.eval(`(() => {
      const bar = document.querySelector('.prism-paper-canvas svg rect[data-role="bar"]');
      return {
        w1: bar.getAttribute('width'), x1: bar.getAttribute('x'),
        sl1: document.getElementById('p-s.barWidthPct')?.value || '',
        pv1: document.getElementById('pv-s-barWidthPct')?.textContent || '',
      };
    })()`);
    assertCheck(snapAfter.w1 === snapDrag.w0 && snapAfter.x1 === snapDrag.x0 &&
      snapAfter.sl1 === snapDrag.sl0 && snapAfter.pv1 === snapDrag.pv0,
      'edge P1-5 cancelled bar drag restores SVG attrs and inspector slider/readout', JSON.stringify({ snapDrag, snapAfter }));

    const mergePt = await cdp.eval(`(() => {
      const h = document.querySelector('#p-direct-overlay [data-direct-handle="x-axis-end"]');
      const svg = document.querySelector('.prism-paper-canvas svg');
      h.scrollIntoView({ block: 'center' });
      const r = h.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, vb0: svg.getAttribute('viewBox') };
    })()`);
    await cdp.eval(`(() => {
      const op = document.getElementById('p-s.barFillOpacity');
      op.value = '0.4';
      op.dispatchEvent(new Event('input', { bubbles: true }));
    })()`);
    await cdp.drag(mergePt.x, mergePt.y, mergePt.x + 36, mergePt.y, 4);
    await sleep(260);
    const mergeAfter = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const bar = svg?.querySelector('rect[data-role="bar"]');
      return { vb1: svg?.getAttribute('viewBox') || '', opacity: bar?.getAttribute('fill-opacity') || '' };
    })()`);
    assertCheck(mergeAfter.vb1 !== mergePt.vb0 && mergeAfter.opacity === '0.4',
      'edge P1-5 opacity change + axis drag within 180ms preserves both opacity and plotWidth', JSON.stringify({ mergePt, mergeAfter }));

    // (e4) V0.4.0-PRISM9-STUDIO: 4 mandatory Prism 9 Studio screenshots & interactive checks!
    const p9Setup = await cdp.eval(`(async () => {
      const call = async (method, params = {}) => {
        const res = await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method, params }) });
        const data = await res.json();
        if (!data.ok) throw new Error(method + ': ' + JSON.stringify(data.error));
        return data.result;
      };
      const t = (await call('prism.table.create', {
        kind: 'column', name: 'Prism9 Studio',
        groups: [{ name: '对照组' }, { name: '低剂量 10 μM' }, { name: '高剂量 50 μM' }]
      })).table;
      await call('prism.table.paste', {
        tableId: t.tableId, mode: 'replace',
        text: '10.2\\t22.4\\t124\\n11.1\\t25.8\\t138\\n9.6\\t23.9\\t129\\n10.5\\t21.7\\t142\\n9.9\\t24.6\\t131\\n10.8\\t26.1\\t135'
      });
      const a = (await call('prism.analysis.run', { tableId: t.tableId, test: 'multiple_comparisons_tukey' })).analysis;
      const g = (await call('prism.graph.render', { tableId: t.tableId, analysisId: a.analysisId })).graph;
      const g2 = (await call('prism.graph.render', { tableId: t.tableId, analysisId: a.analysisId })).graph;
      await call('prism.graph.update_style', { graphId: g2.graphId, style: { title: '保留的目标图标题' } });
      await call('prism.workspace', { activeGroup: 'graph', activeId: g.graphId });
      return { gid: g.graphId, g2id: g2.graphId, g0id: t.columns[0][2], g1id: t.columns[1][2] };
    })()`);
    // Switch scene wb -> data so prism.load() refreshes workspace & opens active graph g!
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(100);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await sleep(220);
    await cdp.eval(`document.querySelector('[data-pcmd="go"][data-arg="graph:${p9Setup.gid}"]')?.click()`);
    await sleep(160);
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="overview"]')?.click()`);
    await sleep(120);
    const p9Def = await cdp.eval(`(() => {
      const vp = document.querySelector('.prism-canvas-viewport');
      const svg = document.querySelector('.prism-paper-canvas svg');
      const vr = vp?.getBoundingClientRect();
      const sr = svg?.getBoundingClientRect();
      const whiteBars = Array.from(svg?.querySelectorAll('rect[data-role="bar"]') || []).filter(b => b.getAttribute('fill') === '#FFFFFF' && b.getAttribute('stroke') === '#172033');
      const pts = svg?.querySelectorAll('[data-role="point"]').length || 0;
      const legG = svg?.querySelector('[data-role="legend"]');
      const legRect = legG?.querySelector('rect');
      const lr = legG?.getBoundingClientRect();
      const xAx = svg?.querySelector('line[data-role="x-axis"]');
      const xr = xAx?.getBoundingClientRect();
      const sigG = svg?.querySelector('g[data-role="sig-brackets"]');
      const br = sigG?.getBoundingClientRect();
      const barsOverlap = Array.from(svg?.querySelectorAll('rect[data-role="bar"]') || []).some(b => {
        const q = b.getBoundingClientRect();
        return lr && q.left < lr.right && q.right > lr.left && q.top < lr.bottom && q.bottom > lr.top;
      });
      const sigOverlap = !!(lr && br && br.width > 0 && br.left < lr.right && br.right > lr.left && br.top < lr.bottom && br.bottom > lr.top);
      return {
        fitActive: !!document.getElementById('p-zoom-fit')?.classList.contains('is-active'),
        fitsVp: !!(vr && sr && sr.left >= vr.left - 2 && sr.right <= vr.right + 2 && sr.top >= vr.top - 2 && sr.bottom <= vr.bottom + 2),
        legPos: legG?.getAttribute('data-legend-pos'),
        legRightOfAxis: !!(lr && xr && lr.left >= xr.right - 2),
        legInsideSvg: !!(lr && sr && lr.right <= sr.right + 2 && lr.bottom <= sr.bottom + 2),
        barsOverlap, sigOverlap,
        whiteBars: whiteBars.length, pts, legWhite: legRect?.getAttribute('fill') === '#FFFFFF', legBorder: legRect?.getAttribute('stroke') === '#172033', svgRings: svg?.querySelectorAll('.prism-direct-select-ring').length || 0,
        zoomPct: document.getElementById('p-zoom-pct')?.textContent || '',
        svgW0: sr?.width || 0,
      };
    })()`);
    assertCheck(p9Def.fitActive && p9Def.fitsVp && p9Def.legPos === 'top_right' && p9Def.legRightOfAxis && p9Def.legInsideSvg && !p9Def.barsOverlap && !p9Def.sigOverlap && p9Def.whiteBars >= 1 && p9Def.pts >= 6 && p9Def.legWhite && p9Def.legBorder && p9Def.svgRings === 0,
      'edge V0.4.1 auto-fit viewport + Prism top_right vertical legend (zero overlap/clip) + white-fill control', JSON.stringify(p9Def));
    await saveShot('prism9-01-white-control-default.png');

    // V0.4.1 manual zoom lock & restore fit, legend right-click menu, top-level font switch to Times New Roman, Songti SC!
    await cdp.eval(`document.getElementById('p-zoom-menu-trigger')?.click()`);
    await sleep(40);
    await cdp.eval(`document.querySelector('#p-ui-popover [data-pcmd="plus"]')?.click()`);
    await sleep(60);
    const manualInfo = await cdp.eval(`({
      fitActive: !!document.getElementById('p-zoom-fit')?.classList.contains('is-active'),
      svgW1: document.querySelector('.prism-paper-canvas svg')?.getBoundingClientRect().width || 0,
    })`);
    await cdp.send('Emulation.setDeviceMetricsOverride',{width:1280,height:920,deviceScaleFactor:1,mobile:false});
    await sleep(100);
    const afterResizeManual = await cdp.eval(`({
      fitActive: !!document.getElementById('p-zoom-fit')?.classList.contains('is-active'),
      svgW2: document.querySelector('.prism-paper-canvas svg')?.getBoundingClientRect().width || 0,
    })`);
    assertCheck(!manualInfo.fitActive && manualInfo.svgW1 > p9Def.svgW0 + 4 && !afterResizeManual.fitActive && Math.abs(afterResizeManual.svgW2 - manualInfo.svgW1) <= 2,
      'edge V0.4.1 manual zoom locks across window resize', JSON.stringify({ svgW0: p9Def.svgW0, manualInfo, afterResizeManual }));
    await cdp.send('Emulation.setDeviceMetricsOverride',{width:1360,height:960,deviceScaleFactor:1,mobile:false});
    await cdp.eval(`document.getElementById('p-zoom-fit')?.click()`);
    await sleep(120);
    const restoredFit = await cdp.eval(`(() => {
      const vp = document.querySelector('.prism-canvas-viewport')?.getBoundingClientRect();
      const sr = document.querySelector('.prism-paper-canvas svg')?.getBoundingClientRect();
      return { fitActive: !!document.getElementById('p-zoom-fit')?.classList.contains('is-active'), fits: !!(vp && sr && sr.right <= vp.right + 2 && sr.bottom <= vp.bottom + 2) };
    })()`);
    assertCheck(restoredFit.fitActive && restoredFit.fits, 'edge V0.4.1 clicking 适应 restores auto-fit', JSON.stringify(restoredFit));

    // Switch font directly from top of 整图概览 -> verify bidirectional sync + 100% inline <text> font-family + capture prism9-05!
    await cdp.eval(`(() => {
      const sel = document.getElementById('p-s.fontFamily');
      sel.value = 'Times New Roman, Songti SC';
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await sleep(240);
    const fontCheckMain = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const allTxt = Array.from(svg?.querySelectorAll('text, tspan') || []);
      const sMain = document.getElementById('p-s.fontFamily')?.value || '';
      const html = svg?.outerHTML || '';
      return {
        sMain,
        count: allTxt.length,
        allMatch: allTxt.length >= 6 && allTxt.every(n => n.getAttribute('font-family') === 'Times New Roman, Songti SC'),
        noSysFont: !/(-apple-system|BlinkMacSystemFont|system-ui)/.test(html),
      };
    })()`);
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="axes"]')?.click()`);
    await sleep(60);
    const hasDupFontAx = await cdp.eval(`!!document.getElementById('p-s.fontFamily-ax')`);
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="overview"]')?.click()`);
    await sleep(60);
    const sMainAfter = await cdp.eval(`document.getElementById('p-s.fontFamily')?.value || ''`);
    const fontCheck = { ...fontCheckMain, hasDupFontAx, sMainAfter };
    assertCheck(fontCheck.sMain === 'Times New Roman, Songti SC' && !fontCheck.hasDupFontAx && fontCheck.sMainAfter === 'Times New Roman, Songti SC' && fontCheck.allMatch && fontCheck.noSysFont,
      'edge V0.4.1 overview fontFamily persists without duplicate axes dropdown & inlines on 100% SVG <text>/<tspan>', JSON.stringify(fontCheck));
    // Verify right-click legend menu opens cleanly
    const legPt = await cdp.eval(`(() => {
      const r = document.querySelector('.prism-paper-canvas svg [data-role="legend"]')?.getBoundingClientRect();
      return r ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null;
    })()`);
    assertCheck(!!legPt, 'edge V0.4.1 legend element clickable');
    await cdp.clickAt(legPt.x, legPt.y, 'right');
    await sleep(60);
    const legCtxTxt = await cdp.eval(`document.getElementById('p-legend-ctx-menu')?.textContent || ''`);
    assertCheck(legCtxTxt.includes('右上（默认）') && legCtxTxt.includes('隐藏图例'), 'edge V0.4.1 legend right-click menu works', legCtxTxt);
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
    await sleep(80);
    const legCtxClosed = await cdp.eval(`!document.getElementById('p-legend-ctx-menu')`);
    assertCheck(legCtxClosed, 'edge V0.4.1 Escape closes legend right-click menu cleanly');
    await saveShot('prism9-05-autofit-topright-font.png');

    // Click bar -> blue selection ring ONLY in #p-direct-overlay + apply hatch_right override + open rich bar ctx menu!
    const p9BarPt = await cdp.eval(`(() => {
      const b = document.querySelectorAll('.prism-paper-canvas svg rect[data-role="bar"]')[1];
      b.scrollIntoView({ block: 'center' });
      const r = b.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    })()`);
    await cdp.clickAt(p9BarPt.x, p9BarPt.y, 'left');
    await sleep(160);
    await cdp.eval(`(async () => {
      const sel = document.querySelector('[data-pfield="sr.barPattern"]');
      if (sel) { sel.value = 'hatch_right'; sel.dispatchEvent(new Event('change', { bubbles: true })); }
    })()`);
    await sleep(220);
    const p9Sel = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const ov = document.getElementById('p-direct-overlay');
      const seg = document.querySelector('.ps4-seg')?.textContent || '';
      return {
        svgRings: svg?.querySelectorAll('.prism-direct-select-ring').length || 0,
        ovRings: ov?.querySelectorAll('.prism-direct-select-ring').length || 0,
        hasPat: (svg?.innerHTML || '').includes('url(#pat-'),
        seg,
      };
    })()`);
    assertCheck(p9Sel.svgRings === 0 && p9Sel.ovRings >= 1 && p9Sel.hasPat && p9Sel.seg.includes('仅此组') && p9Sel.seg.includes('全部组'),
      'edge V0.4.0 bar selection ring only in HTML overlay, hatch_right override & scope toggle', JSON.stringify(p9Sel));
    await cdp.clickAt(p9BarPt.x, p9BarPt.y, 'right');
    await sleep(80);
    const p9CtxTxt = await cdp.eval(`document.getElementById('p-bar-ctx-menu')?.textContent || ''`);
    assertCheck(p9CtxTxt.includes('一键白柱黑框经典对照') && p9CtxTxt.includes('仅改柱子填充色') && p9CtxTxt.includes('仅改边框颜色') && p9CtxTxt.includes('柱子填充图案') && p9CtxTxt.includes('散点形状与颜色') && p9CtxTxt.includes('在左侧加分组竖线'),
      'edge V0.4.0 rich bar context menu exposes decoupled actions', p9CtxTxt);
    await saveShot('prism9-02-bar-selected-pattern-ctx.png');
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
    await sleep(50);

    // Axis break + 45deg labels + group divider + academic sub/sup title + micro-toolbar!
    await cdp.eval(`(async () => {
      const call = async (method, params = {}) => (await (await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method, params }) })).json());
      await call('prism.graph.update_style', {
        graphId: '${p9Setup.gid}',
        style: {
          title: 'PARP-1 / CO_{2} 相对表达量 (R^{2} = 0.98)',
          xAxis: { labelAngle: 45 },
          yAxis: { breakEnabled: true, breakFrom: 32, breakTo: 105, breakGapPct: 10 },
          groupDividers: ['${p9Setup.g1id}'],
          frameStyle: 'open_L',
        }
      });
      document.querySelector('[data-scene-go="wb"]')?.click();
    })()`);
    await sleep(100);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await sleep(220);
    await cdp.eval(`document.querySelector('[data-pcmd="go"][data-arg="graph:${p9Setup.gid}"]')?.click()`);
    await sleep(160);
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="overview"]')?.click()`);
    await sleep(120);
    const p9Ax = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const html = svg?.innerHTML || '';
      return { hasSub: html.includes('baseline-shift="sub"'), hasSup: html.includes('baseline-shift="super"'), has45: html.includes('rotate(-45'), hasDiv: !!svg?.querySelector('[data-role="group-divider"]') };
    })()`);
    assertCheck(p9Ax.hasSub && p9Ax.hasSup && p9Ax.has45 && p9Ax.hasDiv,
      'edge V0.4.0 axis break, 45deg labels, group divider & academic sub/sup SVG', JSON.stringify(p9Ax));
    // Open inline title editor briefly to capture floating academic micro-toolbar!
    const p9TitlePt = await cdp.eval(`(() => {
      const n = document.querySelector('.prism-paper-canvas svg [data-role="chart-title"]');
      n.scrollIntoView({ block: 'center' });
      const r = n.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    })()`);
    await cdp.mouse('mousePressed', p9TitlePt.x, p9TitlePt.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', p9TitlePt.x, p9TitlePt.y, 'left', 0, 2);
    await sleep(80);
    const acadOpen = await cdp.eval(`!!document.getElementById('p-acad-bar')`);
    assertCheck(acadOpen, 'edge V0.4.0 floating academic micro-toolbar appears while editing');
    await saveShot('prism9-03-axis-break-45deg-academic.png');
    await cdp.eval(`document.getElementById('p-canvas-edit')?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(60);

    // Style Wand copies visual style to g2 while preserving g2 title!
    await cdp.eval(`(async () => {
      document.getElementById('p-styletpl-trigger')?.click();
      await new Promise(r => setTimeout(r, 40));
      document.querySelector('[data-pcmd="wandCopy"]')?.click();
      await new Promise(r => setTimeout(r, 40));
      document.getElementById('p-styletpl-trigger')?.click();
      await new Promise(r => setTimeout(r, 40));
      document.querySelector('[data-pcmd="wandOpen"]')?.click();
      await new Promise(r => setTimeout(r, 40));
      document.querySelector('[data-pcmd="wandApply"]')?.click();
      await new Promise(r => setTimeout(r, 180));
    })()`);
    await sleep(160);
    const g2Check = await cdp.eval(`(async () => {
      const ws = (await (await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method: 'prism.workspace', params: {} }) })).json()).result;
      const g2 = ws.graphs.find(x => x.graphId === '${p9Setup.g2id}');
      return { title: g2?.style?.title, angle: g2?.style?.xAxis?.labelAngle, breakOn: g2?.style?.yAxis?.breakEnabled, frame: g2?.style?.frameStyle };
    })()`);
    assertCheck(g2Check.title === '保留的目标图标题' && g2Check.angle === 45 && g2Check.frame === 'open_L' && g2Check.breakOn === false,
      'edge V0.4.0 Style Wand copies visual style while preserving target title and avoiding data-specific break range', JSON.stringify(g2Check));

    // Violin (SciPy KDE) screenshot + verify before_after & horizontal bar render!
    await cdp.eval(`(async () => {
      const call = async (method, params = {}) => (await (await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method, params }) })).json());
      await call('prism.graph.update_style', {
        graphId: '${p9Setup.gid}',
        style: { chartType: 'violin', yAxis: { breakEnabled: false }, xAxis: { labelAngle: 0 }, title: '小提琴分布图（SciPy KDE + 中位数/IQR）' }
      });
      document.querySelector('[data-scene-go="wb"]')?.click();
    })()`);
    await sleep(100);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await sleep(220);
    await cdp.eval(`document.querySelector('[data-pcmd="go"][data-arg="graph:${p9Setup.gid}"]')?.click()`);
    await sleep(240);
    const vioCount = await cdp.eval(`document.querySelectorAll('.prism-paper-canvas svg [data-role="violin"]').length`);
    assertCheck(vioCount === 3, 'edge V0.4.0 violin renders 3 SciPy KDE paths', String(vioCount));
    await saveShot('prism9-04-violin-before-after.png');
    const baCheck = await cdp.eval(`(async () => {
      const call = async (method, params = {}) => (await (await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method, params }) })).json()).result;
      const r1 = await call('prism.graph.update_style', { graphId: '${p9Setup.gid}', style: { chartType: 'before_after' } });
      const r2 = await call('prism.graph.update_style', { graphId: '${p9Setup.gid}', style: { chartType: 'bar_scatter', barOrientation: 'horizontal' } });
      return { hasPair: r1.svg.includes('data-role="pair-line"'), hasHorizBar: r2.svg.includes('data-role="bar"') };
    })()`);
    assertCheck(baCheck.hasPair && baCheck.hasHorizBar, 'edge V0.4.0 before_after & horizontal bars render cleanly', JSON.stringify(baCheck));

    // (e5) V0.4.2-SCI-PRISM-LOOK: 1:1 pure-synthetic replica via one-click SCI 黑白发表（Prism） preset!
    const sciSetup = await cdp.eval(`(async () => {
      const call = async (method, params = {}) => {
        const res = await fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method, params }) });
        const data = await res.json();
        if (!data.ok) throw new Error(method + ': ' + JSON.stringify(data.error));
        return data.result;
      };
      const t = (await call('prism.table.create', {
        kind: 'column', name: 'SCI Replica',
        groups: [{ name: 'Control' }, { name: 'Treatment' }],
      })).table;
      await call('prism.table.paste', { tableId: t.tableId, mode: 'replace', text: '0.42\\t0.16\\n0.52\\t0.22\\n0.62\\t0.28' });
      const a = (await call('prism.analysis.run', { tableId: t.tableId, test: 'ttest_independent' })).analysis;
      const g = (await call('prism.graph.render', { tableId: t.tableId, analysisId: a.analysisId })).graph;
      await call('prism.graph.update_style', {
        graphId: g.graphId,
        style: { yLabel: 'Relative cell growth', xLabel: '', yAxis: { mode: 'manual', min: 0.0, max: 0.8, step: 0.2 } }
      });
      await call('prism.workspace', { activeGroup: 'graph', activeId: g.graphId });
      document.querySelector('[data-scene-go="wb"]')?.click();
      return { gid: g.graphId };
    })()`);
    await sleep(100);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await sleep(200);
    await cdp.eval(`document.querySelector('[data-pcmd="go"][data-arg="graph:${sciSetup.gid}"]')?.click()`);
    await sleep(200);
    // Open palette secondary popover and click top SCI 黑白发表（Prism） preset button!
    const firstPalInPop = await cdp.eval(`(async () => {
      document.getElementById('p-palette-trigger')?.click();
      await new Promise(r => setTimeout(r, 60));
      const first = document.querySelector('#p-ui-popover .prism-palette-opt')?.getAttribute('data-arg') || '';
      document.querySelector('#p-ui-popover [data-pcmd="palette"][data-arg="sci_bw"]')?.click();
      return first;
    })()`);
    await sleep(260);
    const sciCheck = await cdp.eval(`(() => {
      const vp = document.querySelector('.prism-canvas-viewport')?.getBoundingClientRect();
      const svg = document.querySelector('.prism-paper-canvas svg');
      const sr = svg?.getBoundingClientRect();
      const yAxis = svg?.querySelector('line[data-role="y-axis"]');
      const bars = Array.from(svg?.querySelectorAll('rect[data-role="bar"]') || []);
      const sigG = svg?.querySelector('g[data-role="sig-brackets"]');
      const stars = Array.from(sigG?.querySelectorAll('[data-role="sig-star"]') || []);
      const legG = svg?.querySelector('[data-role="legend"]');
      const legRect = legG?.querySelector('rect');
      const legTxt = legG?.querySelector('text');
      const lr = legG?.getBoundingClientRect();
      const xr = svg?.querySelector('line[data-role="x-axis"]')?.getBoundingClientRect();
      const tickTexts = Array.from(svg?.querySelectorAll('text[text-anchor="end"]') || []).map(n => n.textContent.trim()).filter(s => /^[0-9.]+$/.test(s));
      const allTxt = Array.from(svg?.querySelectorAll('text, tspan') || []);
      const html = svg?.outerHTML || '';
      const firstPal = ${JSON.stringify(firstPalInPop)};
      return {
        firstPal,
        ticks: tickTexts,
        hasTitle: !!svg?.querySelector('[data-role="chart-title"]'),
        starCount: stars.length,
        starText: stars[0]?.textContent?.trim() || '',
        bracketPaths: sigG?.querySelectorAll('path').length || 0,
        axisStroke: yAxis?.getAttribute('stroke'),
        axisW: yAxis?.getAttribute('stroke-width'),
        bar0Fill: bars[0]?.getAttribute('fill'),
        bar0Stroke: bars[0]?.getAttribute('stroke'),
        bar1Fill: bars[1]?.getAttribute('fill'),
        bar1Op: bars[1]?.getAttribute('fill-opacity'),
        legW: Number(legRect?.getAttribute('width') || 0),
        legH: Number(legRect?.getAttribute('height') || 0),
        legWeight: legTxt?.getAttribute('font-weight'),
        legRightOfPlot: !!(lr && xr && lr.left >= xr.right - 2),
        legInsideSvg: !!(lr && sr && lr.right <= sr.right + 2),
        allTimes: allTxt.length >= 6 && allTxt.every(n => n.getAttribute('font-family') === 'Times New Roman'),
        noSysFont: !/(-apple-system|BlinkMacSystemFont|system-ui)/.test(html),
        fitsVp: !!(vp && sr && sr.left >= vp.left - 2 && sr.right <= vp.right + 2 && sr.top >= vp.top - 2 && sr.bottom <= vp.bottom + 2),
      };
    })()`);
    assertCheck(
      sciCheck.firstPal === 'sci_bw' &&
      ['0.0', '0.2', '0.4', '0.6', '0.8'].every(t => sciCheck.ticks.includes(t)) &&
      !sciCheck.hasTitle &&
      sciCheck.starCount === 1 && sciCheck.starText === '*' && sciCheck.bracketPaths === 0 &&
      sciCheck.axisStroke === '#000000' && sciCheck.axisW === '2.5' &&
      sciCheck.bar0Fill === '#FFFFFF' && sciCheck.bar0Stroke === '#000000' &&
      sciCheck.bar1Fill === '#000000' && Number(sciCheck.bar1Op) === 1 &&
      sciCheck.legW > sciCheck.legH * 1.5 && sciCheck.legWeight === 'normal' &&
      sciCheck.legRightOfPlot && sciCheck.legInsideSvg &&
      sciCheck.allTimes && sciCheck.noSysFont && sciCheck.fitsVp,
      'edge V0.4.2 one-click SCI 黑白发表（Prism） matches all pixel/font/decimal/star/legend specs',
      JSON.stringify(sciCheck)
    );
    await saveShot('prism9-06-sci-bw-replica.png');

    // (f) Excel data table split-border root fix: full-bleed borderless input inside td with single 2px focus ring & 34px row height.
    await cdp.eval(`document.querySelector('[data-pcmd="go"][data-arg^="table:"]').click()`);
    await sleep(120);
    const cellPt = await cdp.eval(`(() => {
      const td = document.getElementById('pctd-1:0');
      if (!td) return null;
      td.scrollIntoView({ block: 'center' });
      const r = td.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    })()`);
    await cdp.mouse('mousePressed', cellPt.x, cellPt.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', cellPt.x, cellPt.y, 'left', 0, 2);
    await sleep(60);
    const excelCheck = await cdp.eval(`(() => {
      const td = document.getElementById('pctd-1:0');
      const inp = document.getElementById('pc-1:0');
      const tr = td.getBoundingClientRect(), ir = inp.getBoundingClientRect();
      const ics = getComputedStyle(inp), tcs = getComputedStyle(td);
      return {
        tdW: tr.width, inpW: ir.width, tdH: tr.height,
        inpBorderTop: ics.borderTopWidth, inpBorderRight: ics.borderRightWidth,
        tdShadow: tcs.boxShadow,
      };
    })()`);
    assertCheck(excelCheck.inpBorderTop === '0px' && excelCheck.inpBorderRight === '0px' &&
      excelCheck.inpW >= excelCheck.tdW - 2 && excelCheck.tdH >= 33 && excelCheck.tdShadow !== 'none',
      'edge V0.2.0 Excel cell input full-bleed borderless with single td focus ring', JSON.stringify(excelCheck));

    // (g) WB notebook group chip inline rename + profile_peak green dashed ROI box & right-click menu!
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]').click()`);
    await sleep(140);
    const chipPt = await cdp.eval(`(() => {
      const c = document.querySelector('[data-nb-brush="实验组"]');
      if (!c) return null;
      c.scrollIntoView({ block: 'center' });
      const r = c.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    })()`);
    assertCheck(!!chipPt, 'edge V0.2.0 WB group brush chip present');
    await cdp.mouse('mousePressed', chipPt.x, chipPt.y, 'left', 1, 2);
    await cdp.mouse('mouseReleased', chipPt.x, chipPt.y, 'left', 0, 2);
    await sleep(60);
    const grpInpOpen = await cdp.eval(`!!document.getElementById('nb-group-rename-input')`);
    await cdp.eval(`(() => {
      const inp = document.getElementById('nb-group-rename-input');
      inp.value = '给药组';
      inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    })()`);
    await sleep(160);
    const grpRenamed = await cdp.eval(`({
      hasNewChip: !!document.querySelector('[data-nb-brush="给药组"]'),
      hasOldChip: !!document.querySelector('[data-nb-brush="实验组"]'),
      laneGroups: window.__edgeHook.ensureNotebook().blots[0].lanes.map(l => l.group),
    })`);
    assertCheck(grpInpOpen && grpRenamed.hasNewChip && !grpRenamed.hasOldChip && grpRenamed.laneGroups.includes('给药组'),
      'edge V0.2.0 WB group chip double-click inline rename propagates to lanes & chips', JSON.stringify(grpRenamed));
    // Rename back cleanly
    await cdp.eval(`window.__edgeHook.nbRenameGroup('给药组', '实验组')`);
    await sleep(120);

    // Peak big green dashed ROI box & right-click menu
    await cdp.eval(`window.__edgeHook.nbUpdateStrip('blot-1-internal-1', { quantMethod: 'profile_peak' })`);
    await sleep(140);
    // V0.2.1: switching to unconfirmed profile_peak starts in direct-draw mode; drag a box first.
    const drawInit2 = await cdp.eval(`(() => {
      const el = document.querySelector('[data-nb-peak-draw="blot-1-internal-1"]');
      if (!el) return null;
      el.scrollIntoView({ block: 'center' });
      const r = el.getBoundingClientRect();
      return { x0: r.left + r.width * 0.04, x1: r.left + r.width * 0.96, y0: r.top + r.height * 0.12, y1: r.top + r.height * 0.88 };
    })()`);
    if (drawInit2) {
      await cdp.drag(drawInit2.x0, drawInit2.y0, drawInit2.x1, drawInit2.y1, 6);
      await sleep(180);
    }
    const peakBoxCheck = await cdp.eval(`(() => {
      const box = document.querySelector('[data-nb-peak-roi="blot-1-internal-1"]');
      if (!box) return null;
      const cs = getComputedStyle(box);
      const handles = box.querySelectorAll('[data-nb-peak-handle]').length;
      return { borderStyle: cs.borderTopStyle, pe: cs.pointerEvents, handles };
    })()`);
    assertCheck(peakBoxCheck && peakBoxCheck.borderStyle === 'dashed' && peakBoxCheck.pe === 'none' && peakBoxCheck.handles === 8,
      'edge V0.2.0 profile_peak green dashed big ROI box with 8 handles & pass-through interior', JSON.stringify(peakBoxCheck));
    const peakE = await cdp.eval(`(() => {
      const h = document.querySelector('[data-nb-peak-roi="blot-1-internal-1"] [data-nb-peak-handle="e"]');
      h.scrollIntoView({ block: 'center' });
      const r = h.getBoundingClientRect();
      const s = window.__edgeHook.ensureNotebook().blots[0].strips[0];
      return { x: r.left + r.width / 2, y: r.top + r.height / 2, w0: s.profile.roi.width };
    })()`);
    await cdp.drag(peakE.x, peakE.y, peakE.x - 48, peakE.y, 6);
    await sleep(180);
    const peakW1 = await cdp.eval(`window.__edgeHook.ensureNotebook().blots[0].strips[0].profile.roi.width`);
    assertCheck(peakW1 < peakE.w0, 'edge V0.2.0 dragging peak ROI right handle narrows ROI', JSON.stringify({ w0: peakE.w0, w1: peakW1 }));
    // P1-2: Drag right handle outward beyond cropped box edge to expand ROI back toward full source width!
    const peakE2 = await cdp.eval(`(() => {
      const h = document.querySelector('[data-nb-peak-roi="blot-1-internal-1"] [data-nb-peak-handle="e"]');
      h.scrollIntoView({ block: 'center' });
      const r = h.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    })()`);
    await cdp.drag(peakE2.x, peakE2.y, peakE2.x + 120, peakE2.y, 6);
    await sleep(180);
    const peakW2 = await cdp.eval(`window.__edgeHook.ensureNotebook().blots[0].strips[0].profile.roi.width`);
    assertCheck(peakW2 > peakW1, 'edge P1-2 dragging peak ROI right handle outward expands ROI', JSON.stringify({ w1: peakW1, w2: peakW2 }));
    // P1-2: Enter redraw mode on cropped strip -> switches <img> src to fullPreviewDataURL and maps full-source coords!
    const preRedraw = await cdp.eval(`(() => {
      const s = window.__edgeHook.ensureNotebook().blots[0].strips[0];
      return { fullLen: (s.fullPreviewDataURL || '').length, cropLen: (s.previewDataURL || '').length, same: s.fullPreviewDataURL === s.previewDataURL, srcW: s.sourceWidth, srcH: s.sourceHeight };
    })()`);
    const peakBlankDraw = await cdp.eval(`(() => {
      const c = document.querySelector('[data-nb-canvas="blot-1-internal-1"]');
      c.scrollIntoView({ block: 'center' });
      const r = c.getBoundingClientRect();
      return { x: r.left + r.width * 0.9, y: r.top + r.height * 0.2 };
    })()`);
    await cdp.clickAt(peakBlankDraw.x, peakBlankDraw.y, 'right');
    await sleep(60);
    await cdp.eval(`document.querySelector('[data-nb-ctx="peak-redraw-full"]').click()`);
    await sleep(120);
    const drawImgCheck = await cdp.eval(`(() => {
      const s = window.__edgeHook.ensureNotebook().blots[0].strips[0];
      const img = document.getElementById('nb-img-blot-1-internal-1');
      const box = document.querySelector('[data-nb-peak-draw="blot-1-internal-1"]');
      const r = box.getBoundingClientRect();
      return { shownFull: img?.getAttribute('src') === s.fullPreviewDataURL, x0: r.left + r.width * 0.25, x1: r.left + r.width * 0.75, y0: r.top + r.height * 0.2, y1: r.top + r.height * 0.8 };
    })()`);
    await cdp.drag(drawImgCheck.x0, drawImgCheck.y0, drawImgCheck.x1, drawImgCheck.y1, 6);
    await sleep(180);
    const redrawnRoi = await cdp.eval(`window.__edgeHook.ensureNotebook().blots[0].strips[0].cropRoi`);
    assertCheck(drawImgCheck.shownFull && redrawnRoi && Math.abs(redrawnRoi.x - preRedraw.srcW * 0.25) < 25 && Math.abs(redrawnRoi.width - preRedraw.srcW * 0.5) < 30,
      'edge P1-2 cropped profile_peak redraw displays full source & maps coordinates accurately', JSON.stringify({ preRedraw, shownFull: drawImgCheck.shownFull, redrawnRoi }));
    // Right-click blank peak canvas opens peak menu -> reset ROI!
    const peakBlank = await cdp.eval(`(() => {
      const c = document.querySelector('[data-nb-canvas="blot-1-internal-1"]');
      const r = c.getBoundingClientRect();
      return { x: r.left + r.width * 0.9, y: r.top + r.height * 0.2 };
    })()`);
    await cdp.clickAt(peakBlank.x, peakBlank.y, 'right');
    await sleep(60);
    const peakMenu = await cdp.eval(`document.getElementById('wb-nb-ctx-menu')?.textContent || ''`);
    assertCheck(peakMenu.includes('重画波峰大方框') && peakMenu.includes('复位波峰测区为全图'),
      'edge V0.2.0 peak canvas right-click menu exposes redraw & reset ROI', peakMenu);
    await cdp.eval(`document.querySelector('[data-nb-ctx="peak-reset-roi"]').click()`);
    await sleep(160);
    const peakResetW = await cdp.eval(`window.__edgeHook.ensureNotebook().blots[0].strips[0].cropRoi`);
    assertCheck(peakResetW === null, 'edge V0.2.0 reset ROI clears cropRoi to full image', JSON.stringify(peakResetW));

    // 8C. V0.2.2-PEAK-FIX: 4:3 auto-cropped strip keeps big zoomed view when switching to profile_peak + 5 visual shots!
    await cdp.eval(`(async () => {
      const h = window.__edgeHook, id = 'blot-1-internal-1';
      h.ensureNotebook().blots[0].strips[0].expanded = false;
      h.ensureNotebook().blots[0].strips[0].peakRoiConfirmed = false;
      h.ensureNotebook().blots[0].strips[0]._peakRestored = false;
      await h.nbOpenStripImage(id, 'images/align.png', { autoCrop: true, quantMethod: 'uniform_box', initialEmpty: true, padColor: '000000' });
      document.querySelector('[data-nb-strip="blot-1-internal-1"]').scrollIntoView({ block: 'center' });
    })()`);
    await sleep(120);
    const wBeforePeak = await cdp.eval(`document.getElementById('nb-img-blot-1-internal-1').getBoundingClientRect().width`);
    await cdp.eval(`window.__edgeHook.nbUpdateStrip('blot-1-internal-1', { quantMethod: 'profile_peak' })`);
    await sleep(160);
    const peak43 = await cdp.eval(`(() => {
      const card = document.querySelector('[data-nb-strip="blot-1-internal-1"]');
      card.scrollIntoView({ block: 'center' });
      const img = document.getElementById('nb-img-blot-1-internal-1');
      const drawEl = card.querySelector('[data-nb-peak-draw]');
      const hint = card.querySelector('[data-nb-card-hint]');
      const cR = card.getBoundingClientRect(), hR = hint.getBoundingClientRect();
      return {
        w: img.getBoundingClientRect().width,
        drawBorder: drawEl ? getComputedStyle(drawEl).borderTopStyle : '',
        zoomBtns: card.querySelectorAll('[data-nb-card-zoom]').length,
        hintNoClip: hint.scrollWidth <= hint.clientWidth + 2 && hR.left >= cR.left - 1 && hR.right <= cR.right + 1,
        shownCropped: img.getAttribute('src') === window.__edgeHook.ensureNotebook().blots[0].strips[0].previewDataURL,
      };
    })()`);
    assertCheck(peak43.shownCropped && peak43.w >= wBeforePeak * 0.7 && peak43.drawBorder === 'none' &&
      peak43.zoomBtns === 3 && peak43.hintNoClip,
      'edge V0.2.2 4:3 auto-cropped strip retains big zoomed preview in peakDrawMode with zoom bar, clean border & unclipped hint',
      JSON.stringify({ wBeforePeak, peak43 }));
    assertCheck(await cdp.eval(`document.querySelector('#env-tag').innerText.includes('ImageJ1 1.54p + SciPy')`), 'wb engine provenance');
    await saveShot('engine-wb.png');
    await saveShot('01-peak-draw-ready.png');

    // Drag a big box across the zoomed 4:3 cropped strip -> 02-peak-after-draw.png
    const draw43 = await cdp.eval(`(() => {
      const r = document.querySelector('[data-nb-peak-draw="blot-1-internal-1"]').getBoundingClientRect();
      return { x0: r.left + r.width * 0.04, x1: r.left + r.width * 0.96, y0: r.top + r.height * 0.25, y1: r.top + r.height * 0.78 };
    })()`);
    await cdp.drag(draw43.x0, draw43.y0, draw43.x1, draw43.y1, 6);
    await sleep(220);
    await cdp.eval(`document.querySelector('[data-nb-strip="blot-1-internal-1"]').scrollIntoView({ block: 'start' })`);
    await sleep(80);
    await saveShot('02-peak-after-draw.png');

    // Open drawer -> 03-peak-drawer-open.png
    await cdp.eval(`document.querySelector('[data-nb-toggle-drawer="blot-1-internal-1"]').click()`);
    await sleep(100);
    await cdp.eval(`document.querySelector('#nb-drawer-blot-1-internal-1').scrollIntoView({ block: 'end' })`);
    await sleep(80);
    const tog43 = await cdp.eval(`document.querySelector('.wb-nb-drawer #nb-auto-crop-toggle')?.closest('label')?.getBoundingClientRect().width || 9999`);
    assertCheck(tog43 < 280, 'edge V0.2.2 drawer toggle compact width <280px in 4:3 shot', JSON.stringify(tog43));
    await saveShot('03-peak-drawer-open.png');

    // Open picker & hover -> 04-img-picker-hover.png
    await cdp.eval(`(() => {
      const btn = document.querySelector('[data-nb-strip="blot-1-internal-1"] [data-nb-open-picker="blot-1-internal-1"]');
      btn.scrollIntoView({ block: 'center' });
      btn.click();
    })()`);
    await sleep(60);
    await cdp.eval(`document.querySelectorAll('#wb-nb-img-picker [data-nb-pick-item]')[0].dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }))`);
    await sleep(180);
    await saveShot('04-img-picker-hover.png');
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(60);

    // Topbar & group area -> 05-top-status-clean.png
    await cdp.eval(`(() => { const sc = document.querySelector('.work-content'); if (sc) sc.scrollTop = 0; window.scrollTo(0, 0); })()`);
    await sleep(100);
    await saveShot('05-top-status-clean.png');

    // =========================================================================
    // V0.6.0-PURE-MEASUREMENT-STUDIO real headless Edge checks & 4 new shots
    // Recycle headless Edge cleanly before the V0.6.x suite so each browser
    // process stays well under macOS loginwindow's 30s BTM windowless-app limit.
    // =========================================================================
    await openEdgeSession(1360, 960);
    await sleep(160);

    const waitFor = async (expr, timeoutMs = 6000, label = 'cond') => {
      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        if (await cdp.eval(`Boolean(${expr})`)) return true;
        await sleep(60);
      }
      throw new Error(`EDGE_TIMEOUT: ${label} (${expr})`);
    };

    // Shot 2: Step 1 WB clean 2-step topbar (check zero paper/archive noise & roomy project name)
    await cdp.eval(`(async () => {
      const h = window.__edgeHook;
      await h.startup.catch(() => {});
      h.acceptProject(${JSON.stringify(created.result)});
      h.state.scene = 'wb';
      h.state.quant.mode = 'wb';
      h.render();
      const sc = document.querySelector('.work-content'); if (sc) sc.scrollTop = 0;
      window.scrollTo(0, 0);
    })()`);
    await sleep(220);
    const topbarWb = await cdp.eval(`(() => {
      const btns = [...document.querySelectorAll('[data-scene-go]')];
      const tb = document.querySelector('.topbar');
      const pName = document.querySelector('#project-path')?.getBoundingClientRect();
      const bodyTxt = document.body.innerText || '';
      return {
        stepCount: btns.length,
        steps: btns.map(b => b.dataset.sceneGo),
        overflowX: tb ? tb.scrollWidth - tb.clientWidth : 999,
        projW: pName ? Math.round(pName.width) : 0,
        projText: document.querySelector('#project-path')?.textContent || '',
        hasForbidden: ['论文对照','文献与归档','设为论文来源','论文：尚未绑定','工作站草稿','下一步：论文对照'].some(w => bodyTxt.includes(w)),
        hasCloudBtn: !!document.querySelector('#cloud-badge') && !document.querySelector('#cloud-badge').hidden,
        hasAutoSave: !!document.querySelector('#auto-save-hint') && !document.querySelector('#auto-save-hint').hidden,
      };
    })()`);
    assertCheck(topbarWb.stepCount === 3 && topbarWb.steps.join(',') === 'hub,wb,data' && topbarWb.overflowX <= 1 && !topbarWb.hasForbidden && topbarWb.hasCloudBtn && topbarWb.hasAutoSave,
      'V0.6.0 pure topbar on WB with zero paper/archive noise', JSON.stringify(topbarWb));
    assertCheck(topbarWb.projW >= 120,
      'V0.6.0 topbar project-path roomy >= 120px on WB', JSON.stringify(topbarWb));
    await saveShot('v06-02-step1-wb-clean-topbar.png');

    // Check 960px and 1440px zero topbar overflow
    for (const vw of [960, 1440]) {
      await cdp.send('Emulation.setDeviceMetricsOverride', { width: vw, height: 900, deviceScaleFactor: 1, mobile: false });
      await sleep(80);
      const ov = await cdp.eval(`(() => { const tb = document.querySelector('.topbar'); return tb ? tb.scrollWidth - tb.clientWidth : 999; })()`);
      assertCheck(ov <= 1, `V0.6.0 topbar zero overflow at ${vw}px`, `overflow=${ov}`);
    }
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
    await sleep(100);

    // Verify mode isolation still works (WB -> Wound empty state does not carry over WB image)
    await cdp.eval(`document.querySelector('[data-quant-mode="wound"]')?.click()`);
    await sleep(200);
    const woundEmpty = await cdp.eval(`({ hasEmpty: !!document.querySelector('[data-mode-empty="wound"]'), hasImg: !!document.querySelector('#wb-image'), emptyText: document.querySelector('[data-mode-empty="wound"]')?.textContent || '' })`);
    assertCheck(woundEmpty.hasEmpty && !woundEmpty.hasImg && woundEmpty.emptyText.includes('不会自动沿用 WB 图像'),
      'V0.6.0 wound empty state isolates from WB image', JSON.stringify(woundEmpty));
    await cdp.eval(`document.querySelector('[data-quant-mode="wb"]')?.click()`);
    await sleep(120);

    // Shot 3: Step 2 Prism pure studio (zero paper binding UI, footer hides next, prev says 返回图像定量)
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 6000, 'prism sidebar search');
    await sleep(220);
    await cdp.eval(`(() => {
      const aItem = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(el => (el.dataset.arg || '').startsWith('analysis:'));
      aItem?.click();
    })()`);
    await sleep(260);
    await cdp.eval(`document.querySelector('[data-pcmd="insp"]')?.click()`);
    await sleep(80);
    const prismClean = await cdp.eval(`(() => {
      const bodyTxt = document.body.innerText || '';
      const nextBtn = document.querySelector('#btn-step-next');
      const prevBtn = document.querySelector('#btn-step-prev');
      const sumTable = [...document.querySelectorAll('.prism-result-card')].find(el => (el.textContent || '').includes('分析汇总'));
      return {
        hasForbidden: ['论文对照','文献与归档','设为论文来源','论文：尚未绑定','工作站草稿','下一步：论文对照'].some(w => bodyTxt.includes(w)),
        nextHidden: !!nextBtn?.hidden,
        prevText: prevBtn?.textContent || '',
        hasCnSummary: (sumTable?.textContent || '').includes('组 1 均值') && (sumTable?.textContent || '').includes('组间均值差'),
        hasRefreshAndApply: bodyTxt.includes('刷新结果') && bodyTxt.includes('应用参数并重算'),
        hasSearch: !!document.querySelector('#p-tree-search'),
      };
    })()`);
    assertCheck(!prismClean.hasForbidden && prismClean.nextHidden && prismClean.prevText.includes('返回图像定量') && prismClean.hasCnSummary && prismClean.hasRefreshAndApply && prismClean.hasSearch,
      'V0.6.0 pure Step 2 Prism has zero paper binding UI and clean Chinese summary', JSON.stringify(prismClean));
    await saveShot('v06-03-step2-prism-clean.png');

    // Shot 4: Right-side slide-out Cloud Sync & Backup drawer (open via topbar button, verify both cards, close via x & Escape)
    await cdp.eval(`document.querySelector('#cloud-badge')?.click()`);
    await waitFor(`!document.querySelector('#cloud-drawer-bg').hidden && (document.querySelector('#cloud-panel')?.textContent || '').includes('WebDAV 手动同步')`, 6000, 'cloud drawer open');
    await sleep(260);
    const cloudInfo = await cdp.eval(`(() => {
      const txt = document.querySelector('#cloud-panel')?.textContent || '';
      return { open: !document.querySelector('#cloud-drawer-bg').hidden, hasSys: txt.includes('系统云盘'), hasWebdav: txt.includes('WebDAV 手动同步'), hasCopyHint: txt.includes('复制后会完整保留本机原件作备份') };
    })()`);
    assertCheck(cloudInfo.open && cloudInfo.hasSys && cloudInfo.hasWebdav && cloudInfo.hasCopyHint,
      'V0.6.0 slide-out cloud drawer displays both System Cloud and WebDAV cards', JSON.stringify(cloudInfo));
    await saveShot('v06-04-cloud-sync-drawer.png');
    await cdp.eval(`document.querySelector('#btn-cloud-close')?.click()`);
    await sleep(100);
    assertCheck(await cdp.eval(`document.querySelector('#cloud-drawer-bg').hidden`), 'V0.6.0 cloud drawer closes via × button');
    await cdp.eval(`document.querySelector('#cloud-badge')?.click()`);
    await sleep(120);
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(100);
    assertCheck(await cdp.eval(`document.querySelector('#cloud-drawer-bg').hidden`), 'V0.6.0 cloud drawer closes via Escape');

    // ================= V0.6.1-PRISM-FIX P0/P1 & 7 Comparison Screenshots =================
    const rpcV61 = async (method, params = {}) => {
      const r = await callBridge(method, params);
      if (!r?.ok) throw new Error(method + ': ' + JSON.stringify(r?.error));
      return r.result;
    };
    await cdp.eval(`window.__edgeHook.state.stats = { result: { values: { pValue: 0.021311641128756727, method: 'ttest_welch' } } };`);
    const v61Col = (await rpcV61('prism.table.create', {
      kind: 'column', name: 'V061-ANOVA',
      groups: [{ name: 'Control' }, { name: 'Low Dose' }, { name: 'High Dose' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v61Col.tableId, mode: 'replace', hasHeaderRow: false,
      text: '1.0\t2.2\t5.1\n1.2\t2.5\t5.4\n0.9\t2.1\t4.9\n1.1\t2.4\t5.2',
    });
    const v61Anova = (await rpcV61('prism.analysis.run', {
      tableId: v61Col.tableId, test: 'one_way_anova',
      params: { alpha: 0.05, multipleComparison: 'tukey' },
    })).analysis;

    // Reload Prism scene via real UI click (WB -> Data) and verify zero bogus "操作失败" toast
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(120);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 6000, 'v061 prism reload');
    await sleep(180);

    // 1) v061-01-analysis-aligned.png
    await cdp.eval(`(() => {
      const btn = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(el => el.dataset.arg === 'analysis:${v61Anova.analysisId}');
      btn?.click();
    })()`);
    await waitFor(`(document.querySelector('#stage')?.innerText || '').includes('Tukey 校正')`, 5000, 'v061 analysis view');
    await sleep(220);
    const v61Ana = await cdp.eval(`(() => {
      const txt = document.body.innerText || '';
      const foot = document.querySelector('#foot-metric')?.textContent || '';
      const sumCard = [...document.querySelectorAll('.prism-result-card')].find(el => (el.textContent || '').includes('分析汇总'));
      const numTh = sumCard ? [...sumCard.querySelectorAll('thead th.num')].map(th => getComputedStyle(th).textAlign) : [];
      const numTd = sumCard ? [...sumCard.querySelectorAll('tbody td.num')].map(td => getComputedStyle(td).textAlign) : [];
      const betweenTr = sumCard ? [...sumCard.querySelectorAll('tbody tr')].find(tr => tr.textContent.includes('Between')) : null;
      const betweenRow = betweenTr?.textContent || '';
      const betweenCells = betweenTr ? [...betweenTr.querySelectorAll('td')].map(td => td.textContent.trim()) : [];
      const mcCard = [...document.querySelectorAll('.prism-result-card')].find(el => (el.textContent || '').includes('多重比较'));
      return {
        noUnverified: !txt.includes('待外部对拍'),
        noLegacyFold: !txt.includes('兼容旧视图'),
        footNoGhost: !foot.includes('0.0213') && (foot.includes('P =') || foot.includes('P <')),
        thRight: numTh.length >= 4 && numTh.every(x => x === 'right'),
        tdRight: numTd.length >= 4 && numTd.every(x => x === 'right'),
        betweenCells,
        hasEta: betweenRow.includes('组间（Between）') && betweenCells.length >= 7 && betweenCells[6] !== '—' && Number.isFinite(Number(betweenCells[6])) && Number(betweenCells[6]) > 0.9,
        hasCnMethod: (mcCard?.textContent || '').includes('Tukey 校正'),
      };
    })()`);
    assertCheck(v61Ana.noUnverified && v61Ana.noLegacyFold && v61Ana.footNoGhost && v61Ana.thRight && v61Ana.tdRight && v61Ana.hasEta && v61Ana.hasCnMethod,
      'V0.6.1 analysis table aligned + eta2 + Chinese method + no 待外部对拍 + no ghost footer P', JSON.stringify(v61Ana));
    await saveShot('v061-01-analysis-aligned.png');

    // 2a) v061-02a-beforeafter-visible.png
    const v61PairT = (await rpcV61('prism.table.create', {
      kind: 'column', name: 'V061-Paired',
      groups: [{ name: 'Before' }, { name: 'After' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v61PairT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '12.4\t18.9\n10.8\t17.2\n14.1\t20.5\n11.5\t19.0',
    });
    const v61PairG = (await rpcV61('prism.graph.render', {
      tableId: v61PairT.tableId, analysisId: null,
      style: { chartType: 'before_after', palette: 'sci_bw', title: '配对前后对比（Before / After）', yLabel: '指标值' },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 pair reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61PairG.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.prism-paper-canvas svg [data-role="pair-line"]')`, 5000, 'v061 pair svg');
    await sleep(220);
    const v61Pair = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const pts = [...(svg?.querySelectorAll('[data-role="point"]') || [])];
      const lines = [...(svg?.querySelectorAll('[data-role="pair-line"]') || [])];
      const foot = document.querySelector('#foot-metric')?.textContent || '';
      return {
        // Print groups alternate solid circles and open squares. Both must carry visible ink.
        ptVisible: pts.length === 8 && pts.slice(0,4).every(p => p.tagName==='circle' && p.getAttribute('fill')==='#000000') &&
          pts.slice(4).every(p => p.tagName==='rect' && p.getAttribute('fill')==='#FFFFFF' &&
            p.getAttribute('stroke')==='#333333' && Number(p.getAttribute('stroke-width'))>=1.4),
        lineNonWhite: lines.length >= 3 && lines.every(l => (l.getAttribute('stroke') || '').toUpperCase() !== '#FFFFFF'),
        footUnlinked: foot === '未关联统计分析' && !foot.includes('0.0213'),
      };
    })()`);
    assertCheck(v61Pair.ptVisible && v61Pair.lineNonWhite && v61Pair.footUnlinked,
      'V0.6.1 before_after points & pair lines visible + unlinked footer', JSON.stringify(v61Pair));
    await saveShot('v061-02a-beforeafter-visible.png');

    // 2b) v061-02b-xy-log-visible.png
    const v61XyT = (await rpcV61('prism.table.create', {
      kind: 'xy', name: 'V061-XY-Log',
      xColumn: { name: 'Conc' }, ySeries: [{ name: 'Drug A' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v61XyT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '0\t2.0\n1\t4.2\n10\t9.5\n100\t22.4',
    });
    const v61XyA = (await rpcV61('prism.analysis.run', {
      tableId: v61XyT.tableId, test: 'linear_regression', params: { forceOrigin: false },
    })).analysis;
    const v61XyG = (await rpcV61('prism.graph.render', {
      tableId: v61XyT.tableId, analysisId: v61XyA.analysisId,
      style: {
        chartType: 'xy_line_fit', palette: 'sci_bw', title: 'Drug A 剂量响应（对数坐标）',
        xLabel: '浓度 (nM)', yLabel: '相对活性',
        xAxis: { logScale: true }, yAxis: { scale: 'log10' },
      },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 xy reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61XyG.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.prism-paper-canvas svg [data-role="xy-line"]')`, 5000, 'v061 xy svg');
    await sleep(220);
    const v61Xy = await cdp.eval(`(() => {
      const svg = document.querySelector('.prism-paper-canvas svg');
      const ticks = [...(svg?.querySelectorAll('[data-role="x-tick"]') || [])].map(x => x.textContent.trim());
      const line = svg?.querySelector('[data-role="xy-line"]');
      const notice = document.querySelector('.ps4-graph-body-wrap > .ps4-notice-bar');
      return {
        ticks,
        lineNonWhite: !!line && (line.getAttribute('stroke') || '').toUpperCase() !== '#FFFFFF',
        hasNotice: !!notice && notice.textContent.includes('跳过') && notice.getBoundingClientRect().height >= 20,
      };
    })()`);
    assertCheck(v61Xy.ticks.join(',') === '1,10,100' && v61Xy.lineNonWhite && v61Xy.hasNotice,
      'V0.6.1 XY log axis integer powers + non-white line + visible notice', JSON.stringify(v61Xy));
    await saveShot('v061-02b-xy-log-visible.png');

    // 3) v061-03-broken-axis-notice.png
    const v61BrkT = (await rpcV61('prism.table.create', {
      kind: 'column', name: 'V061-Break',
      groups: [{ name: 'Baseline' }, { name: 'MidGap' }, { name: 'Peak' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v61BrkT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '1.2\t5.8\t12.4\n1.5\t6.2\t13.1\n1.1\t6.0\t12.8',
    });
    const v61BrkG = (await rpcV61('prism.graph.render', {
      tableId: v61BrkT.tableId, analysisId: null,
      style: {
        chartType: 'bar_only', palette: 'journal_control_white', title: 'Y 轴断轴区间告警演示',
        yLabel: '信号强度', yAxis: { breakEnabled: true, breakFrom: 4, breakTo: 9 },
      },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 brk reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61BrkG.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.prism-paper-canvas svg [data-role="bar-breaks"]')`, 5000, 'v061 brk svg');
    await sleep(220);
    const v61Brk = await cdp.eval(`(() => {
      const notice = document.querySelector('.ps4-graph-body-wrap > .ps4-notice-bar');
      const r = notice?.getBoundingClientRect();
      const svg = document.querySelector('.prism-paper-canvas svg');
      return {
        noticeText: notice?.textContent || '',
        unclipped: !!notice && !!r && r.height >= 20 && notice.scrollWidth <= notice.clientWidth + 2,
        clipCount: svg ? svg.querySelectorAll('clipPath rect').length : 0,
        hasSlash: !!svg?.querySelector('[data-role="bar-breaks"]'),
      };
    })()`);
    assertCheck(v61Brk.noticeText.includes('断轴区间') && v61Brk.unclipped && v61Brk.clipCount === 2 && v61Brk.hasSlash,
      'V0.6.1 broken axis notice visible & unclipped + clipPaths + slashes', JSON.stringify(v61Brk));
    await saveShot('v061-03-broken-axis-notice.png');

    // 4) v061-04-sci-above-bar-clean.png
    const v61SciG = (await rpcV61('prism.graph.render', {
      tableId: v61Col.tableId, analysisId: v61Anova.analysisId,
      style: {
        palette: 'sci_bw', chartType: 'bar_only', controlWhiteBar: true,
        barFillOpacity: 1.0, barBorderColor: '#000000', barStrokeWidth: 1.2,
        axisLineColor: '#000000', axisLineWidth: 2.5, tickLength: 8, tickBold: true,
        axisLabelBold: true, fontFamily: 'Times New Roman', titleVisible: false,
        yLabel: 'Relative Expression', sigLayout: 'above_bar',
        aspectPreset: 'compact_sci', legendPosition: 'top_right', legendSwatchShape: 'rect',
        errorBars: 'sd', errorBarColor: '#000000', errorBarWidth: 1.8, errorBarCapWidth: 16, errorBarDirection: 'up',
      },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 sci reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61SciG.graphId}'); el?.click(); })()`);
    await waitFor(`document.querySelectorAll('.prism-paper-canvas svg [data-role="sig-star"]').length === 2`, 5000, 'v061 sci stars');
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="sig"]')?.click()`);
    await sleep(220);
    const v61Sci = await cdp.eval(`({
      stars: document.querySelectorAll('.prism-paper-canvas svg [data-role="sig-star"]').length,
      hasScopeSelect: !!document.getElementById('p-s.sigAboveBarScope'),
      scopeVal: document.getElementById('p-s.sigAboveBarScope')?.value || '',
    })`);
    assertCheck(v61Sci.stars === 2 && v61Sci.hasScopeSelect && v61Sci.scopeVal === 'control_only',
      'V0.6.1 SCI above-bar defaults to control_only (2 stars for 3 groups)', JSON.stringify(v61Sci));
    await saveShot('v061-04-sci-above-bar-clean.png');

    // 5) v061-05-grouped-row-titles-brackets.png (rename rows 0h/6h/12h/24h + header seam + two-way brackets + toast placement)
    const v61GrpT = (await rpcV61('prism.table.create', { kind: 'grouped', name: 'V061-Grouped' })).table;
    await rpcV61('prism.table.paste', {
      tableId: v61GrpT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '1.0\t1.2\t2.5\t2.8\n1.3\t1.5\t3.8\t4.1\n1.6\t1.8\t5.1\t5.4\n1.9\t2.1\t6.3\t6.6',
    });
    for (const [ri, lbl] of [[2, '6h'], [3, '12h'], [4, '24h']]) {
      await rpcV61('prism.table.structure', { tableId: v61GrpT.tableId, op: 'rename_row', payload: { rowIndex: ri, label: lbl } });
    }
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 grp reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'table:${v61GrpT.tableId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('[data-prow-rename="1"]')`, 5000, 'v061 grp table');
    await sleep(160);
    const hdrGap = await cdp.eval(`(() => {
      const g = document.querySelector('.prism-group-row th')?.getBoundingClientRect();
      const s = document.querySelector('.prism-sub-row th')?.getBoundingClientRect();
      return g && s ? { gH: g.height, sH: s.height, gap: Math.abs(s.top - g.bottom) } : null;
    })()`);
    assertCheck(hdrGap && hdrGap.gap <= 0.6 && Math.abs(hdrGap.gH - 32) <= 0.6,
      'V0.6.1 grouped sticky header exact 32px zero seam', JSON.stringify(hdrGap));
    // Rename row 1 via real UI dblclick -> Enter!
    await cdp.eval(`document.querySelector('[data-prow-rename="1"]')?.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true }))`);
    await waitFor(`!!document.querySelector('#p-rename-input')`, 3000, 'row rename input');
    await cdp.eval(`(() => { const inp = document.querySelector('#p-rename-input'); inp.value = '0h'; inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })); })()`);
    await waitFor(`(document.querySelector('[data-prow-rename="1"]')?.textContent || '').includes('0h')`, 4000, 'row 1 renamed 0h');

    // Test Esc clears dataset.editing on table cell
    await cdp.eval(`(() => { const c0 = document.getElementById('pc-1:0'); c0.focus(); })()`);
    await sleep(80);
    const escInfo = await cdp.eval(`(() => {
      const c0 = document.getElementById('pc-1:0');
      c0.value = '999';
      c0.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      return { editingAttr: c0.dataset.editing, readOnly: c0.readOnly };
    })()`);
    assertCheck(escInfo.editingAttr === undefined && escInfo.readOnly === true,
      'V0.6.1 Esc clears dataset.editing and restores readonly', JSON.stringify(escInfo));

    // Verify Undo + Redo real Chinese action label on rename_row
    await cdp.eval(`document.getElementById('btn-undo')?.click()`);
    await sleep(220);
    const undoToast = await cdp.eval(`(() => {
      const tc = document.querySelector('.toasts');
      const r = tc?.getBoundingClientRect();
      const ft = document.querySelector('.bridge-bar')?.getBoundingClientRect();
      return { txt: tc?.innerText || '', bottom: r ? Math.round(r.bottom) : 999, left: r ? Math.round(r.left) : 999, footTop: ft ? Math.round(ft.top) : 900 };
    })()`);
    assertCheck(undoToast.txt.includes('已撤销行标题修改') && undoToast.bottom <= undoToast.footTop + 2 && undoToast.left <= 30,
      'V0.6.1 undo displays Chinese action label and toast avoids toolbar buttons', JSON.stringify(undoToast));
    await cdp.eval(`document.getElementById('btn-redo')?.click()`);
    await waitFor(`(document.querySelector('[data-prow-rename="1"]')?.textContent || '').includes('0h')`, 4000, 'row 1 redo 0h');

    const v61GrpA = (await rpcV61('prism.analysis.run', {
      tableId: v61GrpT.tableId, test: 'two_way_anova',
      params: { alpha: 0.05, comparisonScope: 'within_row', multipleComparison: 'bonferroni' },
    })).analysis;
    const v61GrpG = (await rpcV61('prism.graph.render', {
      tableId: v61GrpT.tableId, analysisId: v61GrpA.analysisId,
      style: { chartType: 'grouped_bar_scatter', palette: 'journal_control_white', title: '分组时间序列（0h–24h）与双因素显著性', yLabel: '表达量', legendPosition: 'top_right' },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 grp chart reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61GrpG.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.prism-paper-canvas svg [data-role="legend"]')`, 5000, 'v061 grp svg');
    await sleep(220);
    const v61GrpChk = await cdp.eval(`(() => {
      const leg = document.querySelector('.prism-paper-canvas svg [data-role="legend"]')?.textContent || '';
      const brk = document.querySelectorAll('.prism-paper-canvas svg [data-role="sig-brackets"] path, .prism-paper-canvas svg [data-role="sig-brackets"] line, .prism-paper-canvas svg [data-role="sig-brackets"] text').length;
      return { hasAllLabels: ['0h','6h','12h','24h'].every(x => leg.includes(x)), brk };
    })()`);
    assertCheck(v61GrpChk.hasAllLabels && v61GrpChk.brk > 0,
      'V0.6.1 grouped chart legend syncs 0h/6h/12h/24h and renders two-way brackets', JSON.stringify(v61GrpChk));
    await saveShot('v061-05-grouped-row-titles-brackets.png');

    // 6) v061-06-inspector-color-footer.png (red bar real swatch + right-click non-hijack + real P footer)
    const v61ColG = (await rpcV61('prism.graph.render', {
      tableId: v61Col.tableId, analysisId: v61Anova.analysisId,
      style: { chartType: 'bar_scatter', palette: 'journal_control_white', title: '柱色识别与页脚真实 P 值', yLabel: 'Relative Expression', controlWhiteBar: true },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v061 col chart reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61ColG.graphId}'); el?.click(); })()`);
    await waitFor(`document.querySelectorAll('.prism-paper-canvas svg [data-role="bar"]').length === 3`, 5000, 'v061 3 bars');
    await sleep(160);
    // Left-click 3rd bar (High Dose, red #B84231)
    await cdp.eval(`(() => {
      const bars = document.querySelectorAll('.prism-paper-canvas svg rect[data-role="bar"]');
      bars[2]?.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    })()`);
    await sleep(180);
    const v61Sw = await cdp.eval(`(() => {
      const sw = document.querySelector('[data-pcmd="pickRoleColor"][data-arg^="fill:"]');
      const banner = document.querySelector('.ps4-mode-banner')?.textContent || '';
      const foot = document.querySelector('#foot-metric')?.textContent || '';
      return {
        bg: sw ? getComputedStyle(sw).backgroundColor : '',
        banner,
        foot,
      };
    })()`);
    assertCheck(v61Sw.bg === 'rgb(184, 66, 49)' && v61Sw.banner.includes('High Dose') && (v61Sw.foot.includes('P =') || v61Sw.foot.includes('P <')) && !v61Sw.foot.includes('0.0213'),
      'V0.6.1 inspector fill swatch displays real red #B84231 and footer shows real P', JSON.stringify(v61Sw));
    // Right-click 2nd bar (Low Dose) must NOT hijack inspectorTarget/banner
    await cdp.eval(`(() => {
      const bars = document.querySelectorAll('.prism-paper-canvas svg rect[data-role="bar"]');
      bars[1]?.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 460, clientY: 320 }));
    })()`);
    await sleep(120);
    const v61Ctx = await cdp.eval(`({
      menuOpen: !!document.querySelector('#p-bar-ctx-menu'),
      hasExpandItem: (document.querySelector('#p-bar-ctx-menu')?.textContent || '').includes('展开完整样式'),
      bannerAfter: document.querySelector('.ps4-mode-banner')?.textContent || '',
    })`);
    assertCheck(v61Ctx.menuOpen && v61Ctx.hasExpandItem && v61Ctx.bannerAfter.includes('High Dose'),
      'V0.6.1 right-click bar opens context menu without hijacking inspector', JSON.stringify(v61Ctx));
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(100);
    await saveShot('v061-06-inspector-color-footer.png');

    // Verify strict PDF export refuses empty PDF (no fake success toast!)
    await cdp.eval(`(() => {
      const origPost = window.webkit.messageHandlers.labarchive.postMessage;
      window.__origPostForPdfTest = origPost;
      window.webkit.messageHandlers.labarchive.postMessage = m => {
        if (m.method === 'host.exportPdfFromSvg') {
          return Promise.resolve().then(() => window.__labReply(m.id, { ok: true, result: { pdfBase64: '' } }));
        }
        return origPost(m);
      };
    })()`);
    await cdp.eval(`document.getElementById('p-export-trigger')?.click()`);
    await waitFor(`!!document.querySelector('[data-pexport-cmd="exportPdf"]')`, 3000, 'pdf export menu item');
    await cdp.eval(`document.querySelector('[data-pexport-cmd="exportPdf"]')?.click()`);
    await sleep(260);
    const pdfErr = await cdp.eval(`({ err: document.querySelector('.error-line')?.textContent || '', toast: document.querySelector('.toasts')?.innerText || '' })`);
    await cdp.eval(`if (window.__origPostForPdfTest) { window.webkit.messageHandlers.labarchive.postMessage = window.__origPostForPdfTest; delete window.__origPostForPdfTest; }`);
    assertCheck((pdfErr.err.includes('矢量 PDF 生成失败') || pdfErr.toast.includes('矢量 PDF 生成失败')) && !pdfErr.toast.includes('已导出矢量 PDF'),
      'V0.6.1 strict PDF export rejects empty payload loudly', JSON.stringify(pdfErr));

    // Shot 1: Pure welcome screen (zero project, zero paper/archive copy, cloud button hidden)
    await cdp.eval(`window.__edgeHook.acceptProject(null)`);
    await sleep(180);
    const wel = await cdp.eval(`(() => {
      const txt = document.body.innerText || '';
      return {
        hasOpen: !!document.querySelector('#welcome-open'),
        hasDemo: !!document.querySelector('#welcome-demo'),
        cloudHidden: !!document.querySelector('#cloud-badge')?.hidden,
        hasPureTagline: txt.includes('纯粹的科研图像定量与统计作图工具'),
        hasForbidden: ['论文动态对照','三步安全归档','第 4 步','工作站草稿'].some(w => txt.includes(w)),
        hasIcon: !!document.querySelector('.brand-icon-img.is-welcome'),
      };
    })()`);
    assertCheck(wel.hasOpen && wel.hasDemo && wel.cloudHidden && wel.hasPureTagline && !wel.hasForbidden && wel.hasIcon,
      'V0.6.0 pure welcome screen', JSON.stringify(wel));
    await saveShot('v06-01-welcome-pure.png');

    // ================= V0.6.2-PRISM-SCI-UPGRADE (0.6.2 Build 41): 6 Synthetic Screenshots & UI Checks =================
    await cdp.eval(`window.__edgeHook.acceptProject(${JSON.stringify(created.result)})`);
    await waitFor(`!!document.querySelector('[data-scene-go="data"]')`, 5000, 'v062 reopen proj');
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 6000, 'v062 prism ready');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
    await sleep(160);

    // Clear stale toasts from earlier test steps before capturing V0.6.2 screenshots
    await cdp.eval(`document.querySelectorAll('.toasts .toast').forEach(el => el.remove())`);
    // 1) v062-01-contingency-fisher.png (2x2 contingency + Fisher exact + OR + Cramér's V + notice + stackedPercent bar)
    const v62Cnt = (await rpcV61('prism.table.create', {
      kind: 'contingency', name: 'V062-阳性率',
      rowLabels: ['处理组', '对照组'],
      groups: [{ name: '阳性' }, { name: '阴性' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v62Cnt.tableId, mode: 'replace', hasHeaderRow: false,
      text: '1\t8\n6\t2',
    });
    const v62CntA = (await rpcV61('prism.analysis.run', {
      tableId: v62Cnt.tableId, test: 'contingency_test',
      params: { method: 'auto', alternative: 'two-sided', yates: false },
    })).analysis;
    const v62CntG = (await rpcV61('prism.graph.render', {
      tableId: v62Cnt.tableId, analysisId: v62CntA.analysisId,
      style: { chartType: 'contingency_bar', stackedPercent: true, title: '处理组 vs 对照组阳性率 (%)', yLabel: '占比 (%)' },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v062 cnt reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'analysis:${v62CntA.analysisId}'); el?.click(); })()`);
    await waitFor(`(document.querySelector('#stage')?.innerText || '').includes('Fisher')`, 5000, 'v062 cnt analysis');
    await sleep(200);
    const v62CntChk = await cdp.eval(`(() => {
      const txt = document.querySelector('#stage')?.innerText || '';
      const hasAlt = !!document.querySelector('.ps62-alt-seg');
      return {
        hasFisher: txt.includes('Fisher'),
        hasOR: txt.includes('OR'),
        hasCramer: txt.includes('Cramér') || txt.includes('Cramer'),
        hasNotice: txt.includes('期望频数') || txt.includes('Fisher'),
        hasAlt,
      };
    })()`);
    assertCheck(v62CntChk.hasFisher && v62CntChk.hasOR && v62CntChk.hasCramer && v62CntChk.hasNotice && v62CntChk.hasAlt,
      'V0.6.2 contingency analysis displays Fisher, OR, Cramer V, notice & alternative control', JSON.stringify(v62CntChk));
    await saveShot('v062-01-contingency-fisher.png');
    // Verify contingency stacked percent SVG renders 4 stacked bars cleanly
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v62CntG.graphId}'); el?.click(); })()`);
    await waitFor(`document.querySelectorAll('.prism-paper-canvas svg [data-role="bar"]').length === 4`, 5000, 'v062 cnt graph');
    const v62CntGChk = await cdp.eval(`({ bars: document.querySelectorAll('.prism-paper-canvas svg [data-role="bar"]').length, hasSum: !!document.querySelector('.prism-paper-canvas svg [data-role="test-summary"]') })`);
    assertCheck(v62CntGChk.bars === 4 && v62CntGChk.hasSum, 'V0.6.2 contingency stacked 100% bar SVG renders 4 bars + P summary', JSON.stringify(v62CntGChk));

    // 2) v062-02-assumptions-welch.png (3-group unequal variance + Welch ANOVA + Shapiro-Wilk/Levene health card)
    const v62WT = (await rpcV61('prism.table.create', {
      kind: 'column', name: 'V062-Welch',
      groups: [{ name: '对照组' }, { name: '低剂量' }, { name: '高剂量' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v62WT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '1.0\t5.0\t18.0\n1.2\t12.0\t22.0\n0.9\t9.0\t35.0\n1.1\t18.0\t12.0\n1.3\t26.0\t44.0\n1.0\t7.0\t29.0',
    });
    const v62WA = (await rpcV61('prism.analysis.run', {
      tableId: v62WT.tableId, test: 'welch_anova',
      params: { alpha: 0.05, multipleComparison: 'holm' },
    })).analysis;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v062 welch reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'analysis:${v62WA.analysisId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.ps62-assump-card')`, 5000, 'v062 assumptions card');
    await sleep(200);
    const v62WChk = await cdp.eval(`(() => {
      const card = document.querySelector('.ps62-assump-card');
      const txt = card?.innerText || '';
      const chips = card ? card.querySelectorAll('.ps62-assump-chip').length : 0;
      return { txt, chips, hasWelch: (document.querySelector('#stage')?.innerText || '').includes('Welch') };
    })()`);
    assertCheck(v62WChk.chips >= 4 && v62WChk.txt.includes('Shapiro-Wilk') && v62WChk.txt.includes('Levene') && v62WChk.hasWelch,
      'V0.6.2 Welch ANOVA shows assumptions health card (Shapiro-Wilk chips + Levene + recommendation)', JSON.stringify(v62WChk));
    await saveShot('v062-02-assumptions-welch.png');

    // 3) v062-03-4pl-ciband.png (18-point synthetic dose curve + 4PL CI band + IC50/R2 summary)
    const v62DoseT = (await rpcV61('prism.table.create', {
      kind: 'xy', name: 'V062-4PL曲线',
      xColumn: { name: '剂量 (nM)' }, ySeries: [{ name: '抑制率 (%)' }],
    })).table;
    const doseRows = [];
    for (let i = 0; i < 18; i++) {
      const x = 0.02 * Math.pow(500 / 0.02, i / 17);
      const y = 2 + 9 / (1 + Math.pow(5 / x, 1.3)) + 0.36 * Math.sin(i);
      doseRows.push(x.toFixed(5) + '\t' + y.toFixed(4));
    }
    await rpcV61('prism.table.paste', {
      tableId: v62DoseT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '0\t2.0\n' + doseRows.join('\n'),
    });
    const v62DoseA = (await rpcV61('prism.analysis.run', {
      tableId: v62DoseT.tableId, test: 'four_pl',
      params: { constraints: { bottomMin: 1, bottomMax: 3, topMin: 10, topMax: 12, hillMin: 0.2, hillMax: 2.5 } },
    })).analysis;
    const v62DoseG = (await rpcV61('prism.graph.render', {
      tableId: v62DoseT.tableId, analysisId: v62DoseA.analysisId,
      style: { chartType: 'xy_line_fit', title: '4PL 剂量响应曲线（含 95% 置信带）', xLabel: '剂量 (nM)', yLabel: '相对响应', xAxis: { logScale: true }, showCiBand: true, showFitSummary: true, legendPosition: 'top_right' },
    })).graph;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v062 4pl reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v62DoseG.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.prism-paper-canvas svg [data-role="ci-band"]')`, 5000, 'v062 4pl svg');
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="overview"]')?.click()`);
    await sleep(220);
    const v62DoseChk = await cdp.eval(`({
      hasBand: !!document.querySelector('.prism-paper-canvas svg [data-role="ci-band"]'),
      summaryTxt: document.querySelector('.prism-paper-canvas svg [data-role="fit-summary"]')?.textContent || '',
      hasBandToggle: !!document.getElementById('p-s.showCiBand'),
      hasFitToggle: !!document.getElementById('p-s.showFitSummary'),
    })`);
    assertCheck(v62DoseChk.hasBand && v62DoseChk.summaryTxt.includes('IC50') && v62DoseChk.hasBandToggle && v62DoseChk.hasFitToggle,
      'V0.6.2 4PL chart renders 95% CI band, IC50 summary & inspector toggles', JSON.stringify(v62DoseChk));
    await saveShot('v062-03-4pl-ciband.png');

    // 4) v062-04-mean-sd-n-table.png (Mean+SD+N summary entry + drag reorder column headers + undo)
    const v62SumT = (await rpcV61('prism.table.create', {
      kind: 'column', entryFormat: 'mean_sd_n', name: 'V062-汇总直录',
      groups: [{ name: '对照组' }, { name: '低剂量' }, { name: '高剂量' }],
    })).table;
    await rpcV61('prism.table.paste', {
      tableId: v62SumT.tableId, mode: 'replace', hasHeaderRow: false,
      text: '1.00\t2.35\t4.82\n0.14\t0.28\t0.41\n6\t6\t5',
    });
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v062 sum reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'table:${v62SumT.tableId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.ps62-table-badge')`, 5000, 'v062 sum table');
    await sleep(200);
    const v62SumChk = await cdp.eval(`(() => {
      const badge = document.querySelector('.ps62-table-badge')?.textContent || '';
      const rowLabels = [...document.querySelectorAll('.prism-rn .pux-rn-num')].map(el => el.textContent.trim());
      const draggables = document.querySelectorAll('[data-pcol-drag]').length;
      const canAddRow = !!document.querySelector('[data-pcmd="rows"]');
      return { badge, rowLabels, draggables, canAddRow };
    })()`);
    assertCheck(v62SumChk.badge.includes('Mean + SD + N') && v62SumChk.rowLabels.length === 3 &&
      v62SumChk.rowLabels[0].includes('均值') && v62SumChk.rowLabels[1].includes('标准差') && v62SumChk.rowLabels[2].includes('样本量') &&
      v62SumChk.draggables === 3 && !v62SumChk.canAddRow,
      'V0.6.2 mean_sd_n locks 3 rows (Mean/SD/N), shows badge, enables draggable column headers', JSON.stringify(v62SumChk));
    // Real pointer drag reorder col 0 -> col 2, verify order changed, then undo back!
    const dragPts = await cdp.eval(`(() => {
      const hs = [...document.querySelectorAll('[data-pcol-drag]')];
      const a = hs[0].getBoundingClientRect(), b = hs[2].getBoundingClientRect();
      return { x0: a.left + a.width / 2, y0: a.top + a.height / 2, x1: b.right - 6, y1: b.top + b.height / 2 };
    })()`);
    await cdp.drag(dragPts.x0, dragPts.y0, dragPts.x1, dragPts.y1, 8);
    await waitFor(`([...document.querySelectorAll('[data-pcol-drag]')].map(e => e.textContent.trim())[2] || '').includes('对照组')`, 4000, 'v062 col reordered');
    await cdp.eval(`document.getElementById('btn-undo')?.click()`);
    await waitFor(`([...document.querySelectorAll('[data-pcol-drag]')].map(e => e.textContent.trim())[0] || '').includes('对照组')`, 4000, 'v062 col reorder undo');
    await sleep(160);
    await saveShot('v062-04-mean-sd-n-table.png');

    // 5) v062-05-inspector-compact-1280.png (1280x800, ALL 4 tabs scrollHeight/clientHeight <= 1.8, zero truncation on palette/scope)
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${v61SciG.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.ps62-insp-tabs')`, 5000, 'v062 insp tabs');
    await sleep(180);
    const tabRatios = {};
    for (const tab of ['overview', 'series', 'axes', 'sig']) {
      await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="${tab}"]')?.click()`);
      await sleep(120);
      tabRatios[tab] = await cdp.eval(`(() => {
        const insp = document.getElementById('p-insp');
        const ratio = insp && insp.clientHeight > 0 ? Number((insp.scrollHeight / insp.clientHeight).toFixed(2)) : 99;
        const palSci = [...document.querySelectorAll('.ps62-pal-label')].find(e => e.textContent.includes('SCI'));
        const sciTrunc = palSci ? palSci.scrollWidth > palSci.clientWidth + 2 : false;
        const scopeBtns = [...document.querySelectorAll('.ps62-scope-seg button')];
        const scopeTrunc = scopeBtns.some(b => b.scrollWidth > b.clientWidth + 2);
        return { ratio, sh: insp?.scrollHeight || 0, ch: insp?.clientHeight || 0, sciTrunc, scopeTrunc };
      })()`);
    }
    await cdp.eval(`document.querySelector('[data-pcmd="inspTab"][data-arg="overview"]')?.click()`);
    await sleep(180);
    assertCheck(Object.values(tabRatios).every(x => x.ratio <= 1.8 && !x.sciTrunc && !x.scopeTrunc),
      'V0.6.2 right inspector compact (<=1.8x) on all 4 tabs at 1280x800 with zero ellipsis', JSON.stringify(tabRatios));
    await saveShot('v062-05-inspector-compact-1280.png');

    // 6) v062-06-layout-equalize-preview.png (above-the-fold live SVG preview + Equalize toggle + fontFamily + disambiguated slots)
    const v62GShort = (await rpcV61('prism.graph.render', {
      tableId: v61Col.tableId, analysisId: v61Anova.analysisId,
      style: { chartType: 'bar_scatter', title: '同题演示图', plotHeight: 220, yLabel: '短高图' },
    })).graph;
    const v62GTall = (await rpcV61('prism.graph.render', {
      tableId: v61Col.tableId, analysisId: v61Anova.analysisId,
      style: { chartType: 'bar_scatter', title: '同题演示图', plotHeight: 420, plotWidth: 520, yLabel: '高宽图' },
    })).graph;
    const v62Fig = (await rpcV61('prism.figure.create', {
      preset: '1x2',
      slots: [{ slotId: 'A', graphId: v62GShort.graphId }, { slotId: 'B', graphId: v62GTall.graphId }],
      labelStyle: { position: 'bottom-right', inset: 0 },
    })).figure;
    await cdp.eval(`document.querySelector('[data-scene-go="wb"]')?.click()`);
    await sleep(80);
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 5000, 'v062 fig reload');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'figure:${v62Fig.figureId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.ps62-fig-preview svg')`, 5000, 'v062 fig svg');
    await sleep(220);
    const v62FigChk = await cdp.eval(`(() => {
      const pv = document.querySelector('.ps62-fig-preview svg')?.getBoundingClientRect();
      const eq = document.getElementById('p-f.equalizeScale');
      const ff = document.getElementById('p-f.fontFamily');
      const opts = [...document.querySelectorAll('[data-pfield="slot.A"] option')].map(o => o.textContent);
      return {
        top: pv ? Math.round(pv.top) : 999,
        w: pv ? Math.round(pv.width) : 0,
        eqChecked: !!eq?.checked,
        hasFontSel: !!ff,
        uniqueOpts: new Set(opts).size === opts.length && opts.length >= 4,
        disambiguated: opts.some(t => t.includes('(2)') || t.includes('（V061-ANOVA）')),
      };
    })()`);
    assertCheck(v62FigChk.top < 360 && v62FigChk.w >= 300 && v62FigChk.eqChecked && v62FigChk.hasFontSel && v62FigChk.uniqueOpts && v62FigChk.disambiguated,
      'V0.6.2 figure preview above the fold with Equalize checked, fontFamily selector & disambiguated titles', JSON.stringify(v62FigChk));
    await saveShot('v062-06-layout-equalize-preview.png');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1360, height: 960, deviceScaleFactor: 1, mobile: false });

    // 9. Zero exceptions / console errors / RPC errors across all Edge sessions!
    const totalExceptions = [...allExceptions, ...(cdp?.exceptions || [])];
    const totalConsoleErrors = [...allConsoleErrors, ...(cdp?.consoleErrors || [])];
    assertCheck(totalExceptions.length === 0, 'edge zero uncaught exceptions', JSON.stringify(totalExceptions));
    assertCheck(totalConsoleErrors.length === 0, 'edge zero console errors', JSON.stringify(totalConsoleErrors));
    assertCheck(bridgeErrors.length === 0, 'edge zero bridge RPC errors', JSON.stringify(bridgeErrors));

    return { pass: true, browser: 'Microsoft Edge headless=new', checks, alignment, peakMs, zoom4, delLat, delRpcs, clrLat, clrRpcs, rotImmediate, rotFinal, expOpen, vecRes, bmpRes, pCtxOpen };
  } finally {
    await closeEdgeSession();
    try { server.closeAllConnections?.(); server.close(); } catch (_) {}
    try { await callBridge('runtime.close'); } catch (_) {}
    try { bridge.stdin.end(); } catch (_) {}
    await Promise.race([bridgeExit, sleep(2000)]);
    removeDirSafe(tmp);
  }
}

if (require.main === module) {
  runEdgeVerify(process.argv[2] || DEFAULT_APP)
    .then(out => { console.log(JSON.stringify(out)); process.exit(0); })
    .catch(err => { console.error(err.stack || String(err)); process.exit(1); });
}

module.exports = { runEdgeVerify };
