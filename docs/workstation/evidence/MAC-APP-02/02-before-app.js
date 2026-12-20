(() => {
  'use strict';

  const ORDER = ['wb', 'data', 'paper', 'archive'];
  const LABELS = { wb: 'WB 图像定量', data: '数据与统计', paper: '论文对照', archive: '文献与归档' };
  const state = { scene: 'paper', project: null, files: [], gridRole: 'experiment', grid: null, wbGrid: null,
    stats: null, image: null, roi: null, document: null, references: null,
    guideOn: true, splitPaper: true, citationStyle: 'numeric', selectedReference: '',
    pending: new Map(), rpcSeq: 0, dragging: null, runtime: null, conflictPath: null };
  const $ = id => document.getElementById(id);
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function request(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++state.rpcSeq;
      state.pending.set(id, { resolve, reject });
      try {
        window.webkit.messageHandlers.labarchive.postMessage({ id, method, params });
      } catch (error) {
        state.pending.delete(id);
        reject(error);
      }
    });
  }
  window.__labReply = (id, response) => {
    const slot = state.pending.get(id);
    if (!slot) return;
    state.pending.delete(id);
    if (response && response.ok) slot.resolve(response.result);
    else slot.reject(Object.assign(new Error(response?.error?.message || '本地服务请求失败'),
      { code: response?.error?.code, reason: response?.error?.reason,
        details: response?.error?.details, recoverable: response?.error?.recoverable }));
  };
  window.__projectOpened = result => {
    if (!result?.ok) return showError(result?.error);
    acceptProject(result.result);
  };
  window.__toast = message => toast(message);

  function toast(message) {
    const box = document.createElement('div');
    box.className = 'toast';
    box.textContent = String(message || '操作完成');
    $('toasts').appendChild(box);
    while ($('toasts').children.length > 3) $('toasts').firstChild.remove();
    setTimeout(() => box.remove(), 3200);
  }
  function showError(error) {
    const message = typeof error === 'string' ? error : (error?.message || '操作失败');
    toast(message);
    const actions = error?.recoverable && Array.isArray(error.actions) ? error.actions : [];
    if (actions.includes('saveAs') || actions.includes('reload')) {
      state.conflictPath = error?.details?.path || state.document?.path || state.grid?.path || null;
      const bar = $('alert-bar');
      bar.hidden = false;
      bar.className = 'alert-bar err';
      bar.innerHTML = `<span>${esc(message)} ${error?.details?.path ? `· ${esc(error.details.path)}` : ''}</span>
        ${actions.includes('saveAs') ? '<button class="btn btn-sm" data-action="save-as">另存安全副本</button>' : ''}
        ${actions.includes('reload') ? '<button class="btn btn-sm" data-action="reload-original">放弃草稿并重载原件</button>' : ''}`;
    }
  }
  async function call(method, params) {
    try { return await request(method, params); }
    catch (error) { showError(error); throw error; }
  }
  function native(method) {
    window.webkit.messageHandlers.labarchive.postMessage({ id: ++state.rpcSeq, method, params: {} });
  }

  function acceptProject(project) {
    state.project = project;
    state.files = project.files || [];
    state.grid = null;
    state.wbGrid = null;
    state.stats = null;
    state.image = null;
    state.roi = null;
    state.document = null;
    state.references = null;
    $('project-path').textContent = project.projectPath || '项目路径不可用';
    $('project-path').title = project.projectPath || '';
    $('alert-bar').hidden = true;
    render();
    refreshActiveScene().catch(() => {});
    toast(`已打开项目：${project.name || project.projectPath}`);
  }
  async function refreshProject() {
    try { acceptProject(await request('project.summary')); }
    catch (error) {
      renderWelcome();
      if (error?.reason !== 'project_not_open') showError(error);
    }
  }
  async function refreshActiveScene() {
    if (!state.project) return;
    if (state.scene === 'data') {
      try { state.grid = await call('grid.open', { role: state.gridRole }); } catch (_) { state.grid = null; }
      try { state.stats = await call('stats.view'); } catch (_) { state.stats = null; }
    } else if (state.scene === 'paper') {
      try { state.document = await call('document.view'); } catch (_) { state.document = null; }
      try { state.stats = await call('stats.view'); } catch (_) { state.stats = null; }
      try { state.references = await call('references.view'); } catch (_) { state.references = null; }
    } else if (state.scene === 'archive') {
      try { state.references = await call('references.view'); } catch (_) { state.references = null; }
    }
    else if (state.scene === 'wb') {
      try { state.wbGrid = await call('grid.view', { role: 'wb' }); }
      catch (_) { state.wbGrid = null; }
      const images = state.files.filter(f => ['.png', '.tif', '.tiff'].includes(f.extension));
      if (images.length && (!state.image || !images.some(item => item.path === state.image.path))) {
        try { state.image = await call('image.open', { path: images[0].path }); }
        catch (_) { state.image = null; }
      }
    }
    render();
  }
  function renderWelcome() {
    $('project-path').textContent = '尚未打开项目';
    $('stage').innerHTML = `<section class="work-card project-empty">
      <div class="brand-sq" style="margin:0 auto 16px">档</div>
      <h1 class="work-title">打开一个本地科研项目</h1>
      <p class="work-muted">工作站会从所选目录读取 XLSX、DOCX、PNG/TIFF 与 RIS/BibTeX；项目文件只在该目录中访问。</p>
      <div class="work-actions" style="justify-content:center">
        <button class="btn btn-primary" data-action="host-open">打开项目文件夹…</button>
        <button class="btn" data-action="host-demo">新建示例项目…</button>
      </div>
    </section>`;
  }
  function currentRoute() {
    if (state.scene === 'wb') return 'wb';
    if (state.scene === 'data') return state.gridRole;
    if (state.scene === 'paper') return 'paper';
    return 'refs';
  }
  function updateShell() {
    document.documentElement.dataset.scene = state.scene;
    document.querySelectorAll('[data-scene-go]').forEach(button =>
      button.classList.toggle('is-active', button.dataset.sceneGo === state.scene));
    const env = { wb: '风格 B · 精密暗室', data: '风格 C+B · 实验室引导',
      paper: '风格 A · 学术纸墨', archive: '风格 A+C · 安全归档' }[state.scene];
    $('env-tag').textContent = env;
    $('guide-strip').hidden = !state.guideOn;
    $('guide-strip').innerHTML = state.guideOn ? `<div class="guide-left"><span class="guide-badge">本步指引</span>
      <span>${esc({ wb: '在真实图像上拖动 ROI，再用 ImageJ1 记录测量。',
        data: '编辑项目中的实验组或对照组工作簿；统计会从实际单元格重算。',
        paper: '动态 P 值跟随当前分析；冻结快照只在显式升级后更新。',
        archive: '保存草稿、确认项目版本，再选择是否安全更新原件。' }[state.scene])}</span></div>
      <button class="btn btn-ghost btn-sm" id="btn-guide-hide">收起引导 ×</button>` : '';
    $('btn-guide').classList.toggle('is-active', state.guideOn);
    $('btn-split').hidden = state.scene !== 'paper';
    $('btn-split').classList.toggle('is-active', state.splitPaper);
    $('btn-save').textContent = state.project ? ({ clean: '● 原件已同步', draft: '◐ 工作站草稿', confirmed: '◈ 项目版本已确认' }[state.project.saveStage] || '● 原件已同步') : '● 未打开项目';
    $('btn-save').dataset.stage = state.project?.saveStage || 'clean';
    const index = ORDER.indexOf(state.scene);
    $('btn-step-prev').disabled = index === 0;
    $('btn-step-next').disabled = index === ORDER.length - 1;
    $('btn-step-prev').textContent = index ? `← ${LABELS[ORDER[index - 1]]}` : '← 已是首步';
    $('btn-step-next').textContent = index < ORDER.length - 1 ? `下一步：${LABELS[ORDER[index + 1]]} →` : '✓ 已是归档终步';
    $('foot-status').textContent = state.project ? `${env} · ${state.project.projectPath}` : `${env} · 本地会话尚未连接项目`;
    $('foot-metric').textContent = state.scene === 'data' && state.stats?.result?.values ?
      `P = ${Number(state.stats.result.values.pValue).toPrecision(12)} · ${state.stats.result.method || 'Prism'}` :
      state.scene === 'wb' && state.image ? `${state.image.path} · ImageJ1` :
      state.project ? `项目文件 ${state.project.fileCount} 个 · ${state.project.projectPath}` : '本地 JSON Lines 服务 · 未连接项目';
  }
  function render() {
    updateShell();
    if (!state.project) return renderWelcome();
    if (state.scene === 'wb') renderWB();
    else if (state.scene === 'data') renderData();
    else if (state.scene === 'paper') renderPaper();
    else renderArchive();
  }
  function selectFiles(extension) {
    return state.files.filter(f => extension.includes(f.extension));
  }
  function fileSelect(id, files, current, action) {
    return `<select id="${id}" class="work-select" data-action="${action}">
      ${files.length ? files.map(f => `<option value="${esc(f.path)}" ${f.path === current ? 'selected' : ''}>${esc(f.path)}</option>`).join('') : '<option value="">项目内无匹配文件</option>'}
    </select>`;
  }
  function renderWB() {
    const images = selectFiles(['.png', '.tif', '.tiff']);
    const image = state.image;
    const summary = image?.summary || {};
    const roi = state.roi || { x: 0, y: 0, width: 0, height: 0 };
    const preview = image?.previewDataURL ? `<div class="image-frame" id="image-frame">
      <img id="wb-image" src="${image.previewDataURL}" alt="${esc(image.path)}">
      <div class="roi-overlay" id="roi-overlay" style="left:${summary.width ? roi.x / summary.width * 100 : 0}%;top:${summary.height ? roi.y / summary.height * 100 : 0}%;width:${summary.width ? roi.width / summary.width * 100 : 0}%;height:${summary.height ? roi.height / summary.height * 100 : 0}%"></div>
      </div>` : `<div class="error-line">${esc(image?.previewError?.message || '图像未打开。ImageJ1 不可用、文件损坏或格式不受支持时会显示具体错误。')}</div>`;
    const grid = state.wbGrid;
    const rows = grid?.rows || [];
    $('stage').innerHTML = `<div class="work-content"><div class="image-layout">
      <section class="work-card">
        <div class="work-row"><h2 class="work-title">WB 暗室定量</h2>${fileSelect('wb-image-select', images, image?.path, 'image-select')}</div>
        <p class="work-muted">原图路径：${esc(image?.path || '尚未选择')} · 引擎：${esc(image?.engine || 'ImageJ1 优先')}</p>
        <div style="margin:14px 0;text-align:center">${preview}</div>
        <div class="work-actions"><button class="btn btn-primary" data-action="measure" ${!image?.previewDataURL ? 'disabled' : ''}>测量 ROI 并追加记录</button>
          <button class="btn" data-action="image-next" ${images.length < 2 ? 'disabled' : ''}>下一张图像</button></div>
        <div class="status-line">拖动选区后会传真实像素坐标：x=${esc(roi.x)} y=${esc(roi.y)} 宽=${esc(roi.width)} 高=${esc(roi.height)}</div>
      </section>
      <aside class="work-card"><h3 class="work-title">ImageJ 测量结果</h3>
        <div class="metric-grid" style="grid-template-columns:repeat(2,minmax(100px,1fr))">
          <div class="metric-card"><div class="metric-label">宽 × 高</div><div class="metric-value">${esc(summary.width || '—')} × ${esc(summary.height || '—')}</div></div>
          <div class="metric-card"><div class="metric-label">位深</div><div class="metric-value">${esc(summary.bitDepth || '—')}</div></div>
          <div class="metric-card"><div class="metric-label">像素 SHA-256</div><div class="metric-value" style="font-size:10px;word-break:break-all">${esc(summary.rawPixelHash || '—')}</div></div>
          <div class="metric-card"><div class="metric-label">测量引擎</div><div class="metric-value" style="font-size:12px">${esc(image?.engine || 'ImageJ1')}</div></div>
        </div>
        <h3 class="work-title" style="margin-top:16px">灰度记录工作簿</h3>
        <p class="work-muted">${esc(state.project.roles?.grayRecords || '首次测量时将在项目中创建 gray_records.xlsx')}</p>
        ${rows.length ? gridHtml(grid, 'wb') : '<p class="work-muted">尚无记录</p>'}
      </aside></div></div>`;
    setupImageDrag();
  }
  function gridHtml(grid, role) {
    if (!grid) return '';
    const cols = grid.columns || [];
    const rows = grid.rows || [];
    return `<div class="work-table-wrap"><table class="work-table"><thead><tr><th>行</th>${cols.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>
      ${rows.map(row => `<tr><th>${row.row}</th>${cols.map(c => {
        const item = row.cells?.[c] || { value: '', valueType: 'text' };
        const type = item.valueType || 'text';
        const formula = type === 'formulaText';
        return `<td><input class="work-cell ${type === 'text' ? 'text-cell' : ''}" data-grid-role="${esc(role)}" data-cell="${esc(c + row.row)}" data-type="${esc(type)}" value="${esc(item.value)}" ${formula ? 'readonly title="公式单元格由工作簿引擎维护"' : ''}></td>`;
      }).join('')}</tr>`).join('')}
      </tbody></table></div>`;
  }
  function renderData() {
    const books = selectFiles(['.xlsx']);
    const stats = state.stats || {};
    const values = stats.result?.values || {};
    const summary = stats.summary || {};
    $('stage').innerHTML = `<div class="work-content"><div class="work-grid">
      <section class="work-card"><div class="work-row"><h2 class="work-title">数据与统计</h2>
        <select class="work-select" id="grid-role"><option value="experiment" ${state.gridRole === 'experiment' ? 'selected' : ''}>实验组工作簿</option><option value="control" ${state.gridRole === 'control' ? 'selected' : ''}>对照组工作簿</option></select>
        ${fileSelect('grid-file', books, state.grid?.path, 'grid-file')}</div>
        <p class="work-muted">真实文件：${esc(state.grid?.path || '未打开')} · 工作表：${esc(state.grid?.sheet || '—')}</p>
        ${gridHtml(state.grid, state.gridRole)}
      </section>
      <aside class="work-card"><h3 class="work-title">Prism 双样本检验</h3>
        <label class="work-row work-muted"><input type="checkbox" id="welch-toggle" ${stats.welch ? 'checked' : ''}> Welch 方差校正</label>
        <div class="metric-grid"><div class="metric-card"><div class="metric-label">实验组 n / 均值 ± SD</div><div class="metric-value">${esc(summary.experimentN ?? '—')} / ${fmt(summary.meanExperiment)} ± ${fmt(summary.sdExperiment)}</div></div>
          <div class="metric-card"><div class="metric-label">对照组 n / 均值 ± SD</div><div class="metric-value">${esc(summary.controlN ?? '—')} / ${fmt(summary.meanControl)} ± ${fmt(summary.sdControl)}</div></div>
          <div class="metric-card"><div class="metric-label">t / df</div><div class="metric-value">${fmt(values.t)} / ${fmt(values.df)}</div></div>
          <div class="metric-card"><div class="metric-label">精确 P 值</div><div class="metric-value">${values.pValue == null ? '—' : Number(values.pValue).toPrecision(12)}</div></div></div>
        <p class="status-line">方法：${esc(state.stats?.result?.method || '等待有效实验组和对照组数据')} · 数据由 editors/grid 读取，Prism/StatsEngine 重算。</p>
      </aside></div></div>`;
  }
  function fmt(value) { return value == null || !Number.isFinite(Number(value)) ? '—' : Number(value).toPrecision(7); }
  function renderPaper() {
    const d = state.document;
    const paragraphs = d?.blocks || [];
    const paper = `<div class="doc-paper">${paragraphs.map(p => `<p class="doc-block" data-block-id="${esc(p.id)}">${esc(p.text)}</p>`).join('') || '<p class="work-muted">文档无段落或格式不在支持子集中。</p>'}</div>`;
    const refs = state.references?.entries || [];
    const citationList = (d?.citations || []).map(c => `<div class="file-item"><span>${esc(c.displayText || c.entryId)}</span><span class="work-muted">${esc(c.pageLabel || '')}</span></div>`).join('');
    const bibliography = (d?.bibliography || []).map(item => `<div class="file-item">${esc(typeof item === 'string' ? item : item.text)}</div>`).join('');
    const stats = state.stats?.result?.values || {};
    $('stage').innerHTML = `<div class="work-content"><div class="work-row" style="margin:0 0 10px"><strong>打开 DOCX</strong>${fileSelect('document-file', selectFiles(['.docx']), d?.path, 'document-file')}<span class="work-muted">${esc(d?.path || '无可读 DOCX')}</span></div><div class="work-grid ${state.splitPaper ? 'is-split' : ''}">
      <section>${paper}<div class="work-actions"><input class="work-input" id="paper-text" placeholder="插入一段正文…"><button class="btn" data-action="document-insert">插入正文</button></div></section>
      ${state.splitPaper ? `<aside class="work-card"><h3 class="work-title">实时结果对照</h3><div class="metric-card"><div class="metric-label">动态 P 值</div><div class="metric-value">${stats.pValue == null ? '—' : Number(stats.pValue).toPrecision(12)}</div><div class="status-line">版本 ${esc(d?.dynamic?.bindingVersion || d?.dynamic?.documentVersion || '—')} · ${d?.dynamic?.stale ? '待更新' : '同步'}</div></div>
        <div class="metric-card" style="margin-top:8px"><div class="metric-label">冻结快照</div><div class="metric-value">${esc(d?.frozen?.display || '—')}</div><div class="status-line">${esc(d?.frozen?.bindingVersion || '固定版本')} · 显式升级前保持不变</div></div>
        <div class="work-actions"><button class="btn" data-action="upgrade-frozen">显式升级冻结快照</button></div>
        <h3 class="work-title" style="margin-top:16px">正文引文</h3><div>${citationList || '<p class="work-muted">尚未插入引文</p>'}</div>
        <div class="work-row" style="margin-top:10px"><select class="work-select" id="citation-style"><option value="numeric" ${d?.style === 'numeric' ? 'selected' : ''}>数字型</option><option value="author-year" ${d?.style === 'author-year' ? 'selected' : ''}>作者-年份</option></select>
          <select class="work-select" id="citation-ref">${refs.map(r => `<option value="${esc(r.entryId)}">${esc(r.title)}</option>`).join('')}</select><button class="btn btn-primary" data-action="insert-citation" ${refs.length ? '' : 'disabled'}>插入引文</button></div>
        <h3 class="work-title" style="margin-top:14px">参考文献表</h3>${bibliography || '<p class="work-muted">插入引文后生成。</p>'}</aside>` : ''}
      </div><p class="status-line">文档：${esc(d?.path || '不可用')} · 存储：${esc(d?.saveStage || 'clean')}</p></div>`;
  }
  function renderArchive() {
    const r = state.references;
    const entries = r?.entries || [];
    const duplicates = r?.duplicates || [];
    const attachments = r?.attachmentChecks || [];
    const groupRows = duplicates.map(group => `<div class="file-item"><span>${group.entryIds.map(esc).join(' · ')}</span><span>${group.entryIds.length > 1 ? `<button class="btn btn-sm" data-merge="${esc(group.entryIds[0])}|${esc(group.entryIds[1])}">合并此重复组</button>` : ''}</span></div>`).join('');
    const entryRows = entries.map(e => `<div class="file-item"><span>${esc(e.title || '无题')} · ${esc(e.year || '')}</span><span class="work-muted">${esc(e.entryId)}</span></div>`).join('');
    const attachmentRows = attachments.map(a => `<div class="file-item"><span>${esc(a.path)}</span><span>${a.exists ? '存在' : '缺失'}</span></div>`).join('');
    const stage = state.project?.saveStage || 'clean';
    $('stage').innerHTML = `<div class="work-content"><div class="work-grid">
      <section class="work-card"><div class="work-row"><h2 class="work-title">文献与归档</h2>${fileSelect('reference-file', selectFiles(['.ris', '.bib']), r?.path, 'reference-file')}</div>
        <p class="work-muted">RIS / BibTeX 由 references 会话读取；查重与合并可撤销。</p>
        <h3 class="work-title" style="margin-top:14px">查重结果</h3>${groupRows || '<p class="work-muted">当前文献库没有重复组。</p>'}
        <h3 class="work-title" style="margin-top:14px">文献条目 (${entries.length})</h3><div class="file-list">${entryRows || '<p class="work-muted">没有可读取的文献条目。</p>'}</div>
        <h3 class="work-title" style="margin-top:14px">附件存在性</h3>${attachmentRows || '<p class="work-muted">没有登记项目内附件。</p>'}
      </section>
      <aside class="work-card"><h3 class="work-title">三步安全归档</h3>
        <div class="status-line">项目：${esc(state.project?.projectPath)}</div>
        <div class="status-line">当前阶段：${esc(stage)} · 待写草稿文件 ${Object.keys(state.project?.fileErrors || {}).length === 0 ? '' : '· 有格式读取限制'}</div>
        <div class="work-actions"><button class="btn" data-action="save-draft" ${stage === 'clean' ? 'disabled' : ''}>1 保存工作站草稿</button>
          <button class="btn" data-action="confirm-version" ${stage !== 'draft' ? 'disabled' : ''}>2 确认项目版本</button>
          <button class="btn btn-primary" data-action="commit-original" ${stage !== 'confirmed' ? 'disabled' : ''}>3 自动备份并原子更新原件</button></div>
        <p class="work-muted">前两步只写入项目内 `.labarchive_workstation`；第三步逐文件核对原件 SHA-256，不匹配时停止。</p>
        <h3 class="work-title" style="margin-top:18px">项目文件与格式限制</h3>
        <div class="file-list">${(state.project?.files || []).map(f => `<div class="file-item"><span>${esc(f.path)}</span><span class="work-muted">${esc(f.extension)} · ${esc(f.bytes)} B</span></div>`).join('')}</div>
        ${Object.entries(state.project?.fileErrors || {}).map(([path, error]) => `<div class="error-line">${esc(path)} · ${esc(error.message || error.code)} · 原件保留</div>`).join('')}
      </aside></div></div>`;
  }
  async function refreshAll() {
    if (!state.project) return;
    state.project = await call('project.summary');
    state.files = state.project.files || [];
    if (state.scene === 'data') { state.grid = await call('grid.open', { role: state.gridRole }); state.stats = await call('stats.view'); }
    if (state.scene === 'paper') { state.document = await call('document.view'); state.stats = await call('stats.view'); }
    if (state.scene === 'archive') state.references = await call('references.view');
    if (state.scene === 'wb') {
      try { state.wbGrid = await call('grid.view', { role: 'wb' }); }
      catch (_) { state.wbGrid = null; }
    }
    render();
  }
  function setupImageDrag() {
    const frame = $('image-frame');
    const img = $('wb-image');
    if (!frame || !img) return;
    frame.addEventListener('pointerdown', event => {
      const rect = img.getBoundingClientRect();
      frame.setPointerCapture(event.pointerId);
      state.dragging = { startX: event.clientX, startY: event.clientY, rect, currentX: event.clientX, currentY: event.clientY };
    });
    frame.addEventListener('pointermove', event => {
      if (!state.dragging) return;
      state.dragging.currentX = event.clientX;
      state.dragging.currentY = event.clientY;
      paintRoiPreview(img);
    });
    frame.addEventListener('pointerup', async event => {
      if (!state.dragging) return;
      const drag = state.dragging; state.dragging = null;
      const r = drag.rect;
      const scaleX = (state.image?.summary?.width || r.width) / r.width;
      const scaleY = (state.image?.summary?.height || r.height) / r.height;
      const x0 = Math.max(0, Math.floor((Math.min(drag.startX, event.clientX) - r.left) * scaleX));
      const y0 = Math.max(0, Math.floor((Math.min(drag.startY, event.clientY) - r.top) * scaleY));
      const x1 = Math.max(x0 + 1, Math.floor((Math.max(drag.startX, event.clientX) - r.left) * scaleX));
      const y1 = Math.max(y0 + 1, Math.floor((Math.max(drag.startY, event.clientY) - r.top) * scaleY));
      try { await call('image.roi', { x: x0, y: y0, width: x1 - x0, height: y1 - y0 });
        state.roi = { x: x0, y: y0, width: x1 - x0, height: y1 - y0 }; render(); }
      catch (_) {}
    });
  }
  function paintRoiPreview(img) {
    const drag = state.dragging; const overlay = $('roi-overlay'); if (!drag || !overlay) return;
    const left = Math.min(drag.startX, drag.currentX) - drag.rect.left;
    const top = Math.min(drag.startY, drag.currentY) - drag.rect.top;
    overlay.style.left = `${left / drag.rect.width * 100}%`;
    overlay.style.top = `${top / drag.rect.height * 100}%`;
    overlay.style.width = `${Math.abs(drag.currentX - drag.startX) / drag.rect.width * 100}%`;
    overlay.style.height = `${Math.abs(drag.currentY - drag.startY) / drag.rect.height * 100}%`;
  }
  async function openImage(path) { state.image = await call('image.open', { path }); state.roi = null; render(); }
  async function action(action, target) {
    if (action === 'host-open') return native('host.openProject');
    if (action === 'host-demo') return native('host.newDemo');
    if (action === 'measure') { const out = await call('image.measure'); toast(`ImageJ 实测均值 ${fmt(out.measurement.mean)} · 积分密度 ${fmt(out.measurement.intDen)}`); state.wbGrid = out.grid; state.project = await call('project.summary'); render(); return; }
    if (action === 'image-next') { const images = selectFiles(['.png', '.tif', '.tiff']); const i = images.findIndex(f => f.path === state.image?.path); return openImage(images[(i + 1) % images.length].path); }
    if (action === 'document-insert') { const text = $('paper-text')?.value; if (text) { state.document = await call('document.insert_text', { text }); await refreshAll(); } return; }
    if (action === 'insert-citation') { const entryId = $('citation-ref')?.value; if (entryId) { state.document = await call('document.insert_citation', { entryId }); state.project = await call('project.summary'); render(); } return; }
    if (action === 'upgrade-frozen') { state.document = await call('document.upgrade_frozen'); state.project = await call('project.summary'); render(); return; }
    if (action === 'save-draft') { const res = await call('files.save_draft'); state.project = await call('project.summary'); render(); toast(`已保存 ${res.files.length} 个工作站草稿`); return; }
    if (action === 'confirm-version') { const res = await call('files.confirm'); state.project = await call('project.summary'); render(); toast(`项目版本 ${res.versionId} 已确认，原件字节未变`); return; }
    if (action === 'commit-original') { const res = await call('files.commit'); state.project = await call('project.summary'); render(); toast(res.committed.length ? `已备份并更新 ${res.committed.length} 个原件` : '文献版本已保存；RIS/BibTeX 原文件保持不变'); return; }
    if (action === 'save-as') { const path = state.conflictPath || state.document?.path || state.grid?.path || state.project.roles?.experiment; if (path) { const out = await call('files.save_as', { path }); toast(`安全副本已写入 ${out.path}`); $('alert-bar').hidden = true; state.conflictPath = null; await refreshAll(); } return; }
    if (action === 'reload-original') { const path = state.conflictPath || state.document?.path || state.grid?.path || state.project.roles?.experiment; if (path) { await call('files.reload', { path }); $('alert-bar').hidden = true; state.conflictPath = null; await refreshAll(); } return; }
    if (action === 'document-insert') return;
  }

  document.addEventListener('compositionstart', () => { $('foot-ime').hidden = false; });
  document.addEventListener('compositionend', () => { $('foot-ime').hidden = true; });
  document.addEventListener('change', async event => {
    const el = event.target;
    try {
      if (el.id === 'grid-role') { state.gridRole = el.value; state.grid = await call('grid.open', { role: el.value }); state.stats = await call('stats.view'); render(); }
      else if (el.dataset.action === 'grid-file') { state.grid = await call('grid.open', { role: state.gridRole, path: el.value }); state.stats = await call('stats.view'); state.project = await call('project.summary'); render(); }
      else if (el.dataset.gridRole) { await call('grid.edit', { role: el.dataset.gridRole, cell: el.dataset.cell, value: el.value, valueType: el.dataset.type === 'text' ? 'text' : undefined }); await refreshAll(); }
      else if (el.id === 'welch-toggle') { state.stats = await call('stats.set_welch', { welch: el.checked }); state.document = state.scene === 'paper' ? await call('document.view') : state.document; render(); }
      else if (el.dataset.action === 'image-select' && el.value) await openImage(el.value);
      else if (el.dataset.action === 'reference-file' && el.value) { state.references = await call('references.open', { path: el.value }); state.project = await call('project.summary'); render(); }
      else if (el.dataset.action === 'document-file' && el.value) { state.document = await call('document.open', { path: el.value }); state.project = await call('project.summary'); render(); }
      else if (el.id === 'citation-style') { state.document = await call('document.citation_style', { style: el.value }); state.project = await call('project.summary'); render(); }
    } catch (_) {}
  });
  document.addEventListener('click', async event => {
    const scene = event.target.closest('[data-scene-go]'); if (scene) { state.scene = scene.dataset.sceneGo; await refreshActiveScene(); return; }
    const merge = event.target.closest('[data-merge]'); if (merge) { const [primaryId, duplicateId] = merge.dataset.merge.split('|'); state.references = await call('references.merge', { primaryId, duplicateId }); render(); return; }
    const button = event.target.closest('button'); if (!button) return;
    const id = button.id;
    if (button.dataset.action) { try { await action(button.dataset.action, button); } catch (_) {} return; }
    if (id === 'btn-open-project') native('host.openProject');
    else if (id === 'btn-new-demo') native('host.newDemo');
    else if (id === 'btn-guide' || id === 'btn-guide-hide') { state.guideOn = id === 'btn-guide' ? !state.guideOn : false; render(); }
    else if (id === 'btn-split') { state.splitPaper = !state.splitPaper; render(); }
    else if (id === 'btn-qa') { $('qa-pop').hidden = !$('qa-pop').hidden; if (!$('qa-pop').hidden) refreshQA(); }
    else if (id === 'btn-qa-close') $('qa-pop').hidden = true;
    else if (id === 'btn-cmd') { $('pal-bg').hidden = false; $('pal-in').value = ''; $('pal-in').focus(); }
    else if (id === 'btn-undo' || id === 'btn-redo') { await call(id === 'btn-undo' ? 'history.undo' : 'history.redo', { role: currentRoute() }); await refreshAll(); }
    else if (id === 'btn-save') { state.scene = 'archive'; state.references = state.references || await call('references.view'); render(); }
    else if (id === 'btn-step-prev' || id === 'btn-step-next') { const i = ORDER.indexOf(state.scene); state.scene = ORDER[Math.max(0, Math.min(ORDER.length - 1, i + (id === 'btn-step-next' ? 1 : -1)))]; await refreshActiveScene(); }
    else if (id === 'btn-qa-reset') $('qa-pop').hidden = true;
  });
  $('pal-bg').addEventListener('click', event => { if (event.target === $('pal-bg')) $('pal-bg').hidden = true; });
  $('pal-in').addEventListener('keydown', event => {
    if (event.key === 'Escape') $('pal-bg').hidden = true;
    if (event.key === 'Enter') {
      const query = $('pal-in').value.trim().toLowerCase();
      const scene = ORDER.find(s => LABELS[s].toLowerCase().includes(query));
      if (scene) { state.scene = scene; refreshActiveScene(); }
      else if (query.includes('打开')) native('host.openProject');
      else if (query.includes('示例')) native('host.newDemo');
      $('pal-bg').hidden = true;
    }
  });
  document.addEventListener('keydown', event => {
    if (event.isComposing || event.keyCode === 229) return;
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); $('pal-bg').hidden = false; $('pal-in').focus(); }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'z') { event.preventDefault(); call(event.shiftKey ? 'history.redo' : 'history.undo', { role: currentRoute() }).then(refreshAll).catch(() => {}); }
    if (event.key === 'Escape') { $('qa-pop').hidden = true; $('pal-bg').hidden = true; }
  });
  async function refreshQA() {
    const ping = await call('ping');
    $('qa-content').innerHTML = `<div>Python 子进程 PID：${esc(ping.pid)} · 本地 stdin/stdout JSON Lines</div>
      <div>项目路径：${esc(state.project?.projectPath || '尚未打开')}</div>
      <div>项目文件数：${esc(state.project?.fileCount || 0)} · ImageJ：${state.image ? esc(state.image.engine) : '未启动'}</div>
      <div>当前工作区：${esc(state.scene)} · 存储阶段：${esc(state.project?.saveStage || 'clean')}</div>`;
  }
  const startup = refreshProject();
  if (typeof window.__MAC_APP_TEST_HOOK__ === 'function') {
    window.__MAC_APP_TEST_HOOK__({ state, startup, refreshProject, refreshActiveScene, action, acceptProject });
  }
})();
