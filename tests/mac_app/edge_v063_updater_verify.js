#!/usr/bin/env node
/**
 * Isolated headless Edge verification for V0.6.3-GITHUB-AUTO-UPDATE (0.6.3 build 42).
 * Runs in a fresh Edge browser context (zero external network, zero real WB images,
 * zero system clipboard, isolated LABARCHIVE_UPDATER_PREFS_PATH in tmp).
 */
'use strict';
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const EDGE_PATH = '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge';
const DEFAULT_APP = path.resolve(__dirname, '../../构建/mac-app/实验档案工作站.app');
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
  }
  async connect() {
    await new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener('open', resolve, { once: true });
      ws.addEventListener('error', reject, { once: true });
      ws.addEventListener('close', () => {
        for (const [id, p] of this.pending.entries()) {
          this.pending.delete(id);
          p.reject(new Error('CDP WebSocket closed while awaiting command ' + id));
        }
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
  send(method, params = {}, timeoutMs = 20000) {
    const id = ++this.seq;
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

async function runUpdaterVerify(appPath = DEFAULT_APP) {
  if (!fs.existsSync(EDGE_PATH)) throw new Error('Microsoft Edge not found at ' + EDGE_PATH);
  const resources = path.join(appPath, 'Contents/Resources');
  const webRoot = path.join(resources, 'Web');
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'v063-upd-edge-'));
  const edgeProfile = path.join(tmp, 'edge-profile');
  fs.mkdirSync(edgeProfile, { recursive: true });
  const env = {
    ...process.env, TMPDIR: tmp, PYTHONDONTWRITEBYTECODE: '1',
    LABARCHIVE_USER_PRESETS_PATH: path.join(tmp, 'user_presets.json'),
    LABARCHIVE_UPDATER_PREFS_PATH: path.join(tmp, 'updater_prefs.json'),
    PYTHONPATH: path.join(resources, 'AppRuntime'),
  };
  const bridge = spawn('/usr/bin/python3', [path.join(resources, 'AppRuntime/runtime/mac_bridge.py')], { env });
  let rpcBuf = '', rpcSeq = 10;
  const rpcPending = new Map(), bridgeErrors = [];
  const bridgeExit = new Promise(r => bridge.on('exit', r));
  bridge.stdout.on('data', chunk => {
    rpcBuf += chunk.toString();
    let idx;
    while ((idx = rpcBuf.indexOf('\n')) >= 0) {
      const line = rpcBuf.slice(0, idx); rpcBuf = rpcBuf.slice(idx + 1);
      if (!line.trim()) continue;
      let msg; try { msg = JSON.parse(line); } catch (_) { continue; }
      if (msg.error) bridgeErrors.push(msg.error);
      const fn = rpcPending.get(msg.id);
      if (fn) { rpcPending.delete(msg.id); fn(msg); }
    }
  });
  const callBridge = (method, params = {}) => new Promise(resolve => {
    const id = ++rpcSeq;
    rpcPending.set(id, resolve);
    bridge.stdin.write(JSON.stringify({ id, method, params }) + '\n');
  });

  const bridgeShim = `<script>
window.__edgeHook = null;
window.__MAC_APP_TEST_HOOK__ = h => { window.__edgeHook = h; };
window.__updMode = 'offline';
window.__updXssBody = false;
window.__updCancelled = false;
window.__updOpenUrl = '';
window.__updXss = 0;
window.__updDownloadReply = null;
window.webkit = { messageHandlers: { labarchive: { postMessage(msg) {
  if (msg.method === 'host.updaterCheck') {
    if (window.__updMode === 'offline') {
      return Promise.resolve().then(() => window.__labReply?.(msg.id, { ok: false, error: { code: 'offline', message: 'Network unreachable' } }));
    }
    const rel = {
      tag_name: 'v0.7.0',
      body: window.__updXssBody
        ? '## 重点更新\\n- 安全测试\\n<scr' + 'ipt>window.__updXss = 1;</scr' + 'ipt>\\n<img src=x onerror="window.__updXss=2">'
        : '## 本次重点更新\\n- 新增批量条带对齐辅助线，多胶对比更省心\\n- 优化高清图导出与 AI / PPT 剪贴板粘贴稳定性\\n- 升级统计体检卡片与多图拼版等比例缩放\\n\\n## 兼容性说明\\n- 完全兼容既有项目文件与历史测量记录',
      assets: [
        { name: 'LabArchive-Workstation-macOS.zip', size: 128 * 1024 * 1024, browser_download_url: 'https://github.com/fengtong2001-ui/LabArchive-Workstation/releases/download/v0.7.0/LabArchive-Workstation-macOS.zip' },
        { name: 'SHA256SUMS.txt', size: 120, browser_download_url: 'https://github.com/fengtong2001-ui/LabArchive-Workstation/releases/download/v0.7.0/SHA256SUMS.txt' },
      ],
    };
    return Promise.resolve().then(() => window.__labReply?.(msg.id, { ok: true, result: { release: rel } }));
  }
  if (msg.method === 'host.updaterDownload') {
    window.__updDownloadReply = msg.id;
    return;
  }
  if (msg.method === 'host.updaterCancel') {
    window.__updCancelled = true;
    if (window.__updDownloadReply != null) {
      const rid = window.__updDownloadReply; window.__updDownloadReply = null;
      window.__labReply?.(rid, { ok: false, error: { code: 'cancelled', message: 'cancelled' } });
    }
    return Promise.resolve().then(() => window.__labReply?.(msg.id, { ok: true, result: { cancelled: true } }));
  }
  if (msg.method === 'host.openReleasePage') {
    window.__updOpenUrl = msg.params?.url || '';
    return Promise.resolve().then(() => window.__labReply?.(msg.id, { ok: true, result: { opened: true } }));
  }
  if (msg.method && msg.method.startsWith('host.')) {
    if (msg.id) window.__labReply?.(msg.id, { ok: true, result: {} });
    return;
  }
  fetch('/rpc', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ method: msg.method, params: msg.params || {} }) })
    .then(r => r.json())
    .then(res => window.__labReply?.(msg.id, res))
    .catch(err => window.__labReply?.(msg.id, { ok: false, error: { message: String(err) } }));
} } } };
</script>`;

  const server = http.createServer(async (req, res) => {
    if (req.method === 'POST' && req.url === '/rpc') {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      const body = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
      const reply = await callBridge(body.method, body.params || {});
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify(reply));
      return;
    }
    const cleanUrl = (req.url || '/').split('?')[0];
    const relPath = cleanUrl === '/' ? 'app.html' : cleanUrl.replace(/^\/+/, '');
    const full = path.join(webRoot, relPath);
    if (!full.startsWith(webRoot) || !fs.existsSync(full) || fs.statSync(full).isDirectory()) {
      res.writeHead(404); res.end('Not found'); return;
    }
    const ext = path.extname(full);
    let content = fs.readFileSync(full);
    if (relPath === 'app.html') content = Buffer.from(content.toString('utf8').replace('<script src="prism.js">', bridgeShim + '\n<script src="prism.js">'), 'utf8');
    res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
    res.end(content);
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;

  let edge = null, cdp = null;
  const checks = [];
  const shotDir = process.env.EDGE_SHOT_DIR || '';
  if (shotDir) fs.mkdirSync(shotDir, { recursive: true });
  const saveShot = async name => {
    if (!shotDir) return;
    await cdp.eval(`new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))`).catch(() => {});
    const shot = await cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true }, 15000);
    if (shot?.data) fs.writeFileSync(path.join(shotDir, name), Buffer.from(shot.data, 'base64'));
  };
  const assertCheck = (ok, label, detail = '') => {
    if (!ok) throw new Error(`UPD_EDGE_FAIL: ${label}${detail ? ' -> ' + detail : ''}`);
    checks.push(label);
  };
  const waitFor = async (expr, timeoutMs = 5000, label = expr) => {
    const end = Date.now() + timeoutMs;
    while (Date.now() < end) {
      if (await cdp.eval(`Boolean(${expr})`)) return true;
      await sleep(60);
    }
    throw new Error('Timeout waiting for ' + label);
  };

  try {
    const created = await callBridge('project.create_demo', { parent: tmp });
    if (!created.ok) throw new Error('project.create_demo failed');
    const col = (await callBridge('prism.table.create', {
      kind: 'column', name: '演示数据', groups: [{ name: '对照组' }, { name: '低剂量' }, { name: '高剂量' }],
    })).result.table;
    await callBridge('prism.table.paste', { tableId: col.tableId, mode: 'replace', text: '1.0\t2.3\t5.1\n1.2\t2.5\t5.4\n0.9\t2.1\t4.9\n1.1\t2.4\t5.2' });
    const an = (await callBridge('prism.analysis.run', { tableId: col.tableId, test: 'one_way_anova', params: { alpha: 0.05, multipleComparison: 'tukey' } })).result.analysis;
    const gr = (await callBridge('prism.graph.render', { tableId: col.tableId, analysisId: an.analysisId, style: { chartType: 'bar_scatter', title: '实验档案科研示例图', yLabel: '相对表达量' } })).result.graph;

    edge = spawn(EDGE_PATH, [
      '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
      '--disable-extensions', '--window-size=1280,800', '--remote-debugging-port=0',
      '--user-data-dir=' + edgeProfile, 'about:blank',
    ], { stdio: ['ignore', 'ignore', 'pipe'] });
    const wsBrowser = await new Promise((resolve, reject) => {
      let errText = '';
      const timer = setTimeout(() => reject(new Error('Edge startup timeout: ' + errText)), 15000);
      edge.stderr.on('data', d => {
        const s = d.toString(); errText += s;
        const m = s.match(/DevTools listening on (ws:\/\/[^\s]+)/);
        if (m) { clearTimeout(timer); resolve(m[1]); }
      });
      edge.once('exit', code => { clearTimeout(timer); reject(new Error('Edge exited early: ' + code)); });
    });
    const dbgPort = new URL(wsBrowser).port;
    const targets = await (await fetch(`http://127.0.0.1:${dbgPort}/json/list`)).json();
    const pageTarget = targets.find(t => t.type === 'page') || targets[0];
    cdp = new CDPClient(pageTarget.webSocketDebuggerUrl);
    await cdp.connect();
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/` });
    await waitFor(`!!window.__edgeHook`, 8000, 'edgeHook');
    await cdp.eval(`window.__edgeHook.acceptProject(${JSON.stringify(created.result)})`);
    await waitFor(`!!document.querySelector('[data-scene-go="data"]')`, 5000, 'data tab');
    await cdp.eval(`document.querySelector('[data-scene-go="data"]')?.click()`);
    await waitFor(`!!document.querySelector('#p-tree-search')`, 6000, 'prism ready');
    await cdp.eval(`(() => { const el = [...document.querySelectorAll('#p-tree [data-pcmd="go"]')].find(x => x.dataset.arg === 'graph:${gr.graphId}'); el?.click(); })()`);
    await waitFor(`!!document.querySelector('.prism-paper-canvas svg')`, 5000, 'graph svg');
    await sleep(220);

    // 1. Topbar zero overflow at 1180x760 & 1280x800
    for (const [vw, vh] of [[1180, 760], [1280, 800]]) {
      await cdp.send('Emulation.setDeviceMetricsOverride', { width: vw, height: vh, deviceScaleFactor: 1, mobile: false });
      await sleep(100);
      const ov = await cdp.eval(`(() => { const tb = document.querySelector('.topbar'); const btn = document.getElementById('btn-update'); return { ov: tb ? tb.scrollWidth - tb.clientWidth : 999, w: btn ? Math.round(btn.getBoundingClientRect().width) : 0 }; })()`);
      assertCheck(ov.ov <= 1 && ov.w >= 36, `V0.6.3 topbar zero overflow at ${vw}x${vh}`, JSON.stringify(ov));
    }

    // 2. Cmd+K palette contains 检查软件更新
    await cdp.eval(`document.getElementById('btn-cmd')?.click()`);
    await sleep(80);
    const palHasUpd = await cdp.eval(`(document.getElementById('pal-list')?.textContent || '').includes('检查软件更新')`);
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    assertCheck(palHasUpd, 'V0.6.3 Cmd+K palette includes 检查软件更新');

    // 3. Silent launch check when offline swallows errors silently (zero toast, zero alert, zero red dot)
    await cdp.eval(`document.querySelectorAll('.toasts .toast').forEach(el => el.remove())`);
    await cdp.eval(`window.__edgeHook.updaterSilentLaunchCheck()`);
    await sleep(160);
    const silentChk = await cdp.eval(`({ toasts: document.querySelectorAll('.toasts .toast').length, alertHidden: !!document.getElementById('alert-bar')?.hidden, dotHidden: !!document.getElementById('update-dot')?.hidden })`);
    assertCheck(silentChk.toasts === 0 && silentChk.alertHidden && silentChk.dotHidden, 'V0.6.3 silent launch check swallows offline error', JSON.stringify(silentChk));

    // 4. Manual offline check shows gentle Chinese message (no raw stack)
    await cdp.eval(`document.getElementById('btn-update')?.click()`);
    await waitFor(`!document.getElementById('updater-drawer-bg')?.hidden`, 3000, 'drawer open');
    await cdp.eval(`document.getElementById('btn-updater-check')?.click()`);
    await waitFor(`(document.getElementById('updater-panel')?.innerText || '').includes('暂时无法连接 GitHub')`, 3000, 'offline hint');
    const offTxt = await cdp.eval(`document.getElementById('updater-panel')?.innerText || ''`);
    assertCheck(offTxt.includes('暂时无法连接 GitHub') && !/traceback|unreachable/i.test(offTxt), 'V0.6.3 offline manual check displays gentle Chinese hint');

    // 5. Available v0.7.0 with malicious XSS body -> dot badge + zero XSS execution!
    await cdp.eval(`window.__updMode = 'available'; window.__updXssBody = true; document.getElementById('btn-updater-check')?.click();`);
    await waitFor(`!!document.getElementById('btn-updater-download')`, 4000, 'available xss check');
    await sleep(100);
    const availChk = await cdp.eval(`({
      hasUpdateCls: !!document.getElementById('btn-update')?.classList.contains('has-update'),
      dotVisible: !document.getElementById('update-dot')?.hidden,
      btnLbl: document.getElementById('update-btn-label')?.textContent || '',
      xss: window.__updXss,
      badNodes: document.querySelectorAll('#updater-notes script, #updater-notes img').length,
      notesTxt: document.getElementById('updater-notes')?.textContent || '',
    })`);
    assertCheck(availChk.hasUpdateCls && availChk.dotVisible && availChk.btnLbl === 'v0.7.0' && availChk.xss === 0 && availChk.badNodes === 0 && availChk.notesTxt.includes('<script>'),
      'V0.6.3 available v0.7.0 lights dot badge & renders notes safely (zero XSS)', JSON.stringify(availChk));

    // 6. Clean Chinese release notes for crisp drawer screenshot
    await cdp.eval(`window.__updXssBody = false; document.getElementById('btn-updater-check')?.click();`);
    await waitFor(`(document.getElementById('updater-notes')?.textContent || '').includes('本次重点更新')`, 4000, 'clean notes');
    await sleep(120);

    // 7. autoCheckOnLaunch toggle persists via real updater.prefs
    await cdp.eval(`(() => { const c = document.getElementById('updater-auto-check'); c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(140);
    const prefOff = (await callBridge('updater.status')).result.prefs.autoCheckOnLaunch;
    await cdp.eval(`(() => { const c = document.getElementById('updater-auto-check'); c.checked = true; c.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(140);
    const prefOn = (await callBridge('updater.status')).result.prefs.autoCheckOnLaunch;
    assertCheck(prefOff === false && prefOn === true, 'V0.6.3 autoCheckOnLaunch toggle persists via updater.prefs', JSON.stringify({ prefOff, prefOn }));
    await cdp.eval(`document.querySelectorAll('.toasts .toast').forEach(el => el.remove())`);
    await saveShot('v063-02-updater-drawer-available.png');

    // 8. Shot 1: close drawer via Escape & capture 1280x800 topbar with subtle red dot badge
    await cdp.eval(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))`);
    await sleep(160);
    assertCheck(await cdp.eval(`!!document.getElementById('updater-drawer-bg')?.hidden`), 'V0.6.3 drawer closes via Escape');
    await saveShot('v063-01-topbar-update-badge-1280.png');

    // 9. Shot 3: progress bar 0% -> 65% + cancel + openReleasePage fallback
    await cdp.eval(`document.getElementById('btn-update')?.click()`);
    await waitFor(`!!document.getElementById('btn-updater-download')`, 3000, 'reopen drawer');
    await cdp.eval(`document.getElementById('btn-updater-download')?.click()`);
    await waitFor(`!!document.getElementById('btn-updater-cancel')`, 3000, 'downloading UI');
    await cdp.eval(`window.__labUpdaterProgress({ phase: 'download', bytesReceived: 0, totalBytes: 128 * 1024 * 1024, percent: 0 })`);
    await sleep(60);
    await cdp.eval(`window.__labUpdaterProgress({ phase: 'download', bytesReceived: Math.round(83.2 * 1024 * 1024), totalBytes: 128 * 1024 * 1024, percent: 65 })`);
    await sleep(180);
    const progChk = await cdp.eval(`({ w: document.getElementById('updater-progress-fill')?.style.width || '', cap: document.getElementById('updater-progress-caption')?.textContent || '' })`);
    assertCheck(progChk.w === '65%' && progChk.cap.includes('65%') && progChk.cap.includes('83.2 / 128.0 MB'),
      'V0.6.3 progress bar updates cleanly 0% -> 65%', JSON.stringify(progChk));
    await saveShot('v063-03-updater-progress-state.png');

    await cdp.eval(`document.getElementById('btn-updater-cancel')?.click()`);
    await waitFor(`!!document.getElementById('btn-updater-download')`, 3000, 'cancel returns to available');
    await cdp.eval(`document.getElementById('btn-updater-open-page')?.click()`);
    await sleep(80);
    const tail = await cdp.eval(`({ cancelled: window.__updCancelled, url: window.__updOpenUrl })`);
    assertCheck(tail.cancelled && tail.url.includes('/releases/tag/v0.7.0'),
      'V0.6.3 cancel invokes host.updaterCancel & fallback opens tag URL', JSON.stringify(tail));

    assertCheck(cdp.exceptions.length === 0, 'V0.6.3 zero uncaught exceptions', JSON.stringify(cdp.exceptions));
    assertCheck(cdp.consoleErrors.length === 0, 'V0.6.3 zero console errors', JSON.stringify(cdp.consoleErrors));
    assertCheck(bridgeErrors.length === 0, 'V0.6.3 zero bridge RPC errors', JSON.stringify(bridgeErrors));
    return { pass: true, checks };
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
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (_) {}
  }
}

if (require.main === module) {
  runUpdaterVerify(process.argv[2] || DEFAULT_APP)
    .then(out => { console.log(JSON.stringify(out)); process.exit(0); })
    .catch(err => { console.error(err.stack || String(err)); process.exit(1); });
}
module.exports = { runUpdaterVerify };
