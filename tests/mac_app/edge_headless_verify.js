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

function makeWbStripPng(w = 800, h = 220) {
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
          v -= Math.round((110 + i * 12) * (1 - dx / 40) * (1 - dy / 26));
        }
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
  }
  async connect() {
    await new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener('open', resolve, { once: true });
      ws.addEventListener('error', reject, { once: true });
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
  send(method, params = {}) {
    const id = ++this.seq;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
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

async function runEdgeVerify(appPath = DEFAULT_APP) {
  if (!fs.existsSync(EDGE_PATH)) throw new Error('Microsoft Edge not found at ' + EDGE_PATH);
  const resources = path.join(appPath, 'Contents/Resources');
  const webRoot = path.join(resources, 'Web');
  const ij = path.join(resources, 'ImageJ');
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'mac12c-edge-'));
  const edgeProfile = path.join(tmp, 'edge-profile');
  fs.mkdirSync(edgeProfile, { recursive: true });

  const env = {
    ...process.env, TMPDIR: tmp, PYTHONDONTWRITEBYTECODE: '1',
    LABARCHIVE_USER_PRESETS_PATH: path.join(tmp, 'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA: path.join(ij, 'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR: path.join(ij, 'ij-1.54p.jar'),
    PYTHONPATH: path.join(resources, 'AppRuntime'),
  };
  const bridge = spawn('/usr/bin/python3', [path.join(resources, 'AppRuntime/runtime/mac_bridge.py')], { env });
  let rpcBuf = '';
  const rpcPending = new Map();
  let rpcSeq = 10;
  const bridgeErrors = [];
  const rpcTimings = [];
  const bridgeExit = new Promise(resolve => bridge.on('exit', resolve));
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
window.__MAC_APP_TEST_HOOK__ = h => { window.__edgeHook = h; };
window.webkit = {
  messageHandlers: {
    labarchive: {
      postMessage(msg) {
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
  const checks = [];
  const assertCheck = (ok, label, detail = '') => {
    if (!ok) throw new Error(`EDGE_FAIL: ${label}${detail ? ' -> ' + detail : ''}`);
    checks.push(label);
  };

  try {
    const created = await callBridge('project.create_demo', { parent: tmp });
    if (!created.ok) throw new Error('project.create_demo failed');
    const rootDir = created.result.projectPath;
    fs.writeFileSync(path.join(rootDir, 'images/edge_wb.png'), makeWbStripPng(800, 220));
    created.result.files.push({ path: 'images/edge_wb.png', extension: '.png', bytes: 100 });

    edge = spawn(EDGE_PATH, [
      '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
      '--disable-extensions', '--window-size=1360,960', '--remote-debugging-port=0',
      '--user-data-dir=' + edgeProfile, 'about:blank',
    ], { stdio: ['ignore', 'pipe', 'pipe'] });
    const edgeExit = new Promise(resolve => edge.on('exit', resolve));

    const wsBrowser = await new Promise((resolve, reject) => {
      let errText = '';
      const timer = setTimeout(() => reject(new Error('Edge CDP startup timeout: ' + errText)), 15000);
      edge.stderr.on('data', d => {
        const s = d.toString(); errText += s;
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
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1360, height: 960, deviceScaleFactor: 1, mobile: false });

    const loadedP = new Promise(resolve => {
      const handler = ev => {
        const m = JSON.parse(String(ev.data));
        if (m.method === 'Page.loadEventFired') { cdp.ws.removeEventListener('message', handler); resolve(); }
      };
      cdp.ws.addEventListener('message', handler);
    });
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/app.html` });
    await loadedP;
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
    await cdp.clickAt(ppBtn.x, ppBtn.y, 'left');
    await cdp.eval(`(async () => { const s = window.__edgeHook.ensureNotebook().blots[0].strips[0]; for (let i=0;i<60&&s.quantMethod!=='profile_peak';i++) await new Promise(r=>setTimeout(r,20)); })()`);
    const qmAfter1 = await cdp.eval(`window.__edgeHook.ensureNotebook().blots[0].strips[0].quantMethod`);
    assertCheck(qmAfter1 === 'profile_peak', 'edge submenu switches to profile_peak');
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
    await cdp.clickAt(drawerPos.x, drawerPos.y);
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
      await h.nbOpenStripImage('blot-1-target-1', 'images/edge_wb.png', { initialEmpty: false });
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

    // 9. Zero exceptions / console errors / RPC errors!
    assertCheck(cdp.exceptions.length === 0, 'edge zero uncaught exceptions', JSON.stringify(cdp.exceptions));
    assertCheck(cdp.consoleErrors.length === 0, 'edge zero console errors', JSON.stringify(cdp.consoleErrors));
    assertCheck(bridgeErrors.length === 0, 'edge zero bridge RPC errors', JSON.stringify(bridgeErrors));

    return { pass: true, browser: 'Microsoft Edge headless=new', checks, zoom4, delLat, delRpcs, clrLat, clrRpcs, rotImmediate, rotFinal, expOpen, vecRes, bmpRes, pCtxOpen };
  } finally {
    try { cdp?.close(); } catch (_) {}
    if (edge && edge.exitCode === null) {
      edge.kill('SIGTERM');
      await Promise.race([new Promise(r => edge.once('exit', r)), sleep(2000)]);
      if (edge.exitCode === null) edge.kill('SIGKILL');
    }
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
