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

function makeWbStripPng(w = 800, h = 220, equal = false) {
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
    fs.writeFileSync(path.join(rootDir, 'images/align.png'), makeWbStripPng(800,600,true));
    created.result.files.push({ path: 'images/align.png', extension: '.png', bytes: 100 });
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
    const peakMs = {switch:performance.now()-switchStart};
    assertCheck(peakMs.switch<100 && await cdp.eval(`['${curve}','${card}'].every(s=>document.querySelector(s)?.offsetHeight>0 || document.querySelector(s)?.getBoundingClientRect().height>0)`),'edge visible peak editors <100ms',JSON.stringify(peakMs));
    assertCheck(await cdp.eval('window.__edgeHook.state.userPresets.wbAutoCrop===true && !document.querySelector(".wb-nb-topbar #nb-auto-crop-toggle") && document.querySelector(".wb-nb-drawer #nb-auto-crop-toggle").checked'), 'edge default auto-crop in drawer');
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
      await cdp.eval(`(() => { const el=document.querySelector('[data-nb-opt$="|${key}"]'); el.value='${value}'; el.dispatchEvent(new Event('change',{bubbles:true})); })()`);
      await until(()=>cdp.eval(strip+'.profile.'+key+'==='+JSON.stringify(value)),key);
      assertCheck(JSON.stringify(await lines())===JSON.stringify(manual),'edge preserves manual line '+key);
    }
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
    assertCheck(g.canvas>1000 && g.width>300 && g.width<600 && g.overlay.every(d=>Math.abs(d)<=1),'peak overlay pixels',JSON.stringify(g));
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
      const c = document.querySelector('.wb-nb-strip-canvas[data-nb-canvas="blot-1-internal-1"]');
      c.scrollIntoView({ block: 'center' });
      const r = c.getBoundingClientRect();
      return { x: r.left + r.width * 0.9, y: r.top + r.height * 0.2 };
    })()`);
    await cdp.clickAt(peakBlankDraw.x, peakBlankDraw.y, 'right');
    await sleep(60);
    await cdp.eval(`document.querySelector('[data-nb-ctx="peak-redraw"]').click()`);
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
      const c = document.querySelector('.wb-nb-strip-canvas[data-nb-canvas="blot-1-internal-1"]');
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

    // 9. Zero exceptions / console errors / RPC errors!
    assertCheck(cdp.exceptions.length === 0, 'edge zero uncaught exceptions', JSON.stringify(cdp.exceptions));
    assertCheck(cdp.consoleErrors.length === 0, 'edge zero console errors', JSON.stringify(cdp.consoleErrors));
    assertCheck(bridgeErrors.length === 0, 'edge zero bridge RPC errors', JSON.stringify(bridgeErrors));

    return { pass: true, browser: 'Microsoft Edge headless=new', checks, alignment, peakMs, zoom4, delLat, delRpcs, clrLat, clrRpcs, rotImmediate, rotFinal, expOpen, vecRes, bmpRes, pCtxOpen };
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
