(() => {
  'use strict';

  const ORDER = ['wb', 'data', 'paper', 'archive'];
  const LABELS = { wb: '图像定量', data: '数据与统计', paper: '论文对照', archive: '文献与归档' };
  const METHOD_LABELS = {
    one_way_anova_fixed_samples: '单因素方差分析', one_way_anova: '单因素方差分析',
    two_way_anova_balanced: '双因素方差分析', two_way_anova: '双因素方差分析',
    ttest_independent_two_sample: '独立双样本 t 检验', ttest_independent: '独立双样本 t 检验',
    ttest_welch: 'Welch t 检验', ttest_paired: '配对 t 检验',
    mann_whitney: 'Mann–Whitney U 检验', kruskal_wallis: 'Kruskal–Wallis 检验',
    linear_regression: '线性回归', four_pl: '4PL 剂量曲线拟合',
    multiple_comparisons_holm: 'ANOVA + Holm 多重比较',
    multiple_comparisons_bonferroni: 'ANOVA + Bonferroni 多重比较',
    multiple_comparisons_tukey: 'ANOVA + Tukey 多重比较',
    multiple_comparisons_dunnett: 'ANOVA + Dunnett 多重比较'
  };
  const humanMethod = code => METHOD_LABELS[code] || (code ? String(code) : '统计检验');
  const humanP = p => p == null || !Number.isFinite(Number(p)) ? '—' : (Number(p) < 0.0001 ? '< 0.0001' : Number(p).toFixed(4));
  const state = { scene: 'paper', project: null, files: [], gridRole: 'experiment', grid: null, wbGrid: null,
    stats: null, image: null, roi: null, document: null, references: null,
    guideOn: true, splitPaper: true, citationStyle: 'numeric', selectedReference: '',
    pending: new Map(), rpcSeq: 0, dragging: null, runtime: null, conflictPath: null,
    quant: { mode: 'wb', group: '实验组', sample: '视野1', timepoint: '0h', channel: 'gray',
      tool: 'rect', points: [], woundMethod: 'polygon', thresholdLow: 100, thresholdHigh: 255,
      minSize: 1, maxSize: 5000, backgroundMean: 0, referenceValue: '', pixelWidth: 1, pixelHeight: 1,
      zoomScale: null, fitScale: 1, wbMode: 'batch', polarity: 'dark_bands', profileAxis: 'auto',
      smoothing: 3, sensitivity: 0.65, minProminence: 0, minPeakDistance: 0,
      baseline: 'local', referencePeak: null, profile: null, activePeak: null, profileBoundaries: null,
      bandMetadata: {}, rotationDeg: 0, alignGrid: false, padColor: 'FFFFFF',
      groupList: '对照组, 实验组', repeats: 0, protein: '', profileRequestSeq: 0,
      addingGroup: false, moreGroupsOpen: false,
      blotId: '膜组 1', proteinRole: 'target', proteinName: '', customBlots: [],
      addingBlot: false, laneTemplateNotice: '', wbConflict: null, wbPairModal: null,
      wbLayout: 'notebook',
      wbMeta: { wbBlots: [], wbSuggestedPairs: [], blotLaneTemplates: {} } },
    wbNotebook: null,
    userPresets: { wbGroups: [{ name: '对照组', color: '#1A5FA3', builtin: true }, { name: '实验组', color: '#0D7A5F', builtin: true }], customPalettes: [] },
    statsSource: 'workbook', transwellMarkers: [], lastMeasurement: null };
  const $ = id => document.getElementById(id);
  let imageEpoch = 0;
  let rotationJob = null;
  let openingImage = false;
  let composing = false;
  let themeStore = null;
  try { themeStore = window.localStorage || null; } catch (_) {}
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
  function setTheme(theme, persist = true) {
    const chosen = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.dataset.theme = chosen;
    document.querySelectorAll('[data-theme-value]').forEach(button =>
      button.classList.toggle('is-active', button.dataset.themeValue === chosen));
    if (persist && themeStore) {
      try { themeStore.setItem('labarchive.theme', chosen); } catch (_) {}
    }
    state.theme = chosen;
  }
  let savedTheme = null;
  try { savedTheme = themeStore ? themeStore.getItem('labarchive.theme') : null; } catch (_) {}
  setTheme(savedTheme || 'light', false);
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

  const WB_INTERNAL_PRESETS = ['GAPDH', 'β-Actin', 'α-Tubulin', 'Lamin B1'];
  const WB_INTERNAL_RULES = [
    [/(?:^|[^a-z0-9])gapdh(?:$|[^a-z0-9])/i, 'GAPDH'],
    [/(?:β|beta|b)[-_\s]*actin|actin[-_\s]*(?:β|beta|b)/i, 'β-Actin'],
    [/(?:^|[^a-z0-9])actin(?:$|[^a-z0-9])/i, 'β-Actin'],
    [/(?:α|alpha|a)[-_\s]*tubulin|tubulin[-_\s]*(?:α|alpha|a)/i, 'α-Tubulin'],
    [/(?:^|[^a-z0-9])tubulin(?:$|[^a-z0-9])/i, 'α-Tubulin'],
    [/lamin[-_\s]*b1?/i, 'Lamin B1'],
    [/vinculin/i, 'Vinculin'],
    [/hsp\s*90/i, 'HSP90'],
    [/histone|(?<![a-z0-9])h3(?![a-z0-9])/i, 'Histone H3'],
    [/内参/, 'GAPDH'],
  ];
  function inferProteinFromFilename(path) {
    const base = String(path || '').split(/[/\\]/).pop() || '';
    const stem = base.replace(/\.[^.]+$/, '').trim();
    if (!stem) return { proteinRole: 'target', proteinName: '', matched: false };
    for (const [pat, name] of WB_INTERNAL_RULES) {
      if (pat.test(stem)) return { proteinRole: 'internal', proteinName: name, matched: true };
    }
    const parts = stem.split(/[\s_\-]+/).filter(Boolean).filter(p =>
      !/^(?:20\d{2}\d{2,4}|\d+s|\d+ms|\d+kda|wb|blot|gel|img|image|scan|crop|rep\d*|m\d+|b\d+)$/i.test(p));
    let suggestion = parts.slice(0, 2).join('-').slice(0, 32);
    if (/^(?:gap|ctrl|test|sample|raw|band)$/i.test(suggestion)) suggestion = '';
    return { proteinRole: 'target', proteinName: suggestion, matched: !!suggestion };
  }
  function formatWbPairTsv(pairs, includeExcluded = false) {
    const header = '膜组\t泳道\t分组\t目的蛋白\t目的灰度\t内参蛋白\t内参灰度\t原始比值\t归1表达量\t源图文件名';
    const lines = [header];
    for (const p of pairs || []) {
      if (p.excluded && !includeExcluded) continue;
      const src = [p.targetImageFile, p.internalImageFile].filter(Boolean).join(', ');
      const fn = v => v == null || !Number.isFinite(Number(v)) ? '' : String(Number(Number(v).toPrecision(6)));
      lines.push([p.blotId || '', p.laneIndex || '', p.group || '', p.targetProtein || '',
        fn(p.targetValue), p.internalProtein || '', fn(p.internalValue), fn(p.rawRatio),
        fn(p.normalizedValue), src].join('\t'));
    }
    return lines.join('\n');
  }
  function currentWbMeta() {
    return state.stats?.wbMeta || state.quant.wbMeta || { wbBlots: [], wbSuggestedPairs: [], blotLaneTemplates: {} };
  }
  function blotChoices() {
    const set = new Set(['膜组 1']);
    for (const b of currentWbMeta().wbBlots || []) if (b.blotId) set.add(b.blotId);
    for (const b of state.quant.customBlots || []) if (b) set.add(b);
    if (state.quant.blotId) set.add(state.quant.blotId);
    return [...set];
  }
  function applyLaneTemplateIfPresent(targetBands) {
    const q = state.quant;
    const tpl = (currentWbMeta().blotLaneTemplates || {})[q.blotId];
    if (!tpl || !Object.keys(tpl).length) { q.laneTemplateNotice = ''; return false; }
    let applied = 0;
    for (const b of targetBands || []) {
      const lane = String(b.laneIndex || b.number);
      if (tpl[lane] && !q.bandMetadata[b.number]?.group) {
        b.group = tpl[lane];
        applied++;
      }
    }
    if (applied > 0) q.laneTemplateNotice = `已自动沿用 ${q.blotId} 的泳道分组（仍可个别微调）`;
    return applied > 0;
  }
  async function refreshWbPairPreview(includeThumbnails = false) {
    const m = state.quant.wbPairModal;
    if (!m) return;
    const out = await call('image.wb_pair_preview', {
      targetProtein: m.targetProtein, internalProtein: m.internalProtein,
      blotIds: m.blotIds, normalizationMode: m.normalizationMode,
      controlGroup: m.controlGroup, excludedPairKeys: m.excludedPairKeys,
      includeThumbnails
    });
    if (out.wbBlots) state.quant.wbMeta = { wbBlots: out.wbBlots, wbSuggestedPairs: out.wbSuggestedPairs || [], blotLaneTemplates: out.blotLaneTemplates || {} };
    m.preview = out;
    if (!m.controlGroup && out.controlGroup) m.controlGroup = out.controlGroup;
  }
  async function loadUserPresets() {
    try {
      const out = await request('presets.get');
      if (out && Array.isArray(out.wbGroups)) state.userPresets = out;
    } catch (_) {}
  }
  let deleting = new Set();
  function acceptProject(project) {
    deleting = new Set();
    prism.reset();
    state.gridRole='experiment';
    resetImageContext();
    state.lastBatchWrite = null;
    state.quant.wbMeta = { wbBlots: [], wbSuggestedPairs: [], blotLaneTemplates: {} };
    state.wbNotebook = null;
    if (nbSaveTimer) { clearTimeout(nbSaveTimer); nbSaveTimer = null; }
    state.project = project;
    state.files = project.files || [];
    loadUserPresets().then(() => { if (state.scene === 'wb' && state.quant.profile) refreshChoices(); }).catch(() => {});
    const hasImage = state.files.some(file => ['.png', '.tif', '.tiff', '.jpg', '.jpeg'].includes(file.extension));
    const hasStructuredFiles = state.files.some(file => ['.xlsx', '.docx'].includes(file.extension));
    if (hasImage && !hasStructuredFiles) state.scene = 'wb';
    state.grid = null;
    state.wbGrid = null;
    state.stats = null;
    state.image = null;
    state.roi = null;
    state.quant.points = [];
    state.transwellMarkers = [];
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
      await prism.load();
      try { state.stats = await call('stats.view'); } catch (_) { state.stats = null; }
      state.statsSource = state.stats?.source || state.statsSource;
      state.gridRole = state.statsSource === 'image' ? 'wb' : state.gridRole === 'wb' ? 'experiment' : state.gridRole;
      try { state.grid = await request('grid.open', { role: state.gridRole }); }
      catch (error) { state.grid = null; if(error.reason!=='workbook_not_found')showError(error); }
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
      try { state.stats = await call('stats.view'); } catch (_) {}
      const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
      if (state.quant.wbLayout === 'legacy' && images.length && (!state.image || !images.some(item => item.path === state.image.path))) {
        const importedFirst = images.find(item => item.path === state.project.roles?.image);
        const preferred = importedFirst || images.find(item => item.path.toLowerCase().includes('wb-band-01')) || images[0];
        try { await openImage(preferred.path, state.quant.channel); }
        catch (error) { /* call() already reported the failed open or scan. */ }
      }
      if (state.quant.wbLayout !== 'legacy' && state.quant.mode === 'wb') {
        ensureNotebook();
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
    if (state.scene === 'data') return prism.active() ? 'prism' : state.gridRole;
    if (state.scene === 'paper') return 'paper';
    return 'refs';
  }
  function updateShell() {
    document.querySelectorAll('[data-scene-go]').forEach(button =>
      button.classList.toggle('is-active', button.dataset.sceneGo === state.scene));
    const env = { wb: '图像定量工作区', data: '数据与统计工作区',
      paper: '论文对照工作区', archive: '归档工作区' }[state.scene];
    $('env-tag').textContent = env;
    $('guide-strip').hidden = !state.guideOn;
    $('guide-strip').innerHTML = state.guideOn ? `<div class="guide-left"><span class="guide-badge">本步指引</span>
      <span>${esc({ wb: '在真实图像上绘制 ROI，ImageJ1 返回可追溯测量。',
        data: '选择表格，粘贴或同步定量结果，再分析、绘图和拼版。Prism 自动保存到项目私有目录。',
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
    const histTip = state.scene === 'data' && prism.historyHint ? prism.historyHint() : null;
    if ($('btn-undo')) $('btn-undo').title = histTip ? `撤销当前环节修改 (⌘Z) · 可撤销 ${histTip.undo} 步` : '撤销当前环节修改 (⌘Z)';
    if ($('btn-redo')) $('btn-redo').title = histTip ? `重做 (⇧⌘Z) · 可重做 ${histTip.redo} 步` : '重做 (⇧⌘Z)';
    $('foot-metric').textContent = state.scene === 'data' && prism.bindingStatus() ? prism.bindingStatus() :
      state.scene === 'data' && state.stats?.result?.values ?
      `${state.stats.result.values.pValue == null ? 'F = ' + Number(state.stats.result.values.fValue).toFixed(3) : 'P = ' + humanP(state.stats.result.values.pValue)} · ${humanMethod(state.stats.result.method)}` :
      state.scene === 'data' && state.stats?.error ? state.stats.error.message :
      state.scene === 'wb' && state.image ? `${state.image.path} · ImageJ1` :
      state.project ? `项目文件 ${state.project.fileCount} 个 · ${state.project.projectPath}` : '本地 JSON Lines 服务 · 未连接项目';
  }
  function render() {
    cancelDrag();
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
  function options(values, selected, labels = {}) {
    return (values || []).map(value => `<option value="${esc(value)}" ${value === selected ? 'selected' : ''}>${esc(labels[value] || value)}</option>`).join('');
  }
  function quantImageRows() {
    return (state.wbGrid?.rows || []).filter(row => row.cells?.F?.value && row.cells?.A?.value);
  }
  function quantRowsHtml(rows) {
    if (!rows.length) return '<p class="work-muted">尚无测量记录。完成第 1 步测量后，这张表会直接出现在第 2 步。</p>';
    return `<div class="work-table-wrap"><table class="work-table"><thead><tr><th>记录</th><th>模式</th><th>组别</th><th>条带名称</th><th>样本/时间点</th><th>主指标</th><th>数值</th><th>单位</th><th>动作</th></tr></thead><tbody>
      ${rows.map(row => {
        const cells = row.cells || {};
        const busy = deleting.has(cells.A?.value);
        return `<tr><th>${esc(cells.A?.value || row.row)}</th><td>${esc(cells.F?.value || '')}</td>
          <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-cell text-cell" data-grid-role="wb" data-cell="G${row.row}" data-type="text" value="${esc(cells.G?.value || '')}" aria-label="编辑组别"></td>
          <td>${esc(cells.AO?.value)}</td><td>${esc(cells.H?.value || '')}${cells.I?.value ? ` · ${esc(cells.I.value)}` : ''}</td>
          <td>${esc(cells.V?.value || '')}</td>
          <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-cell" data-grid-role="wb" data-cell="W${row.row}" data-type="number" value="${esc(cells.W?.value ?? '')}" aria-label="编辑指标值"></td>
          <td>${esc(cells.T?.value || '')}</td><td><button class="btn btn-danger-ghost btn-xs" data-delete-measure="${esc(cells.A?.value || '')}" ${busy ? 'disabled' : ''}>${busy ? '删除中…' : '删除'}</button></td></tr>`;
      }).join('')}</tbody></table></div>`;
  }
  function imagePreviewGeometry() {
    const summary = state.image?.summary || {};
    const width = Number(state.image?.previewWidth || summary.width || 0);
    const height = Number(state.image?.previewHeight || summary.height || 0);
    const sourceWidth = Number(summary.width || width);
    const sourceHeight = Number(summary.height || height);
    // Rotation is applied to a derived pixel image by the runtime. Canvas/ROI
    // coordinates therefore address the displayed pixels directly.
    return { width, height, sourceWidth: width, sourceHeight: height, rotation: 0,
      rotationDeg: Number(state.image?.previewRotation || 0) };
  }
  function resetImageContext() {
    cancelDrag();
    anchor = null;
    imageEpoch++;
    rotationJob = null;
    openingImage = false;
    state.dragging = null;
    state.lastMeasurement = null;
    Object.assign(state.quant, { profile: null, activePeak: null, bandMetadata: {}, referencePeak: null,
      rotationDeg: 0, alignGrid: false, zoomScale: null, protein: '', scanning: false,
      addingGroup: false, moreGroupsOpen: false, addingBlot: false, laneTemplateNotice: '',
      wbConflict: null, wbPairModal: null, wbMeta: { wbBlots: [], wbSuggestedPairs: [], blotLaneTemplates: {} } });
    state.quant.profileRequestSeq++;
  }
  function profileMetadata() {
    const q = state.quant;
    for (const {number, group, label, included, laneIndex} of q.profile?.bands || []) {
      q.bandMetadata[number] = { group, label, included, laneIndex };
    }
    return { ...q.bandMetadata };
  }
  function inBatchMode() {
    return state.quant.mode === 'wb' && state.quant.wbMode === 'batch';
  }
  async function refreshProfile(boundaries) {
    const q = state.quant;
    if (!state.image || openingImage || rotationJob || !inBatchMode()) return null;
    const seq = ++q.profileRequestSeq;
    const bandMetadata = profileMetadata();
    q.scanning = true;
    syncWriteButton();
    try {
      const out = boundaries
        ? await call('image.profile_recompute', { profileId: q.profile.profileId,
          boundaries, bandMetadata, baseline: q.baseline, referencePeak: q.referencePeak })
        : await call('image.profile', { ...profileParams(), bandMetadata });
      if (seq !== q.profileRequestSeq) return null;
      const latest = profileMetadata();
      for (const b of out.bands) {
        Object.assign(b, latest[b.number] || {group: q.group});
        b.laneIndex = Number(latest[b.number]?.laneIndex || b.laneIndex || b.number);
      }
      applyLaneTemplateIfPresent(out.bands);
      q.profile = out;
      if (!out.bands.some(b => b.number === q.activePeak)) q.activePeak = out.bands[0]?.number ?? null;
      q.profileBoundaries = out.boundaries;
      if (out.bands.length && q.referencePeak != null && q.referencePeak > out.bands.length) setReference(null);
      return out;
    } catch (error) {
      if (seq === q.profileRequestSeq) q.profile = null;
      throw error;
    } finally {
      if (seq === q.profileRequestSeq) { q.scanning = false; syncWriteButton(); }
    }
  }
  function updatePeakHighlight(number) {
    state.quant.activePeak = number == null ? null : Number(number);
    const band = state.quant.profile?.bands?.find(item => Number(item.number) === Number(number));
    const box = $('peak-highlight'), g = imagePreviewGeometry();
    if (box) {
      if (!band) box.style.display = 'none';
      else {
        const {axis, roi} = state.quant.profile;
        const x = axis === 'x';
        box.style.display = 'block';
        box.style.left = `${(x ? band.left : roi.x) / g.width * 100}%`;
        box.style.top = `${(x ? roi.y : band.left) / g.height * 100}%`;
        box.style.width = `${(x ? band.right - band.left + 1 : roi.width) / g.width * 100}%`;
        box.style.height = `${(x ? roi.height : band.right - band.left + 1) / g.height * 100}%`;
      }
    }
    document.querySelectorAll('[data-profile-band]').forEach(node =>
      node.classList.toggle('is-active', Number(node.dataset.profileBand) === Number(number)));
  }
  function showRotation() {
    const q = state.quant, input = $('rotation-number');
    if (input && !input.dataset.editing) input.value = String(q.rotationDeg);
    const image = $('wb-image'), status = $('rotation-status');
    const delta = Number((q.rotationDeg - Number(state.image?.previewRotation || 0)).toFixed(6));
    if (image) image.style.transform = rotationJob && delta ? `rotate(${delta}deg)` : 'none';
    if (status) status.textContent = rotationJob ? '旋转预览 · 等待精确图像' : '原图只读 · ' + (state.image?.channel || q.channel);
    const reset = $('rotation-reset');
    if (reset) reset.disabled = q.rotationDeg === 0;
    $('image-frame')?.classList.toggle('show-align-grid', q.alignGrid);
    $('alignment-grid')?.setAttribute('aria-pressed', String(q.alignGrid));
    $('image-frame')?.setAttribute('aria-busy', String(!!rotationJob));
    syncWriteButton();
  }
  function rotateImage(angle, force = false, debounce = false) {
    const q = state.quant, target = Number(angle);
    if (!state.image || openingImage) return;
    if (!Number.isFinite(target) || Math.abs(target) > 360) {
      toast('请输入 −360° 至 360° 之间的角度');
      showRotation();
      return;
    }
    if (!force && target === q.rotationDeg) {
      showRotation();
      return rotationJob?.promise;
    }
    profileMetadata();
    q.profileRequestSeq++;
    q.scanning = false;
    q.rotationDeg = target;
    q.alignGrid = target !== 0;
    const job = rotationJob ||= { seq: 0, confirmed: state.image };
    job.seq++;
    showRotation();
    state.dragging = null;
    clearTimeout(job.timer);
    job.release?.();
    job.wait = debounce ? new Promise(resolve => {
      job.release = resolve;
      job.timer = setTimeout(resolve, 220);
    }) : null;
    job.promise ||= drainRotation(job);
    return job.promise;
  }
  async function drainRotation(job) {
    const q = state.quant;
    while (job === rotationJob) {
      const seq = job.seq;
      if (job.wait) await job.wait;
      if (job !== rotationJob || seq !== job.seq) continue;
      try {
        const image = await request('image.set_display', {rotationDeg: q.rotationDeg, padColor: q.padColor});
        if (job !== rotationJob) return;
        if (!image.previewDataURL) throw new Error(image.previewError?.message || '预览不可用');
        job.confirmed = image;
      } catch (error) {
        if (job !== rotationJob) return;
        toast(`旋转失败，保留 ${job.confirmed.previewRotation || 0}°。${error.message}`);
        if (seq === job.seq) {
          q.alignGrid = !!job.confirmed.previewRotation;
          q.padColor = job.confirmed.padColor || 'FFFFFF';
          q.polarity = q.padColor === 'FFFFFF' ? 'dark_bands' : 'bright_bands';
        }
      }
      if (seq !== job.seq) continue;
      rotationJob = null;
      const changed = state.image !== job.confirmed;
      if (state.image.originalSha256 !== job.confirmed.originalSha256) {
        q.profile = null;
        q.bandMetadata = {};
        q.referencePeak = null;
      }
      state.image = job.confirmed;
      if (changed && $('wb-image')) {
        $('wb-image').src = state.image.previewDataURL;
        applyImageZoom();
      }
      q.rotationDeg = Number(state.image.previewRotation || 0);
      if (changed) {
        profileMetadata();
        q.profile = null;
        q.points = [];
        state.roi = state.dragging = null;
        state.transwellMarkers = [];
        state.lastMeasurement = null;
      }
      showRotation();
      const epoch = imageEpoch;
      try {
        if (changed || !q.profile || q.profile.polarity !== q.polarity) await refreshProfile();
      } catch (error) {
        // call() displayed the scan error. The rotation itself succeeded.
        if (epoch === imageEpoch) toast('请重新扫峰后再写入');
      }
      if (epoch === imageEpoch && !rotationJob && state.scene === 'wb') renderWB(true);
      return;
    }
  }
  async function editProfileBoundaries(boundaries) {
    if (state.quant.profile && await refreshProfile(boundaries)) render();
  }
  function sourcePointToDisplay(x, y) {
    const g = imagePreviewGeometry();
    if (g.rotation === 90) return { x: g.sourceHeight - 1 - y, y: x };
    if (g.rotation === 180) return { x: g.sourceWidth - 1 - x, y: g.sourceHeight - 1 - y };
    if (g.rotation === 270) return { x: y, y: g.sourceWidth - 1 - x };
    return { x, y };
  }
  function displayPointToSource(x, y) {
    const g = imagePreviewGeometry();
    if (g.rotation === 90) return { x: y, y: g.sourceHeight - 1 - x };
    if (g.rotation === 180) return { x: g.sourceWidth - 1 - x, y: g.sourceHeight - 1 - y };
    if (g.rotation === 270) return { x: g.sourceWidth - 1 - y, y: x };
    return { x, y };
  }
  function displayEdgeToSource(x, y) {
    const g = imagePreviewGeometry();
    if (g.rotation === 90) return { x: y, y: g.sourceHeight - x };
    if (g.rotation === 180) return { x: g.sourceWidth - x, y: g.sourceHeight - y };
    if (g.rotation === 270) return { x: g.sourceWidth - y, y: x };
    return { x, y };
  }
  function displayRectToSource(x0, y0, x1, y1) {
    const g = imagePreviewGeometry();
    const corners = [[x0, y0], [x1, y0], [x0, y1], [x1, y1]].map(p => {
      const d = displayEdgeToSource(p[0], p[1]);
      return { x: d.x, y: d.y };
    });
    const left = Math.max(0, Math.min(g.sourceWidth - 1, Math.floor(Math.min(...corners.map(p => p.x)))));
    const top = Math.max(0, Math.min(g.sourceHeight - 1, Math.floor(Math.min(...corners.map(p => p.y)))));
    const right = Math.max(left + 1, Math.min(g.sourceWidth, Math.ceil(Math.max(...corners.map(p => p.x)))));
    const bottom = Math.max(top + 1, Math.min(g.sourceHeight, Math.ceil(Math.max(...corners.map(p => p.y)))));
    return { x: left, y: top, width: right - left, height: bottom - top };
  }
  function sourceRectToDisplay(roi) {
    if (!roi) return null;
    const g = imagePreviewGeometry();
    if (g.rotation === 90) return { x: g.sourceHeight - (roi.y + roi.height), y: roi.x, width: roi.height, height: roi.width };
    if (g.rotation === 180) return { x: g.sourceWidth - (roi.x + roi.width), y: g.sourceHeight - (roi.y + roi.height), width: roi.width, height: roi.height };
    if (g.rotation === 270) return { x: roi.y, y: g.sourceWidth - (roi.x + roi.width), width: roi.height, height: roi.width };
    return roi;
  }
  function applyImageZoom() {
    const viewport = $('canvas-viewport');
    const frame = $('image-frame');
    const img = $('wb-image');
    const g = imagePreviewGeometry();
    if (!viewport || !frame || !img || g.width <= 0 || g.height <= 0) return;
    const availableWidth = Math.max(1, Number(viewport.clientWidth) || 900);
    const availableHeight = Math.max(1, Number(viewport.clientHeight) || 360);
    const fitScale = Math.min(1, availableWidth / g.width, availableHeight / g.height);
    state.quant.fitScale = fitScale;
    const scale = Number(state.quant.zoomScale) > 0 ? state.quant.zoomScale : fitScale;
    const width = Math.max(1, Math.round(g.width * scale));
    const height = Math.max(1, Math.round(g.height * scale));
    img.draggable = false;
    img.style.width = `${width}px`;
    img.style.height = `${height}px`;
    img.style.maxWidth = 'none';
    img.style.maxHeight = 'none';
    frame.style.width = `${width}px`;
    frame.style.height = `${height}px`;
    frame.style.maxWidth = 'none';
    frame.style.margin = scale <= fitScale + 1e-6 ? 'auto' : '0';
    viewport.classList.toggle('is-zoomed', scale > fitScale + 1e-6);
  }
  function profileParams() {
    const q = state.quant;
    return { roi: state.roi || null, polarity: q.polarity, axis: q.profileAxis,
      smoothing: q.smoothing, sensitivity: q.sensitivity,
      minProminence: q.minProminence, minPeakDistance: q.minPeakDistance,
      baseline: q.baseline, referencePeak: q.referencePeak };
  }
  function profileSvg(profile) {
    if (!profile || !profile.smoothed?.length) return '<div class="profile-empty">拖框或点击“一键全图扫峰”开始密度曲线分析。</div>';
    const values = profile.smoothed, n = values.length;
    const width = 1200, height = 300, left = 48, right = 22, top = 42, bottom = 34;
    const plotW = width - left - right, plotH = height - top - bottom;
    const lo = Math.min(...values), hi = Math.max(...values), span = Math.max(1, hi - lo);
    const xAt = i => left + i / Math.max(1, n - 1) * plotW;
    const yAt = v => top + (hi - v) / span * plotH;
    const posAt = pos => Math.max(0, Math.min(n - 1, Number(pos) - Number(profile.positions?.[0] || 0)));
    const curve = values.map((v, i) => `${i ? 'L' : 'M'}${xAt(i).toFixed(2)},${yAt(v).toFixed(2)}`).join(' ');
    const rawValues = profile.raw?.length === n ? profile.raw : values;
    const rawCurve = rawValues.map((v, i) => `${i ? 'L' : 'M'}${xAt(i).toFixed(2)},${yAt(v).toFixed(2)}`).join(' ');
    const bands = profile.bands || [];
    const fills = bands.map((band, index) => {
      const a = posAt(band.left), b = Math.max(a + 1, posAt(band.right));
      const points = [];
      for (let i = a; i <= b; i++) points.push(`${xAt(i).toFixed(2)},${yAt(values[i]).toFixed(2)}`);
      const path = `M${xAt(a).toFixed(2)},${yAt(band.baselineStart).toFixed(2)} L${points.join(' L')} L${xAt(b).toFixed(2)},${yAt(band.baselineEnd).toFixed(2)} Z`;
      const mid = (a + b) / 2;
      return `<path class="profile-band-fill ${Number(state.quant.activePeak) === band.number ? 'is-active' : ''}" data-profile-band="${band.number}" d="${path}" fill="${['#3982df','#51a58d','#b482d4','#d28a52'][index % 4]}" fill-opacity=".23" stroke="none"><title id="peak-title-${band.number}">${esc(peakTitle(band))}</title></path><text class="profile-peak-label" x="${xAt(mid).toFixed(1)}" y="20" text-anchor="middle" data-profile-band="${band.number}">#${band.number} · ${fmt(band.netArea)}</text>
        <text id="peak-name-${band.number}" class="profile-peak-label" x="${xAt(mid).toFixed(1)}" y="35" text-anchor="middle" data-profile-band="${band.number}">${esc(peakName(band))}</text><path class="profile-baseline" d="M${xAt(a).toFixed(2)},${yAt(band.baselineStart).toFixed(2)} L${xAt(b).toFixed(2)},${yAt(band.baselineEnd).toFixed(2)}"/>`;
    }).join('');
    const cuts = (profile.boundaries || []).slice(1, -1).map(position => {
      const x = xAt(posAt(position));
      return `<line class="profile-split-line" data-profile-split="${position}" x1="${x}" y1="${top}" x2="${x}" y2="${height-bottom}"/><circle class="profile-split-handle" data-profile-split="${position}" cx="${x}" cy="${height-bottom+8}" r="5"/>`;
    }).join('');
    return `<svg class="profile-svg" data-profile-svg viewBox="0 0 ${width} ${height}" role="img" aria-label="WB 密度波峰与净面积"><rect data-profile-edit-surface x="${left}" y="${top}" width="${plotW}" height="${plotH}" fill="transparent"/><line x1="${left}" y1="${height-bottom}" x2="${width-right}" y2="${height-bottom}" stroke="var(--bd-strong)"/>${fills}<path class="profile-raw-curve" d="${rawCurve}"/><path class="profile-curve" d="${curve}"/>${cuts}<text x="${left}" y="${height-7}" class="profile-axis-label">${profile.positions?.[0] ?? 0} px</text><text x="${width-right}" y="${height-7}" text-anchor="end" class="profile-axis-label">${profile.positions?.[n-1] ?? n-1} px · ${esc(profile.axis)} 轴</text></svg>`;
  }

  function bands() { return state.quant.profile?.bands || []; }
  function includedBands() { return bands().filter(b => b.included !== false); }
  // One owner per captured pointer, including the canvas and Prism splitters.
  let dragLock = null;
  function beginDrag(e, owner, finish) {
    if (dragLock || (e.button != null && e.button !== 0)) return false;
    e.preventDefault();
    window.getSelection?.()?.removeAllRanges();
    dragLock = { id: e.pointerId, owner, finish };
    document.body.classList.toggle('drag-lock', true);
    try { owner.setPointerCapture?.(e.pointerId); }
    catch (_) { /* Document listeners still handle release and window blur. */ }
    return true;
  }
  function endDrag(e) {
    if (!dragLock || (e.pointerId != null && e.pointerId !== dragLock.id)) return;
    const { id, owner, finish } = dragLock;
    dragLock = null;
    document.body.classList.toggle('drag-lock', false);
    if (owner.hasPointerCapture?.(id)) owner.releasePointerCapture(id);
    finish(e.type === 'pointerup', e);
  }
  function cancelDrag() { if (dragLock) endDrag({type:'cancel'}); }
  for (const type of ['pointerup','pointercancel','lostpointercapture']) document.addEventListener(type, endDrag);
  window.addEventListener?.('blur', cancelDrag);
  document.addEventListener('mousedown', e => {
    if (dragLock && e.button === 0) e.preventDefault();
  }, true);
  document.addEventListener('selectstart', e => {
    if (dragLock) e.preventDefault();
  });

  let sweep = null, anchor = null;
  function setIncluded(b, value) {
    b.included = value;
    const box = $('include-' + b.number);
    if (box && box.checked !== value) box.checked = value;
  }
  function paintSweep(end) {
    const {first, initial, rows, targetChecked} = sweep;
    if (end === sweep.end) return;
    sweep.end = end;
    const lo = Math.min(first, end), hi = Math.max(first, end);
    rows.forEach((b, i) => {
      const inside = i >= lo && i <= hi;
      setIncluded(b, inside ? targetChecked : initial[i]);
      $('include-cell-' + b.number)?.classList.toggle('swept', inside);
    });
    syncWriteButton();
  }
  function moveSweep(e) {
    const {rows} = sweep;
    if (!Number.isFinite(e.clientY) || rows !== bands()) return;
    // Capture retargets events to the origin. Use live geometry even after scrolling.
    const end = rows.findIndex(b => e.clientY < $('include-cell-' + b.number).getBoundingClientRect().bottom);
    paintSweep(end < 0 ? rows.length - 1 : end);
  }
  function finishSweep(commit, event) {
    const {rows, start, initial} = sweep;
    if (commit && rows === bands()) {
      moveSweep(event);
      anchor = {rows, index:start};
    }
    sweep = null;
    rows.forEach((b,i) => {
      if (rows !== bands()) { b.included = initial[i]; return; }
      if (!commit) setIncluded(b, initial[i]);
      $('include-cell-' + b.number)?.classList.toggle('swept', false);
    });
    if (rows === bands()) syncWriteButton();
  }
  document.addEventListener('pointerdown', e => {
    const cell = e.target.closest('[data-include-cell]');
    if (!cell || e.button !== 0 || sweep || rotationJob || openingImage || state.quant.scanning) return;
    const rows = bands(), start = rows.findIndex(b => b.number === Number(cell.dataset.includeCell));
    if (start < 0 || !beginDrag(e, cell, finishSweep)) return;
    const initial = rows.map(b => b.included !== false);
    const first = e.shiftKey && anchor?.rows === rows ? anchor.index : start;
    sweep = {id:e.pointerId, rows, start, first, initial, targetChecked:!initial[start]};
    paintSweep(start);
  });
  document.addEventListener('pointermove', e => {
    if (!sweep || sweep.id !== e.pointerId) return;
    if (sweep.rows !== bands() || e.buttons === 0) return cancelDrag();
    e.preventDefault();
    moveSweep(e);
  });
  function syncWriteButton() {
    const busy = !!rotationJob || openingImage || state.quant.scanning;
    const editor = $('band-editor');
    if (editor) editor.disabled = busy;
    const button = $('profile-write'), count = includedBands().length;
    const all = $('include-all');
    if (all) {
      all.checked = count > 0 && count === bands().length;
      all.indeterminate = count > 0 && count < bands().length;
      all.disabled = busy || !bands().length;
    }
    if (!button) return;
    button.disabled = !count || busy || !!state.writingBatch;
    button.textContent = `批量写入全部选中波峰（${count} 条）`;
  }
  function groupNames() {
    return [...new Set(state.quant.groupList.split(/[,，、/／\s]+/u).filter(Boolean))];
  }
  function savedWbGroups() {
    return Array.isArray(state.userPresets?.wbGroups) && state.userPresets.wbGroups.length
      ? state.userPresets.wbGroups
      : [{ name: '对照组', color: '#1A5FA3', builtin: true }, { name: '实验组', color: '#0D7A5F', builtin: true }];
  }
  function groupChoices() {
    const adHoc = [...groupNames(), ...bands().map(b => b.group.trim()).filter(Boolean)];
    const saved = savedWbGroups().map(g => g.name);
    const out = [];
    const seen = new Set();
    // Keep MRU saved presets ordered first, surfacing any newly typed ad-hoc group names.
    const savedSet = new Set(saved.map(n => n.toLowerCase()));
    for (const name of adHoc) {
      if (!savedSet.has(name.toLowerCase()) && !seen.has(name.toLowerCase())) {
        seen.add(name.toLowerCase());
        out.push(name);
      }
    }
    for (const name of saved) {
      if (!seen.has(name.toLowerCase())) {
        seen.add(name.toLowerCase());
        out.push(name);
      }
    }
    return out;
  }
  function colorFor(group, choices) {
    const saved = savedWbGroups().find(g => g.name.toLowerCase() === String(group || '').trim().toLowerCase());
    if (saved && /^#[0-9a-fA-F]{6}$/.test(saved.color || '')) return saved.color;
    return `var(--viz-${Math.max(0, choices.indexOf(group.trim())) % 5 + 1})`;
  }
  function chips(choices) {
    const top = choices.slice(0, 5);
    return top.map(name => `<button type="button" class="group-chip" data-assign-group="${esc(name)}"
      style="--group-color:${colorFor(name, choices)}">${esc(name)}</button>`).join('');
  }
  function overflowGroupsHtml(choices) {
    const overflow = choices.slice(5);
    if (!overflow.length) return '';
    const savedMap = new Map(savedWbGroups().map(g => [g.name.toLowerCase(), g]));
    return `<button type="button" class="btn btn-sm" id="btn-more-groups" data-action="toggle-more-groups" aria-expanded="${state.quant.moreGroupsOpen ? 'true' : 'false'}">更多 (${overflow.length}) ▾</button>` +
      (state.quant.moreGroupsOpen ? `<div class="wb-more-pop" id="wb-more-pop">${overflow.map(name => {
        const meta = savedMap.get(name.toLowerCase());
        const canDel = meta && !meta.builtin;
        return `<span class="wb-more-item"><button type="button" class="group-chip" data-assign-group="${esc(name)}" style="--group-color:${colorFor(name, choices)}">${esc(name)}</button>${canDel ? `<button type="button" class="wb-group-del" data-delete-group="${esc(name)}" title="删除自定义分组">×</button>` : ''}</span>`;
      }).join('')}</div>` : '');
  }
  function refreshChoices() {
    const choices = groupChoices();
    const container = $('group-chips');
    if (container) {
      const html = chips(choices);
      // Replacing the pressed chip between blur and click cancels its click.
      if (container.dataset.choices !== html) {
        container.innerHTML = html;
        container.dataset.choices = html;
      }
    }
    for (const b of bands()) {
      const dot = $('dot-' + b.number);
      if (dot) dot.style.background = colorFor(b.group, choices);
    }
  }
  async function persistGroupTouch(name, color) {
    try {
      const out = await request('presets.wb_group', { action: 'upsert', name, color });
      if (out && Array.isArray(out.wbGroups)) state.userPresets = out;
    } catch (_) {}
  }
  async function assignGroupAndRemember(name) {
    const clean = String(name || '').trim();
    if (!clean) return;
    const rows = includedBands();
    const active = bands().find(b => b.number === state.quant.activePeak);
    if (!rows.length && active) rows.push(active);
    for (const b of rows) b.group = clean;
    state.quant.moreGroupsOpen = false;
    state.quant.addingGroup = false;
    await persistGroupTouch(clean);
    if (state.scene === 'wb' && state.quant.profile) render();
    else updateRows();
  }
  function peakName(b) {
    const chars = Array.from(b.label);
    return chars.length > 14 ? chars.slice(0, 13).join('') + '…' : b.label;
  }
  function peakTitle(b) {
    return `#${b.number} ${b.group} · ${b.label} · 净 AUC ${fmt(b.netArea)} · 总面积 ${fmt(b.totalArea)} · 峰高 ${fmt(b.peakHeight)}`;
  }
  function syncBand(b) {
    $('peak-title-' + b.number).textContent = peakTitle(b);
    $('peak-name-' + b.number).textContent = peakName(b);
  }
  function bandEditor(rows) {
    const q = state.quant, choices = groupChoices();
    const repeats = Array.from({length: Math.max(12, rows.length, q.repeats)}, (_, i) => i + 1);
    return `<div class="profile-groups">
      <label>组名列表<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="profile-group-list" value="${esc(q.groupList)}" placeholder="Ctrl, Low, Mid, High"></label>
      <label>每组重复数<select class="work-select" id="profile-repeats">
        <option value="0">自动均分</option>${options(repeats, q.repeats)}</select></label>
      <button class="btn btn-sm" data-action="assign-groups">按顺序分配分组</button>
      <label>蛋白/指标名<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="profile-protein" placeholder="如 CD146，可留空" value="${esc(q.protein)}"></label>
      <button class="btn btn-sm" data-action="name-bands">按组自动命名</button>
    </div>
    <div class="group-line">为纳入条带赋组（未勾选时应用于高亮条带）
      <span class="wb-group-more-wrap"><span id="group-chips">${chips(choices)}</span>
      <button type="button" class="btn btn-sm" id="btn-add-group" data-action="toggle-add-group">＋ 新增分组</button>
      ${q.addingGroup ? `<span class="wb-inline-pop"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="new-group-input" placeholder="输入新组名…" style="width:120px;height:26px"><button type="button" class="btn btn-primary btn-xs" data-action="confirm-add-group">添加</button><button type="button" class="btn btn-xs" data-action="cancel-add-group">取消</button></span>` : ''}
      ${overflowGroupsHtml(choices)}</span>
      <span class="wb-lane-tools" role="group" aria-label="泳道编号调整">
        <button type="button" class="btn btn-xs" id="btn-lane-down" data-action="lane-shift-down" title="所有泳道号整体减 1">泳道 −1</button>
        <button type="button" class="btn btn-xs" id="btn-lane-up" data-action="lane-shift-up" title="所有泳道号整体加 1">泳道 +1</button>
        <button type="button" class="btn btn-xs" id="btn-lane-renumber" data-action="lane-renumber" title="按 1..N 顺延重排">顺延重排</button>
      </span></div>
    ${q.laneTemplateNotice ? `<div class="wb-template-notice" id="wb-template-notice">${esc(q.laneTemplateNotice)}</div>` : ''}
    <div class="work-table-wrap"><table class="work-table band-table profile-band-table">
      <thead><tr><th><label><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="include-all">纳入</label></th><th>#</th><th>泳道</th><th>分组</th><th>条带名称</th>
        <th class="num" title="2D 扣基线净积分光密度 = 曲线净面积 × 选框纵向高度，与 ImageJ Net IntDen 同量级">净积分光密度 (ImageJ)</th><th class="num">占比 %</th><th>内参（可选）· 比值 ${q.referencePeak != null ? `<button type="button" class="btn btn-xs" id="btn-clear-ref" data-action="clear-reference">取消内参</button>` : '<span class="wb-ref-note">目的蛋白膜可不设</span>'}</th></tr></thead>
      <tbody>${rows.map(b => {
        const i = b.number, ref = q.referencePeak === i, lane = b.laneIndex || i;
        return `<tr data-profile-band="${i}" tabindex="0">
          <td id="include-cell-${i}" data-include-cell="${i}"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="include-${i}" type="checkbox" data-peak-include="${i}" aria-label="纳入第 ${i} 峰" ${b.included !== false ? 'checked' : ''}></td>
          <td>${i}</td>
          <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input wb-lane-input" id="lane-${i}" data-peak-lane="${i}" type="number" min="1" step="1" aria-label="第 ${i} 峰泳道号" value="${esc(lane)}"></td>
          <td><label class="band-group"><i id="dot-${i}" style="background:${colorFor(b.group, choices)}"></i>
            <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="group-${i}" data-peak-group="${i}" aria-label="第 ${i} 峰分组" value="${esc(b.group)}"></label></td>
          <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="label-${i}" data-peak-label="${i}" aria-label="第 ${i} 峰名称" value="${esc(b.label)}"></td>
          <td class="num" title="总面积 ${fmt(b.totalArea)} · 峰高 ${fmt(b.peakHeight)}">${fmt(b.netArea)}</td>
          <td class="num">${b.areaPct.toFixed(2)}</td>
          <td><button id="reference-${i}" data-reference="${i}" class="btn btn-xs" aria-pressed="${ref}">${ref ? '内参' : '设内参'}</button>
            <span id="ratio-${i}">${fmt(b.relativeRatio)}</span></td>
        </tr>`;
      }).join('') || '<tr><td colspan="8">暂无显著波峰，请调整选区或检峰参数。</td></tr>'}</tbody>
    </table></div>`;
  }
  function updateRows() {
    for (const b of bands()) {
      $('group-' + b.number).value = b.group;
      $('label-' + b.number).value = b.label;
      syncBand(b);
    }
    refreshChoices();
  }
  function assignGroups() {
    const rows = includedBands(), groups = groupNames(), n = state.quant.repeats;
    if (!groups.length || rows.length < groups.length) return toast('请填写组名，每组至少纳入一条条带');
    if (n && n * groups.length !== rows.length) {
      return toast(`${groups.length} 组 × ${n} 条与已纳入 ${rows.length} 条不匹配，原分组已保留`);
    }
    let cursor = 0;
    groups.forEach((group, i) => {
      const count = n || Math.floor(rows.length / groups.length) + Number(i < rows.length % groups.length);
      for (let j = 0; j < count; j++) rows[cursor++].group = group;
    });
    updateRows();
  }
  function nameBands() {
    const prefix = state.quant.protein.trim(), counts = new Map();
    const rows = includedBands();
    if (!rows.length || rows.some(b => !b.group.trim())) return toast('请先选中条带并填写组名');
    for (const b of rows) {
      const group = b.group.trim(), index = (counts.get(group) || 0) + 1;
      counts.set(group, index);
      b.label = [prefix, group, index].filter(Boolean).join('-');
    }
    updateRows();
  }
  function setReference(number) {
    const q = state.quant;
    const next = (number == null || number === 0 || q.referencePeak === number) ? null : Number(number);
    const ref = next != null ? bands().find(b => b.number === next) : null;
    q.referencePeak = ref ? ref.number : null;
    if (q.profile) q.profile.referencePeak = q.referencePeak;
    for (const b of bands()) {
      b.relativeRatio = ref && ref.netArea > 1e-12 ? b.netArea / ref.netArea : null;
      const button = $('reference-' + b.number);
      if (button) {
        button.setAttribute('aria-pressed', String(ref === b));
        button.textContent = ref === b ? '内参' : '设内参';
        $('ratio-' + b.number).textContent = ref ? fmt(b.relativeRatio) : '—';
      }
    }
    const clr = $('btn-clear-ref');
    if (clr) clr.hidden = q.referencePeak == null;
  }
  // ===== MAC-APP-09 / 09A (v2.12.1): Scheme B One-Page WB Notebook =====
  let nbSaveTimer = null;
  let nbDrag = null;
  let nbSplitDrag = null;
  let nbRoiDrag = null;
  let nbStripSeq = 1;
  const NB_BOX_LABELS = {
    brightfield_white_bg: '自动聚焦：白底膜',
    darkbox_bright_membrane: '自动聚焦：暗盒白膜',
    already_cropped: '已裁切条带',
  };
  function makeEmptyStrip(blotId, role, idx) {
    const id = `${blotId}-${role}-${idx}`;
    return {
      slotId: id, role, proteinName: '', denominatorSlotId: role === 'target' ? 'auto' : null,
      path: '', imageFile: '', originalSha256: '', channel: 'gray', rotationDeg: 0, padColor: 'FFFFFF',
      previewDataURL: '', previewWidth: 0, previewHeight: 0,
      fullPreviewDataURL: '', sourceWidth: 0, sourceHeight: 0,
      cropRoi: null, autoCropped: false, boxKind: 'already_cropped',
      roiZoom: 1, roiPanX: 0, roiPanY: 0, selectedSplit: null,
      profile: null,
      laneOffset: 0, expanded: false, polarity: 'dark_bands', baseline: 'local', smoothing: 3, sensitivity: 0.65,
    };
  }
  function computeContainRect(boxW, boxH, natW, natH) {
    const bw = Math.max(0, Number(boxW) || 0), bh = Math.max(0, Number(boxH) || 0);
    const nw = Number(natW) || 0, nh = Number(natH) || 0;
    if (!(bw > 0 && bh > 0 && nw > 0 && nh > 0)) return { left: 0, top: 0, width: bw, height: bh };
    const scale = Math.min(bw / nw, bh / nh);
    const width = nw * scale, height = nh * scale;
    return { left: (bw - width) / 2, top: (bh - height) / 2, width, height };
  }
  function nbStripRoiSpan(strip) {
    const p = strip?.profile || {};
    const axis = p.axis === 'y' ? 'y' : 'x';
    const r = p.roi || strip?.cropRoi || {
      x: 0, y: 0,
      width: Number(strip?.sourceWidth || p.width || strip?.previewWidth || 1),
      height: Number(strip?.sourceHeight || p.height || strip?.previewHeight || 1),
    };
    const start = axis === 'y' ? Number(r.y || 0) : Number(r.x || 0);
    const span = Math.max(1, axis === 'y' ? Number(r.height || 1) : Number(r.width || 1));
    return { axis, roi: r, start, span, end: start + span - 1 };
  }
  function nbStripImgXSpan(strip) {
    const r = strip?.profile?.roi || strip?.cropRoi || { x: 0, width: Number(strip?.sourceWidth || strip?.profile?.width || strip?.previewWidth || 1) };
    return { x0: Number(r.x || 0), w: Math.max(1, Number(r.width || 1)) };
  }
  function nbAlignBubblesToImage() {
    if (typeof document === 'undefined' || !document.querySelectorAll) return;
    document.querySelectorAll('.wb-nb-strip-canvas[data-nb-canvas]').forEach(canvas => {
      const slotId = canvas.dataset.nbCanvas;
      const hit = nbFindStrip(slotId);
      if (!hit) return;
      const stage = canvas.querySelector('.wb-nb-strip-stage');
      const img = canvas.querySelector('img');
      const layer = canvas.querySelector('.wb-nb-bubble-layer');
      if (!stage || !img || !layer) return;
      const box = stage.getBoundingClientRect?.();
      const natW = img.naturalWidth || hit.strip.previewWidth || 0;
      const natH = img.naturalHeight || hit.strip.previewHeight || 0;
      if (box?.width > 0 && box?.height > 0 && natW > 0 && natH > 0) {
        const rect = computeContainRect(box.width, box.height, natW, natH);
        const stagePad = Number(stage.offsetLeft || 0);
        layer.style.left = `${(stagePad + rect.left).toFixed(1)}px`;
        layer.style.width = `${rect.width.toFixed(1)}px`;
        layer.style.right = 'auto';
      }
    });
    document.querySelectorAll('.wb-nb-drawer-strip[data-nb-drawer-strip]').forEach(wrap => {
      const slotId = wrap.dataset.nbDrawerStrip;
      const hit = nbFindStrip(slotId);
      const img = wrap.querySelector('img');
      const overlay = wrap.querySelector('.wb-nb-strip-overlay');
      if (!hit || !img || !overlay) return;
      const box = wrap.getBoundingClientRect?.();
      const natW = img.naturalWidth || hit.strip.previewWidth || 0;
      const natH = img.naturalHeight || hit.strip.previewHeight || 0;
      if (box?.width > 0 && box?.height > 0 && natW > 0 && natH > 0) {
        const rect = computeContainRect(box.width, box.height, natW, natH);
        overlay.style.left = `${rect.left.toFixed(1)}px`;
        overlay.style.top = `${rect.top.toFixed(1)}px`;
        overlay.style.width = `${rect.width.toFixed(1)}px`;
        overlay.style.height = `${rect.height.toFixed(1)}px`;
        overlay.style.right = 'auto';
        overlay.style.bottom = 'auto';
      }
    });
  }
  function nbNextSplitBoundaries(strip, action, pos, replacePos = null) {
    const p = strip?.profile;
    if (!p) return [];
    const cur = (p.boundaries || []).map(Number).filter(Number.isFinite);
    const { start, end } = nbStripRoiSpan(strip);
    const lo = start + 2, hi = end - 2;
    const outer = [cur.length ? Math.min(...cur) : start, cur.length ? Math.max(...cur) : end];
    let inner = cur.slice(1, -1);
    if (action === 'add') {
      const clamped = Math.max(lo, Math.min(hi, Math.round(Number(pos))));
      if (inner.some(v => Math.abs(v - clamped) <= 2)) return cur;
      inner.push(clamped);
    } else if (action === 'delete') {
      const target = Number(pos);
      inner = inner.filter(v => Math.abs(v - target) > 0.5);
    } else if (action === 'move') {
      const target = Number(replacePos);
      const clamped = Math.max(lo, Math.min(hi, Math.round(Number(pos))));
      let moved = false;
      inner = inner.map(v => {
        if (!moved && Math.abs(v - target) <= 0.5) { moved = true; return clamped; }
        return v;
      });
    }
    return [...new Set([outer[0], ...inner, outer[1]])].sort((a, b) => a - b);
  }
  async function nbDeleteSplit(slotId, removeAt) {
    const hit = nbFindStrip(slotId);
    if (!hit?.strip?.profile) return;
    const next = nbNextSplitBoundaries(hit.strip, 'delete', removeAt);
    if (Number(hit.strip.selectedSplit) === Number(removeAt)) hit.strip.selectedSplit = null;
    await nbUpdateStrip(slotId, { boundaries: next });
  }
  async function nbAddSplit(slotId, pos) {
    const hit = nbFindStrip(slotId);
    if (!hit?.strip?.profile) return;
    const cur = hit.strip.profile.boundaries || [];
    const next = nbNextSplitBoundaries(hit.strip, 'add', pos);
    if (next.length === cur.length) return;
    hit.strip.selectedSplit = Math.round(Number(pos));
    ensureNotebook().selectedSplitSlotId = slotId;
    await nbUpdateStrip(slotId, { boundaries: next });
  }
  function nbApplyRoiTransform(slotId) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const world = document.querySelector?.(`[data-roi-world="${slotId}"]`);
    if (world) world.style.transform = `translate(${Number(hit.strip.roiPanX || 0).toFixed(1)}px, ${Number(hit.strip.roiPanY || 0).toFixed(1)}px) scale(${Number(hit.strip.roiZoom || 1).toFixed(3)})`;
    const lbl = document.querySelector?.(`[data-roi-zoom-label="${slotId}"]`);
    if (lbl) lbl.textContent = `${Number(hit.strip.roiZoom || 1).toFixed(1)}×`;
  }
  function nbSetRoiZoom(slotId, nextZoom, anchorX = null, anchorY = null) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const s = hit.strip;
    const prev = Math.max(1, Number(s.roiZoom || 1));
    const z = Math.max(1, Math.min(6, Math.round(Number(nextZoom) * 10) / 10));
    if (z === 1) { s.roiZoom = 1; s.roiPanX = 0; s.roiPanY = 0; }
    else {
      if (anchorX != null && anchorY != null) {
        const k = z / prev;
        s.roiPanX = anchorX - (anchorX - Number(s.roiPanX || 0)) * k;
        s.roiPanY = anchorY - (anchorY - Number(s.roiPanY || 0)) * k;
      }
      s.roiZoom = z;
    }
    nbApplyRoiTransform(slotId);
  }
  function makeEmptyBlot(idx) {
    const id = `blot-${idx}`;
    return {
      id, name: `第 ${idx} 块胶`, lanes: [],
      strips: [makeEmptyStrip(id, 'internal', 1), makeEmptyStrip(id, 'target', 1)],
    };
  }
  function ensureNotebook() {
    if (!state.wbNotebook || !Array.isArray(state.wbNotebook.blots) || !state.wbNotebook.blots.length) {
      const b1 = makeEmptyBlot(1);
      state.wbNotebook = {
        blots: [b1], activeBlotId: b1.id, activeBrushGroup: '对照组',
        normMode: 'fold_change_per_blot', controlGroup: '', mergeBlotIds: [b1.id],
        activeTargetKey: '', renamingSlotId: null, sendingToPrism: false,
        syncStatus: 'idle', advancedOpen: false, lastCopiedTsv: '',
      };
    }
    return state.wbNotebook;
  }
  function nbActiveBlot() {
    const nb = ensureNotebook();
    return nb.blots.find(b => b.id === nb.activeBlotId) || nb.blots[0];
  }
  function nbFindStrip(slotId) {
    const nb = ensureNotebook();
    for (const blot of nb.blots) {
      const strip = blot.strips.find(s => s.slotId === slotId);
      if (strip) return { blot, strip };
    }
    return null;
  }
  function nbEnsureLanesForCount(blot, count) {
    const n = Math.max(0, Math.min(24, Number(count) || 0));
    if (!n) return;
    if (!blot.lanes.length) {
      const half = Math.ceil(n / 2);
      blot.lanes = Array.from({ length: n }, (_, i) => ({
        laneIndex: i + 1, group: i < half ? '对照组' : '实验组', included: true,
      }));
    } else if (n > blot.lanes.length) {
      const lastGrp = blot.lanes[blot.lanes.length - 1]?.group || '实验组';
      for (let i = blot.lanes.length + 1; i <= n; i++) {
        blot.lanes.push({ laneIndex: i, group: lastGrp, included: true });
      }
    }
  }
  function nbStripBands(strip) {
    const bandItems = strip?.profile?.bands || [];
    const off = Number(strip?.laneOffset || 0);
    return bandItems.map(b => ({ ...b, laneIndex: Math.max(1, Number(b.laneIndex || b.number) + off) }));
  }
  function nbResolveDenom(blot, strip) {
    if (!strip || strip.role === 'internal') return null;
    if (strip.denominatorSlotId === 'none') return null;
    if (strip.denominatorSlotId && strip.denominatorSlotId !== 'auto') {
      const picked = blot.strips.find(s => s.slotId === strip.denominatorSlotId && s.path && s.profile);
      if (picked && picked.slotId !== strip.slotId) return picked;
    }
    return blot.strips.find(s => s.role === 'internal' && s.path && s.profile) || null;
  }
  function nbDefaultControl(groups) {
    if (!groups.length) return '';
    for (const c of ['对照组', 'ctrl', 'control', 'nc', 'mock']) {
      const hit = groups.find(g => g.trim().toLowerCase() === c.toLowerCase());
      if (hit) return hit;
    }
    return groups[0];
  }
  function nbComputeResults() {
    const nb = ensureNotebook();
    const activeBlot = nbActiveBlot();
    const selectedBlots = nb.blots.length > 1
      ? nb.blots.filter(b => nb.mergeBlotIds.includes(b.id))
      : [activeBlot];
    const targetNames = [...new Set(selectedBlots.flatMap(b =>
      b.strips.filter(s => s.role === 'target' && s.path && s.profile).map(s => (s.proteinName || s.imageFile || '目的蛋白').trim())))];
    if (!targetNames.length) {
      return { ok: false, targetNames: [], activeTarget: '', denomName: '', rows: [], groups: [], warnings: [], statusText: '请先放入条带图，放好即自动识别并计算', statusTone: 'idle', controlGroup: '', controlGroups: [], unit: '', tsv: '' };
    }
    const activeTarget = targetNames.includes(nb.activeTargetKey) ? nb.activeTargetKey : targetNames[0];
    nb.activeTargetKey = activeTarget;
    const rawRows = [];
    const warnings = [];
    let denomName = '';
    let hasDenom = false;
    let alignedCount = 0;
    let activeCount = 0;
    for (const blot of selectedBlots) {
      const tStrip = blot.strips.find(s => s.role === 'target' && s.path && s.profile && (s.proteinName || s.imageFile || '目的蛋白').trim() === activeTarget);
      if (!tStrip) continue;
      const dStrip = nbResolveDenom(blot, tStrip);
      const tBands = nbStripBands(tStrip);
      const dBands = dStrip ? nbStripBands(dStrip) : [];
      if (dStrip) {
        hasDenom = true;
        if (!denomName) denomName = (dStrip.proteinName || dStrip.imageFile || '内参').trim();
        if (tBands.length !== dBands.length) {
          warnings.push(`${blot.name}：「${activeTarget}」检出 ${tBands.length} 道，分母「${denomName}」有 ${dBands.length} 道，差 ${Math.abs(tBands.length - dBands.length)} 道`);
        }
      }
      const laneMap = new Map(blot.lanes.map(l => [Number(l.laneIndex), l]));
      const dMap = new Map(dBands.map(b => [Number(b.laneIndex), b]));
      for (const tb of tBands) {
        const laneInfo = laneMap.get(Number(tb.laneIndex)) || { laneIndex: tb.laneIndex, group: '对照组', included: true };
        const excluded = laneInfo.included === false;
        const db = dStrip ? dMap.get(Number(tb.laneIndex)) : null;
        if (dStrip && !db) {
          warnings.push(`${blot.name} 泳道 L${tb.laneIndex} 缺少分母「${denomName}」`);
          continue;
        }
        if (dStrip && !(Number(db.netArea) > 0)) {
          warnings.push(`${blot.name} 泳道 L${tb.laneIndex} 分母灰度 ≤ 0，已跳过`);
          continue;
        }
        alignedCount++;
        const rawRatio = dStrip ? Number(tb.netArea) / Number(db.netArea) : Number(tb.netArea);
        rawRows.push({
          blotId: blot.name, laneIndex: Number(tb.laneIndex), group: laneInfo.group || '对照组',
          excluded, targetProtein: activeTarget, targetValue: Number(tb.netArea),
          internalProtein: dStrip ? (dStrip.proteinName || dStrip.imageFile || '内参').trim() : '',
          internalValue: dStrip ? Number(db.netArea) : null,
          rawRatio, normalizedValue: rawRatio,
          targetImageFile: tStrip.imageFile || '', internalImageFile: dStrip?.imageFile || '',
        });
      }
    }
    const groupsAvail = [...new Set(rawRows.map(r => r.group))];
    const controlGroup = groupsAvail.includes(nb.controlGroup) ? nb.controlGroup : nbDefaultControl(groupsAvail);
    let errorMsg = '';
    const useFold = hasDenom && nb.normMode !== 'ratio';
    if (useFold && rawRows.length) {
      const blotNames = [...new Set(rawRows.map(r => r.blotId))];
      const ctrlMeans = {};
      for (const bn of blotNames) {
        const vals = rawRows.filter(r => r.blotId === bn && !r.excluded && r.group === controlGroup).map(r => r.rawRatio);
        if (!vals.length) { errorMsg = `${bn} 缺少未排除的对照组「${controlGroup}」样本，无法归 1`; break; }
        const m = vals.reduce((a, b) => a + b, 0) / vals.length;
        if (!(m > 0)) { errorMsg = `${bn} 对照组「${controlGroup}」均值为 0，无法归 1`; break; }
        ctrlMeans[bn] = m;
      }
      if (!errorMsg) {
        for (const r of rawRows) r.normalizedValue = r.rawRatio / ctrlMeans[r.blotId];
      }
    }
    const grouped = new Map();
    for (const r of rawRows) {
      if (r.excluded) continue;
      activeCount++;
      if (!grouped.has(r.group)) grouped.set(r.group, []);
      grouped.get(r.group).push(errorMsg ? r.rawRatio : r.normalizedValue);
    }
    const groups = [...grouped.entries()].map(([name, values]) => {
      const mean = values.reduce((a, b) => a + b, 0) / values.length;
      const sd = values.length > 1 ? Math.sqrt(values.reduce((a, v) => a + (v - mean) ** 2, 0) / (values.length - 1)) : 0;
      return { name, values, mean, sd, n: values.length };
    });
    const activeBlotTargets = activeBlot.strips.filter(s => s.role === 'target' && s.path && s.profile);
    const activeBlotDenom = nbResolveDenom(activeBlot, activeBlotTargets[0]);
    let statusText = '请先放入条带图，放好即自动识别并计算';
    let statusTone = 'idle';
    if (errorMsg) { statusText = `⚠️ ${errorMsg}`; statusTone = 'warn'; }
    else if (warnings.length) { statusText = `⚠️ ${warnings[0]}`; statusTone = 'warn'; }
    else if (activeBlotTargets.length && activeBlotDenom) {
      const tN = nbStripBands(activeBlotTargets[0]).length;
      const dN = nbStripBands(activeBlotDenom).length;
      statusText = `✅ 上下 ${activeCount}/${alignedCount} 泳道已对齐 · 结果已实时更新（${tN}/${dN}）`;
      statusTone = 'ok';
    } else if (activeBlotTargets.length) {
      statusText = `已检出 ${activeCount} 道（未放内参，当前显示 2D 净积分光密度）`;
      statusTone = 'ok';
    }
    const unit = !hasDenom ? 'intensity·px²' : (useFold ? '相对表达量（对照组=1）' : '比值（目的/内参）');
    const tsv = errorMsg ? '' : formatWbPairTsv(rawRows, false);
    return {
      ok: rawRows.length > 0 && !errorMsg, error: errorMsg, targetNames, activeTarget,
      hasDenom, denomName, useFold, rows: rawRows, groups, warnings, unit,
      controlGroup, controlGroups: groupsAvail, statusText, statusTone, tsv,
    };
  }
  function nbPreviewSvg(res) {
    if (!res.groups.length) {
      return '<div class="work-muted" style="font-size:12px">放入条带图后，这里将 0 延迟实时生成柱状+散点预览图</div>';
    }
    const W = 420, H = 230, L = 58, R = 16, T = 26, B = 42, pw = W - L - R, ph = H - T - B;
    const allVals = res.groups.flatMap(g => [...g.values, g.mean + g.sd, res.useFold ? 1.0 : 0]);
    const yMin = 0;
    let yMax = Math.max(...allVals, res.useFold ? 1.2 : 1) * 1.15;
    if (!(yMax > yMin)) yMax = 1;
    const y = v => T + (yMax - v) / (yMax - yMin) * ph;
    const slot = pw / Math.max(1, res.groups.length);
    const bw = Math.min(54, slot * 0.56);
    const choices = groupChoices();
    const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => yMin + (yMax - yMin) * f);
    const fmtTick = v => v >= 1e5 ? `${(v / 1e5).toFixed(1)}e5` : (v >= 100 ? v.toFixed(0) : Number(v.toPrecision(3)));
    const bars = res.groups.map((g, i) => {
      const cx = L + slot * (i + 0.5);
      const col = colorFor(g.name, choices);
      const bh = Math.max(0, y(0) - y(g.mean));
      const dots = g.values.map((v, k) => {
        const dx = (g.values.length > 1 ? ((k - (g.values.length - 1) / 2) / g.values.length) * Math.min(28, bw * 0.7) : 0);
        return `<circle cx="${(cx + dx).toFixed(1)}" cy="${y(v).toFixed(1)}" r="3.4" fill="${col}" stroke="#ffffff" stroke-width="0.9"/>`;
      }).join('');
      const eb = g.sd > 0 ? `<line x1="${cx}" y1="${y(g.mean)}" x2="${cx}" y2="${y(g.mean + g.sd)}" stroke="#172033" stroke-width="1.3"/><line x1="${cx - 6}" y1="${y(g.mean + g.sd)}" x2="${cx + 6}" y2="${y(g.mean + g.sd)}" stroke="#172033" stroke-width="1.3"/>` : '';
      return `<rect x="${(cx - bw / 2).toFixed(1)}" y="${y(g.mean).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${col}" fill-opacity="0.72" stroke="${col}" stroke-width="1.2"/>${eb}${dots}<text x="${cx}" y="${H - 22}" text-anchor="middle" font-size="11.5" font-weight="600" fill="currentColor">${esc(g.name)}</text><text x="${cx}" y="${H - 8}" text-anchor="middle" font-size="10" fill="var(--ink-3,#64748b)">n=${g.n}</text>`;
    }).join('');
    const refLine = res.useFold ? `<line x1="${L}" y1="${y(1).toFixed(1)}" x2="${W - R}" y2="${y(1).toFixed(1)}" stroke="#64748b" stroke-width="1" stroke-dasharray="4 3"/>` : '';
    const tickHtml = ticks.map(t => `<line x1="${L - 5}" y1="${y(t).toFixed(1)}" x2="${L}" y2="${y(t).toFixed(1)}" stroke="currentColor" stroke-width="1.1"/><text x="${L - 8}" y="${(y(t) + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="currentColor">${fmtTick(t)}</text>`).join('');
    const title = res.hasDenom ? `${res.activeTarget} / ${res.denomName}` : res.activeTarget;
    return `<svg class="wb-nb-preview-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title)} 实时预览柱状图">
      <text x="${(L + W - R) / 2}" y="16" text-anchor="middle" font-size="12.5" font-weight="700" fill="currentColor">${esc(title)}（${esc(res.unit)}）</text>
      ${refLine}${tickHtml}<line x1="${L}" y1="${T}" x2="${L}" y2="${H - B}" stroke="currentColor" stroke-width="1.3"/><line x1="${L}" y1="${H - B}" x2="${W - R}" y2="${H - B}" stroke="currentColor" stroke-width="1.3"/>${bars}</svg>`;
  }
  function nbSyncPayload(blot) {
    const laneMap = new Map(blot.lanes.map(l => [Number(l.laneIndex), l]));
    const strips = blot.strips.filter(s => s.path && s.profile).map(s => {
      const pname = (s.proteinName || s.imageFile || (s.role === 'internal' ? '内参' : '目的蛋白')).trim();
      const bands = nbStripBands(s).map(b => {
        const l = laneMap.get(Number(b.laneIndex)) || { group: '对照组', included: true };
        return { number: b.number, laneIndex: b.laneIndex, included: l.included !== false, group: l.group || '对照组', label: `${pname}-L${b.laneIndex}` };
      });
      return { slotId: s.slotId, proteinRole: s.role, proteinName: pname, bands };
    });
    return { blotId: blot.name, strips };
  }
  function nbScheduleSave() {
    const nb = ensureNotebook();
    nb.syncStatus = 'saving';
    if (nbSaveTimer) clearTimeout(nbSaveTimer);
    const projectId = state.project?.projectId;
    nbSaveTimer = setTimeout(async () => {
      nbSaveTimer = null;
      if (!state.project || state.project.projectId !== projectId) return;
      const blot = nbActiveBlot();
      const payload = nbSyncPayload(blot);
      if (!payload.strips.length) { nb.syncStatus = 'idle'; return; }
      try {
        const out = await request('wb_slot.sync_blot', payload);
        if (state.project?.projectId !== projectId) return;
        nb.syncStatus = 'saved';
        if (out.wbMeta) state.quant.wbMeta = out.wbMeta;
        if (out.grid) state.wbGrid = out.grid;
        if (out.stats) state.stats = out.stats;
        if (out.projectSaveStage) state.project.saveStage = out.projectSaveStage;
      } catch (_) {
        nb.syncStatus = 'error';
      }
    }, 320);
  }
  async function nbOpenStripImage(slotId, relPath) {
    const hit = nbFindStrip(slotId);
    if (!hit || !relPath) return;
    const { blot, strip } = hit;
    const out = await call('wb_slot.open', {
      slotId, path: relPath, channel: 'gray', rotationDeg: 0, padColor: strip.padColor || 'FFFFFF',
    });
    Object.assign(strip, {
      path: out.path, imageFile: out.imageFile, originalSha256: out.originalSha256,
      channel: out.channel, rotationDeg: out.rotationDeg, padColor: out.padColor,
      previewDataURL: out.previewDataURL, previewWidth: out.previewWidth, previewHeight: out.previewHeight,
      fullPreviewDataURL: out.fullPreviewDataURL || out.previewDataURL,
      sourceWidth: out.sourceWidth || out.previewWidth, sourceHeight: out.sourceHeight || out.previewHeight,
      cropRoi: out.cropRoi || null, autoCropped: !!out.autoCropped,
      boxKind: out.boxKind || 'already_cropped',
      polarity: out.profile?.polarity || strip.polarity,
      roiZoom: 1, roiPanX: 0, roiPanY: 0, selectedSplit: null,
      profile: out.profile, laneOffset: 0,
    });
    if (!strip.proteinName && out.inferredProtein?.proteinName) strip.proteinName = out.inferredProtein.proteinName;
    if (!strip.proteinName) strip.proteinName = strip.role === 'internal' ? 'GAPDH' : (out.imageFile || '目的蛋白').replace(/\.[^.]+$/, '');
    nbEnsureLanesForCount(blot, out.profile?.peakCount || 0);
    if (!ensureNotebook().mergeBlotIds.includes(blot.id)) ensureNotebook().mergeBlotIds.push(blot.id);
    nbScheduleSave();
    render();
  }
  async function nbUpdateStrip(slotId, patch) {
    const hit = nbFindStrip(slotId);
    if (!hit || !hit.strip.path) return;
    const { blot, strip } = hit;
    const out = await call('wb_slot.update', { slotId, ...patch });
    Object.assign(strip, {
      channel: out.channel, rotationDeg: out.rotationDeg, padColor: out.padColor,
      previewDataURL: out.previewDataURL, previewWidth: out.previewWidth, previewHeight: out.previewHeight,
      fullPreviewDataURL: out.fullPreviewDataURL || strip.fullPreviewDataURL || out.previewDataURL,
      sourceWidth: out.sourceWidth || strip.sourceWidth || out.previewWidth,
      sourceHeight: out.sourceHeight || strip.sourceHeight || out.previewHeight,
      cropRoi: 'cropRoi' in out ? (out.cropRoi || null) : strip.cropRoi,
      autoCropped: 'autoCropped' in out ? !!out.autoCropped : strip.autoCropped,
      boxKind: out.boxKind || strip.boxKind || 'already_cropped',
      profile: out.profile,
      polarity: out.profile?.polarity || strip.polarity,
      baseline: out.profile?.baseline || strip.baseline,
      smoothing: out.profile?.smoothing || strip.smoothing,
      sensitivity: out.profile?.sensitivity ?? strip.sensitivity,
    });
    if (patch.resetSplits) strip.selectedSplit = null;
    if (!blot.lanes.length) nbEnsureLanesForCount(blot, out.profile?.peakCount || 0);
    nbScheduleSave();
    render();
  }
  async function nbSendToPrism() {
    const nb = ensureNotebook();
    const res = nbComputeResults();
    if (!res.ok) return toast(res.error || '请先放入至少一张目的蛋白条带图并确保泳道对齐');
    if (nbSaveTimer) { clearTimeout(nbSaveTimer); nbSaveTimer = null; }
    nb.sendingToPrism = true;
    render();
    try {
      const selectedBlots = nb.blots.length > 1 ? nb.blots.filter(b => nb.mergeBlotIds.includes(b.id)) : [nbActiveBlot()];
      const syncBlots = selectedBlots.map(b => nbSyncPayload(b)).filter(p => p.strips.length);
      const targetSpecs = [];
      const seen = new Set();
      for (const blot of selectedBlots) {
        for (const s of blot.strips) {
          if (s.role !== 'target' || !s.path || !s.profile) continue;
          const tName = (s.proteinName || s.imageFile || '目的蛋白').trim();
          if (seen.has(tName)) continue;
          seen.add(tName);
          const dStrip = nbResolveDenom(blot, s);
          targetSpecs.push({ targetProtein: tName, internalProtein: dStrip ? (dStrip.proteinName || dStrip.imageFile || '内参').trim() : '' });
        }
      }
      const excludedKeys = [];
      for (const blot of selectedBlots) {
        for (const l of blot.lanes) {
          if (l.included === false) excludedKeys.push(`${blot.name}::${l.laneIndex}`);
        }
      }
      const out = await call('wb_slot.send_to_prism', {
        syncBlots, blotIds: selectedBlots.map(b => b.name),
        normalizationMode: res.hasDenom ? nb.normMode : 'ratio',
        controlGroup: res.controlGroup, excludedPairKeys: excludedKeys,
        targets: targetSpecs,
      });
      if (!out.ok) return toast('未能生成 Prism 图表，请检查条带对齐情况');
      state.scene = 'data';
      state.project = await call('project.summary');
      await prism.openTarget(out.firstGraphId ? 'graph' : 'table', out.firstGraphId || out.firstTableId, out.workspace);
      render();
      toast(`已送达 Prism：生成 ${out.created.length} 组数据表与发表级柱状图`);
    } finally {
      nb.sendingToPrism = false;
    }
  }
  function nbStripProfileSvg(strip) {
    const profile = strip.profile;
    if (!profile?.positions?.length) return '';
    const W = 680, H = 152, L = 40, R = 16, T = 22, B = 24;
    const xs = profile.positions, vals = profile.smoothed || [], raw = profile.raw || [];
    const maxV = Math.max(...vals, ...raw, 1), minX = xs[0], spanX = Math.max(1, xs[xs.length - 1] - minX);
    const sx = x => L + (x - minX) / spanX * (W - L - R);
    const sy = v => T + (1 - Math.max(0, v) / maxV) * (H - T - B);
    const smoothPath = vals.map((v, i) => `${i ? 'L' : 'M'}${sx(xs[i]).toFixed(1)},${sy(v).toFixed(1)}`).join(' ');
    const sel = strip.selectedSplit;
    const sid = esc(strip.slotId);
    const splits = (profile.boundaries || []).slice(1, -1).map(pos => {
      const px = sx(pos), isSel = sel != null && Math.abs(Number(sel) - Number(pos)) <= 0.5;
      return `<g class="wb-split-group ${isSel ? 'is-selected' : ''}" data-nb-split-group="${pos}" data-nb-slot="${sid}">
        <rect class="wb-split-hit" data-nb-split-drag="${pos}" data-nb-slot="${sid}" x="${(px - 10).toFixed(1)}" y="${T - 2}" width="20" height="${H - T - B + 4}"/>
        <line class="wb-split-line" x1="${px.toFixed(1)}" y1="${T}" x2="${px.toFixed(1)}" y2="${H - B}"/>
        <g class="wb-split-del" data-nb-split-del="${pos}" data-nb-slot="${sid}" role="button" aria-label="删除分割线">
          <circle class="wb-split-del-hit" cx="${px.toFixed(1)}" cy="${T - 10}" r="8"/>
          <text class="wb-split-del-x" x="${px.toFixed(1)}" y="${T - 10}">×</text>
        </g></g>`;
    }).join('');
    const labels = nbStripBands(strip).map(b =>
      `<text x="${sx((b.left + b.right) / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="10" fill="currentColor">${b.laneIndex}</text>`).join('');
    return `<div class="wb-nb-profile-wrap"><svg class="wb-nb-profile-svg" data-nb-profile-svg="${sid}" data-min-x="${minX}" data-max-x="${xs[xs.length - 1]}" viewBox="0 0 ${W} ${H}">
      <rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent" data-nb-surface="${sid}"/>
      <path d="${smoothPath}" fill="none" stroke="var(--accent,#1a5fa3)" stroke-width="1.8" pointer-events="none"/>
      <line class="wb-split-ghost" data-nb-ghost="${sid}" x1="${L}" y1="${T}" x2="${L}" y2="${H - B}" hidden/>
      ${splits}${labels}</svg></div>`;
  }
  function nbRoiEditorHtml(strip) {
    const sid = esc(strip.slotId);
    const srcW = Math.max(1, Number(strip.sourceWidth || strip.profile?.width || strip.previewWidth || 1));
    const srcH = Math.max(1, Number(strip.sourceHeight || strip.profile?.height || strip.previewHeight || 1));
    const boxMaxW = 760, boxMaxH = 400;
    const baseScale = Math.min(boxMaxW / srcW, boxMaxH / srcH);
    const baseW = Math.max(120, Math.round(srcW * baseScale));
    const baseH = Math.max(60, Math.round(srcH * baseScale));
    const roi = strip.cropRoi || { x: 0, y: 0, width: srcW, height: srcH };
    const bx = (roi.x / srcW * baseW).toFixed(1), by = (roi.y / srcH * baseH).toFixed(1);
    const bw = Math.max(6, roi.width / srcW * baseW).toFixed(1), bh = Math.max(6, roi.height / srcH * baseH).toFixed(1);
    const boxLabel = strip.cropRoi ? (strip.autoCropped ? (NB_BOX_LABELS[strip.boxKind] || '自动聚焦') : '已手动框选') : '当前全图';
    const zoom = Number(strip.roiZoom || 1), panX = Number(strip.roiPanX || 0), panY = Number(strip.roiPanY || 0);
    return `<div class="wb-nb-roi-wrap">
      <div class="wb-nb-roi-bar">
        <strong>原图放大框选</strong>
        <span class="wb-nb-crop-badge">${esc(boxLabel)}</span>
        <span class="work-muted">${srcW}×${srcH} px</span>
        <button type="button" class="btn btn-xs" data-roi-zoom="${sid}|-0.5">−</button>
        <span class="wb-nb-roi-zoom-label" data-roi-zoom-label="${sid}">${zoom.toFixed(1)}×</span>
        <button type="button" class="btn btn-xs" data-roi-zoom="${sid}|0.5">+</button>
        <button type="button" class="btn btn-xs" data-roi-zoom="${sid}|reset">适应</button>
        <button type="button" class="btn btn-xs" data-nb-auto-crop="${sid}">重新自动定位</button>
        <button type="button" class="btn btn-xs" data-nb-reset-crop="${sid}">重置全图</button>
      </div>
      <div class="wb-nb-roi-viewport" data-roi-viewport="${sid}" data-base-w="${baseW}" data-base-h="${baseH}" data-src-w="${srcW}" data-src-h="${srcH}">
        <div class="wb-nb-roi-world" data-roi-world="${sid}" style="width:${baseW}px;height:${baseH}px;transform:translate(${panX.toFixed(1)}px,${panY.toFixed(1)}px) scale(${zoom.toFixed(3)})">
          <img draggable="false" src="${strip.fullPreviewDataURL || strip.previewDataURL}" alt="原图框选预览" style="width:${baseW}px;height:${baseH}px">
          <div class="wb-nb-roi-box" data-roi-box="${sid}" style="left:${bx}px;top:${by}px;width:${bw}px;height:${bh}px">
            <span class="wb-nb-roi-handle" data-roi-handle="nw" data-roi-slot="${sid}"></span>
            <span class="wb-nb-roi-handle" data-roi-handle="ne" data-roi-slot="${sid}"></span>
            <span class="wb-nb-roi-handle" data-roi-handle="sw" data-roi-slot="${sid}"></span>
            <span class="wb-nb-roi-handle" data-roi-handle="se" data-roi-slot="${sid}"></span>
          </div>
        </div>
      </div>
      <div class="wb-nb-split-hint">滚轮缩放（1×–6×）· 按住 Shift 拖动平移 · 在原图上拉框或拖蓝框四角微调</div>
    </div>`;
  }
  function nbStripOverlayHtml(strip) {
    const profile = strip.profile;
    if (!profile?.boundaries?.length) return '';
    const { start, span } = nbStripRoiSpan(strip);
    const sid = esc(strip.slotId);
    const sel = strip.selectedSplit;
    const lines = (profile.boundaries || []).slice(1, -1).map(pos => {
      const pct = Math.max(0, Math.min(100, (Number(pos) - start) / span * 100));
      const isSel = sel != null && Math.abs(Number(sel) - Number(pos)) <= 0.5;
      return `<div class="wb-nb-strip-overlay-line ${isSel ? 'is-selected' : ''}" data-nb-split-drag="${pos}" data-nb-slot="${sid}" style="left:${pct.toFixed(2)}%"><button type="button" class="wb-nb-strip-overlay-del" data-nb-split-del="${pos}" data-nb-slot="${sid}" aria-label="删除分割线">×</button></div>`;
    }).join('');
    return `<div class="wb-nb-strip-overlay" data-nb-strip-overlay="${sid}" data-min-x="${start}" data-span-x="${span}"><div class="wb-nb-strip-ghost" data-nb-strip-ghost="${sid}" hidden></div>${lines}</div>`;
  }
  function nbStripCardHtml(blot, strip, images, res, denomCandidates) {
    const isInternal = strip.role === 'internal';
    const roleTag = isInternal ? '内参（分母 · 可选）' : '目的蛋白（分子）';
    const slotId = esc(strip.slotId);
    const loaded = !!(strip.path && strip.profile);
    const dStrip = nbResolveDenom(blot, strip);
    const tBands = nbStripBands(strip);
    const dBands = dStrip ? nbStripBands(dStrip) : [];
    const mismatch = !isInternal && loaded && dStrip && tBands.length !== dBands.length;
    const laneMap = new Map(blot.lanes.map(l => [Number(l.laneIndex), l]));
    const rowByLane = new Map((res.rows || []).filter(r => r.blotId === blot.name && r.targetProtein === (strip.proteinName || strip.imageFile || '目的蛋白').trim()).map(r => [Number(r.laneIndex), r]));
    const canRemove = !isInternal || loaded;
    const isRenaming = ensureNotebook().renamingSlotId === strip.slotId;
    const nameHtml = isRenaming
      ? `<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input wb-nb-rename-input" id="nb-rename-input" data-nb-rename="${slotId}" value="${esc(strip.proteinName)}">`
      : `<span class="wb-nb-prot-name" data-nb-dbl-rename="${slotId}" title="双击改名">${esc(strip.proteinName || (isInternal ? '未命名内参' : '未命名目的蛋白'))}</span>`;
    const fileOpts = `<option value="">从项目选择条带图…</option>${images.map(f => `<option value="${esc(f.path)}">${esc(f.path.split('/').pop())}</option>`).join('')}`;
    if (!loaded) {
      return `<div class="wb-nb-strip ${isInternal ? 'is-internal' : 'is-target'}" data-nb-strip="${slotId}">
        <div class="wb-nb-strip-hd"><div class="wb-nb-strip-meta"><span class="wb-nb-role-tag">${roleTag}</span></div></div>
        <div class="wb-nb-dropzone" data-nb-dropzone="${slotId}">
          <div>拖入、点击导入或从项目选择【${isInternal ? '内参' : '目的蛋白'}】条带图${isInternal ? '（如 GAPDH / β-Actin，可选）' : '（如 CD146）'}</div>
          <div class="wb-nb-dropzone-row">
            <select class="work-select" data-nb-pick-image="${slotId}" aria-label="选择${isInternal ? '内参' : '目的蛋白'}条带图">${fileOpts}</select>
            <button type="button" class="btn btn-sm" data-nb-import="${slotId}">从本机导入图片…</button>
          </div>
        </div></div>`;
    }
    const { x0: roiX, w: roiW } = nbStripImgXSpan(strip);
    const bubbles = tBands.map(b => {
      const rel = ((b.left + b.right) / 2 - roiX) / roiW;
      const pct = Math.max(1.5, Math.min(98.5, rel * 100));
      const excl = laneMap.get(Number(b.laneIndex))?.included === false;
      return `<span class="wb-nb-bubble ${excl ? 'is-excluded' : ''}" data-nb-bubble-lane="${b.laneIndex}" data-nb-rel="${rel.toFixed(4)}" style="left:${pct.toFixed(2)}%">${b.laneIndex}</span>`;
    }).join('');
    const valsHtml = tBands.map(b => {
      const excl = laneMap.get(Number(b.laneIndex))?.included === false;
      const pr = rowByLane.get(Number(b.laneIndex));
      let display = fmt(b.netArea);
      let isFc = false;
      if (!isInternal && pr && dStrip && res.ok) {
        display = res.useFold ? `${Number(pr.normalizedValue).toFixed(2)}×` : Number(pr.rawRatio).toFixed(3);
        isFc = true;
      } else if (!isInternal && !dStrip) {
        display = Math.round(b.netArea).toLocaleString('en-US');
      }
      return `<div class="wb-nb-val-chip ${excl ? 'is-excluded' : ''} ${isFc ? 'is-fc' : ''}"><span>L${b.laneIndex}</span><strong>${esc(display)}</strong></div>`;
    }).join('');
    const denomSelect = !isInternal ? `<select class="work-select" data-nb-denom="${slotId}" aria-label="选择分母条带" style="height:26px;font-size:11.5px">
      <option value="auto" ${strip.denominatorSlotId === 'auto' ? 'selected' : ''}>分母：默认内参</option>
      ${denomCandidates.filter(c => c.slotId !== strip.slotId).map(c => `<option value="${esc(c.slotId)}" ${strip.denominatorSlotId === c.slotId ? 'selected' : ''}>分母：${esc(c.proteinName || c.imageFile)}</option>`).join('')}
      <option value="none" ${strip.denominatorSlotId === 'none' ? 'selected' : ''}>不归一化（仅看灰度）</option></select>` : '';
    const quickChips = isInternal ? `<span class="wb-protein-chips">${WB_INTERNAL_PRESETS.map(p => `<button type="button" class="btn btn-xs" data-nb-preset-prot="${slotId}|${esc(p)}">${esc(p)}</button>`).join('')}</span>` : '';
    const cropBadge = strip.cropRoi ? `<span class="wb-nb-crop-badge">${esc(strip.autoCropped ? (NB_BOX_LABELS[strip.boxKind] || '自动聚焦') : '已框选')}</span>` : '';
    const laneGoal = Math.max(1, blot.lanes.length || tBands.length || 6);
    const drawer = strip.expanded ? `<div class="wb-nb-drawer" id="nb-drawer-${slotId}">
      ${nbRoiEditorHtml(strip)}
      <div class="wb-nb-drawer-bar">
        <span class="work-muted" style="font-size:11.5px">拉直旋转</span>
        <button type="button" class="btn btn-xs" data-nb-rot="${slotId}|-0.5">−0.5°</button>
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" step="any" min="-360" max="360" style="width:68px;height:24px" data-nb-rot-input="${slotId}" value="${esc(strip.rotationDeg)}">
        <button type="button" class="btn btn-xs" data-nb-rot="${slotId}|0.5">+0.5°</button>
        <button type="button" class="btn btn-xs" data-nb-rot="${slotId}|0">0°</button>
        <button type="button" class="btn btn-xs" data-nb-rot="${slotId}|-90">−90°</button>
        <button type="button" class="btn btn-xs" data-nb-rot="${slotId}|90">+90°</button>
        <span class="wb-lane-tools">
          <button type="button" class="btn btn-xs" data-nb-lane-shift="${slotId}|-1">泳道 −1</button>
          <button type="button" class="btn btn-xs" data-nb-lane-shift="${slotId}|1">泳道 +1</button>
          <button type="button" class="btn btn-xs" data-nb-lane-shift="${slotId}|reset">重置泳道</button>
        </span>
      </div>
      <div class="wb-nb-drawer-bar">
        <label class="work-muted" style="font-size:11.5px">极性 <select class="work-select" data-nb-opt="${slotId}|polarity"><option value="dark_bands" ${strip.polarity === 'dark_bands' ? 'selected' : ''}>深色条带（白底）</option><option value="bright_bands" ${strip.polarity === 'bright_bands' ? 'selected' : ''}>浅色条带（黑底）</option></select></label>
        <label class="work-muted" style="font-size:11.5px">基线 <select class="work-select" data-nb-opt="${slotId}|baseline"><option value="local" ${strip.baseline === 'local' ? 'selected' : ''}>局部基线</option><option value="global_min" ${strip.baseline === 'global_min' ? 'selected' : ''}>全局最低</option><option value="none" ${strip.baseline === 'none' ? 'selected' : ''}>不扣基线</option></select></label>
        <label class="work-muted" style="font-size:11.5px">灵敏度 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" min="0" max="1" step="0.05" style="width:62px;height:24px" data-nb-opt="${slotId}|sensitivity" value="${esc(strip.sensitivity)}"></label>
        <select class="work-select" data-nb-pick-image="${slotId}" style="margin-left:auto">${fileOpts.replace('从项目选择条带图…', '更换图片…')}</select>
        <button type="button" class="btn btn-xs" data-nb-toggle-drawer="${slotId}">收起</button>
      </div>
      <div class="wb-nb-split-toolbar">
        <span class="wb-nb-split-hint">点空白处加线 · 拖线微调 · 点顶部×/右键删线</span>
        <div class="wb-nb-split-actions">
          <button type="button" class="btn btn-xs" data-nb-equal-split="${slotId}|${laneGoal}">一键按当前 ${laneGoal} 孔均分</button>
          <button type="button" class="btn btn-xs" data-nb-reset-splits="${slotId}">恢复自动分割</button>
        </div>
      </div>
      <div class="wb-nb-strip-canvas"><div class="wb-nb-strip-stage wb-nb-drawer-strip" data-nb-drawer-strip="${slotId}"><img draggable="false" src="${strip.previewDataURL}" alt="${esc(strip.proteinName || strip.imageFile)} 放大分割视图">${nbStripOverlayHtml(strip)}</div></div>
      ${nbStripProfileSvg(strip)}
    </div>` : '';
    return `<div class="wb-nb-strip ${isInternal ? 'is-internal' : 'is-target'} ${mismatch ? 'is-mismatch' : ''}" data-nb-strip="${slotId}">
      <div class="wb-nb-strip-hd">
        <div class="wb-nb-strip-meta"><span class="wb-nb-role-tag">${roleTag}</span>${nameHtml}${cropBadge}${quickChips}
          <span class="work-muted" style="font-size:11.5px">${esc(strip.imageFile)} · ${tBands.length} 道 · ${Number(strip.rotationDeg || 0).toFixed(1)}°</span></div>
        <div class="wb-nb-strip-actions">${denomSelect}
          <button type="button" class="btn btn-sm" data-nb-toggle-drawer="${slotId}">${strip.expanded ? '收起微调' : '重新框选 / 微调条带'}</button>
          ${canRemove ? `<button type="button" class="btn btn-xs" data-nb-remove-strip="${slotId}" title="移除此条带">×</button>` : ''}</div>
      </div>
      ${mismatch ? `<div class="wb-nb-mismatch-banner">⚠️ 当前检出 ${tBands.length} 道，分母「${esc(dStrip.proteinName || dStrip.imageFile)}」有 ${dBands.length} 道（差 ${Math.abs(tBands.length - dBands.length)} 道）；点「重新框选 / 微调条带」即可增删分割线或平移泳道号。</div>` : ''}
      <div class="wb-nb-strip-canvas" data-nb-canvas="${slotId}"><div class="wb-nb-strip-stage ${strip.cropRoi ? '' : 'is-tight'}"><img id="nb-img-${slotId}" draggable="false" src="${strip.previewDataURL}" alt="${esc(strip.proteinName || strip.imageFile)}"></div><div class="wb-nb-band-strip"><div class="wb-nb-bubble-layer">${bubbles}</div></div></div>
      <div class="wb-nb-lane-values">${valsHtml}</div>
      ${drawer}
    </div>`;
  }
  function renderWbNotebook() {
    const nb = ensureNotebook();
    const blot = nbActiveBlot();
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const choices = groupChoices();
    const res = nbComputeResults();
    const modeTabLabels = { wb: 'WB', wound: '划痕', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    const modeTabs = Object.keys(modeTabLabels).map(mode => `<button class="mode-btn ${state.quant.mode === mode ? 'is-active' : ''}" data-quant-mode="${mode}">${modeTabLabels[mode]}</button>`).join('');
    const blotTabs = nb.blots.map(b => `<button type="button" class="wb-nb-blot-tab ${b.id === blot.id ? 'is-active' : ''}" data-nb-blot="${esc(b.id)}">${esc(b.name)}</button>`).join('');
    const loadedStrips = blot.strips.filter(s => s.path && s.profile);
    const brushChips = choices.slice(0, 5).map(name => `<button type="button" class="wb-nb-brush ${nb.activeBrushGroup === name ? 'is-active' : ''}" data-nb-brush="${esc(name)}" style="--group-color:${colorFor(name, choices)}"><i></i>${esc(name)}</button>`).join('');
    const lanesHtml = blot.lanes.length ? `<div class="wb-nb-lane-rail">${blot.lanes.map(l => {
      const excl = l.included === false;
      return `<div class="wb-nb-lane-card ${excl ? 'is-excluded' : ''}" data-nb-lane="${l.laneIndex}" style="--group-color:${colorFor(l.group, choices)}">
        <span class="wb-nb-lane-id">L${l.laneIndex}</span>
        <span class="wb-nb-lane-grp"><i></i>${esc(l.group)}</span>
        <button type="button" class="wb-nb-lane-toggle" data-nb-lane-toggle="${l.laneIndex}">${excl ? '已排除·恢复' : '排除本孔'}</button>
      </div>`;
    }).join('')}</div>` : '<div class="work-muted" style="font-size:12px">放入第一张条带图后，自动按检出条带数生成 L1…LN 上样孔位。</div>';
    const mergeBar = nb.blots.length > 1 ? `<div class="wb-nb-merge-bar"><span>合并重复胶（各胶各自归 1 后汇总）：</span>${nb.blots.map(b =>
      `<label style="display:inline-flex;align-items:center;gap:4px"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-nb-merge="${esc(b.id)}" ${nb.mergeBlotIds.includes(b.id) ? 'checked' : ''}>${esc(b.name)}</label>`).join('')}</div>` : '';
    const targetTabs = res.targetNames.length > 1 ? `<div class="wb-nb-target-tabs">${res.targetNames.map(tn =>
      `<button type="button" class="wb-nb-blot-tab ${tn === res.activeTarget ? 'is-active' : ''}" data-nb-target-tab="${esc(tn)}">${esc(tn)}</button>`).join('')}</div>` : '';
    const resRowsHtml = res.rows.map(r => `<tr class="${r.excluded ? 'is-excluded' : ''}">
      ${nb.blots.length > 1 ? `<td>${esc(r.blotId)}</td>` : ''}<td class="num">L${r.laneIndex}</td><td>${esc(r.group)}</td>
      <td class="num">${fmt(r.targetValue)}</td>${res.hasDenom ? `<td class="num">${fmt(r.internalValue)}</td><td class="num">${Number(r.rawRatio).toFixed(3)}</td>` : ''}
      <td class="num"><strong>${res.hasDenom && res.useFold && res.ok ? `${Number(r.normalizedValue).toFixed(2)}×` : (res.hasDenom ? Number(r.rawRatio).toFixed(3) : Math.round(r.targetValue).toLocaleString('en-US'))}</strong></td></tr>`).join('');
    const legacyRows = quantImageRows();
    const saveHint = nb.syncStatus === 'saving' ? ' · 正在自动保存…' : nb.syncStatus === 'saved' ? ' · 已自动存盘' : nb.syncStatus === 'error' ? ' · 自动存盘重试中' : '';
    $('stage').innerHTML = `<div class="work-content"><div class="quant-head"><div class="mode-seg">${modeTabs}</div><span class="pill p-info">一页式 WB 实验记录本 · ImageJ1 对齐</span></div>
      <div class="wb-nb" id="wb-notebook">
        <div class="wb-nb-topbar">
          <div class="wb-nb-blots">${blotTabs}<button type="button" class="btn btn-sm" id="nb-add-blot" data-action="nb-add-blot">＋ 加一块重复胶</button></div>
          <div class="wb-nb-top-right">
            <span class="wb-nb-status is-${res.statusTone}" id="nb-status">${esc(res.statusText + saveHint)}</span>
            <button type="button" class="btn btn-primary" id="nb-send-prism-top" data-action="nb-send-prism" ${res.ok && !nb.sendingToPrism ? '' : 'disabled'}>${nb.sendingToPrism ? '正在送达 Prism…' : '送到 Prism 精修与出图 →'}</button>
          </div>
        </div>
        <section class="wb-nb-card">
          <div class="wb-nb-sec-hd"><h3 class="wb-nb-sec-title"><span class="wb-nb-sec-step">1</span>上样顺序排布栏（整块胶共享）</h3>
            <div style="display:flex;align-items:center;gap:6px"><button type="button" class="btn btn-xs" data-action="nb-lane-dec">−1 孔</button><span class="work-muted" style="font-size:11.5px">${blot.lanes.length} 孔</span><button type="button" class="btn btn-xs" data-action="nb-lane-inc">+1 孔</button></div></div>
          <div class="wb-nb-brush-bar"><span>先选组别画笔，再点击或拖过下方孔位：</span><span id="group-chips">${brushChips}</span>
            <button type="button" class="btn btn-xs" id="btn-add-group" data-action="toggle-add-group">＋ 新增分组</button>
            ${state.quant.addingGroup ? `<span class="wb-inline-pop"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="new-group-input" placeholder="输入新组名…" style="width:110px;height:24px"><button type="button" class="btn btn-primary btn-xs" data-action="nb-confirm-add-group">添加</button><button type="button" class="btn btn-xs" data-action="cancel-add-group">取消</button></span>` : ''}
            ${overflowGroupsHtml(choices)}</div>
          ${lanesHtml}
        </section>
        <section class="wb-nb-card">
          <div class="wb-nb-sec-hd"><h3 class="wb-nb-sec-title"><span class="wb-nb-sec-step">2</span>条带贴纸区（上下垂直对齐，一眼看清）</h3>
            <span class="work-muted" style="font-size:11.5px">2D 净积分光密度已与 ImageJ1 1.54p 对齐</span></div>
          <div class="wb-nb-strips">${blot.strips.map(s => nbStripCardHtml(blot, s, images, res, loadedStrips)).join('')}</div>
          <div style="margin-top:10px"><button type="button" class="btn btn-sm" id="nb-add-target" data-action="nb-add-target">＋ 再贴一条同胶目的蛋白</button></div>
        </section>
        <section class="wb-nb-card">
          <div class="wb-nb-sec-hd"><h3 class="wb-nb-sec-title"><span class="wb-nb-sec-step">3</span>实时结果速览（0 延迟自动重算，无需手动写入）</h3>
            ${res.hasDenom ? `<div class="pux-sync-tabs" style="margin:0"><button type="button" class="pux-sync-tab ${nb.normMode !== 'ratio' ? 'is-active' : ''}" data-nb-norm="fold_change_per_blot">对照组均值归 1（推荐）</button><button type="button" class="pux-sync-tab ${nb.normMode === 'ratio' ? 'is-active' : ''}" data-nb-norm="ratio">纯比值（目的 ÷ 内参）</button></div>` : ''}</div>
          ${mergeBar}${targetTabs}
          ${res.hasDenom && nb.normMode !== 'ratio' && res.controlGroups.length > 1 ? `<div class="wb-nb-merge-bar"><span>归 1 基准对照组：</span><select class="work-select" id="nb-control-group" data-nb-control="1">${options(res.controlGroups, res.controlGroup)}</select></div>` : ''}
          ${res.error ? `<div class="error-line" style="margin-bottom:8px">${esc(res.error)}</div>` : ''}
          <div class="wb-nb-results-grid">
            <div class="work-table-wrap"><table class="wb-pair-table"><thead><tr>${nb.blots.length > 1 ? '<th>胶块</th>' : ''}<th class="num">泳道</th><th>分组</th><th class="num">目的灰度</th>${res.hasDenom ? '<th class="num">分母灰度</th><th class="num">比值</th>' : ''}<th class="num">${res.hasDenom && res.useFold ? '相对表达量' : (res.hasDenom ? '比值' : '净积分光密度')}</th></tr></thead>
              <tbody>${resRowsHtml || `<tr><td colspan="${nb.blots.length > 1 ? 7 : 6}">尚未载入目的蛋白条带图</td></tr>`}</tbody></table></div>
            <div class="wb-nb-preview-box">${nbPreviewSvg(res)}</div>
          </div>
          <div class="wb-nb-cta-bar">
            <span class="work-muted" style="font-size:11.5px">${res.ok ? `共 ${res.rows.filter(r => !r.excluded).length} 个有效泳道 · ${esc(res.unit)}` : '放入条带图后即可一键导出或送进 Prism'}</span>
            <div class="wb-nb-cta-actions">
              <button type="button" class="btn" id="nb-copy-tsv" data-action="nb-copy-tsv" ${res.ok ? '' : 'disabled'}>复制完整数据（贴进 Excel）</button>
              <button type="button" class="btn" id="nb-send-prism" data-action="nb-send-prism" ${res.ok && !nb.sendingToPrism ? '' : 'disabled'}>${nb.sendingToPrism ? '正在送达 Prism…' : '送到 Prism 精修与出图 →'}</button>
            </div>
          </div>
        </section>
        <details class="wb-nb-advanced" id="wb-nb-advanced" ${nb.advancedOpen ? 'open' : ''}>
          <summary>高级与兼容工具（单框精测 / 历史原始记录 · ${legacyRows.length} 条）</summary>
          <div class="wb-nb-advanced-body">
            <div class="work-actions"><button type="button" class="btn btn-sm" id="nb-open-legacy" data-action="nb-open-legacy">打开旧版单图精测台（兼容）</button></div>
            ${legacyRows.length ? quantRowsHtml(legacyRows) : '<p class="work-muted">暂无历史原始测量记录。</p>'}
          </div>
        </details>
      </div></div>`;
    if (typeof document.querySelectorAll === 'function') {
      document.querySelectorAll('.wb-nb-strip-stage img').forEach(img => {
        if (!img.complete) img.addEventListener?.('load', nbAlignBubblesToImage, { once: true });
      });
    }
    nbAlignBubblesToImage();
    if (nb.renamingSlotId) {
      const inp = $('nb-rename-input');
      if (inp) { inp.focus(); inp.select?.(); }
    }
  }
  function wbBlotSummaryHtml() {
    const meta = currentWbMeta(), blots = meta.wbBlots || [], pairs = meta.wbSuggestedPairs || [];
    if (!blots.length) return '';
    return `<details class="wb-blot-summary" open id="wb-blot-summary"><summary>膜组配对概览（${blots.length} 个膜组 · ${pairs.length} 组可配对）</summary>
      ${blots.map(b => `<div class="wb-blot-card"><div class="wb-blot-card-hd"><span>${esc(b.blotId)}</span>
        <span class="work-muted">${(b.proteins || []).length} 个蛋白</span></div>
        <div class="wb-blot-proteins">${(b.proteins || []).map(p =>
          `<span class="wb-prot-pill ${p.proteinRole === 'internal' ? 'is-internal' : ''}">${p.proteinRole === 'internal' ? '内参' : '目的'} · ${esc(p.proteinName)} (${p.count} 泳道)</span>`).join('')}</div></div>`).join('')}
      <div class="work-actions" style="margin-top:8px"><button type="button" class="btn btn-primary btn-sm" id="btn-open-wb-pair" data-action="open-wb-pair" ${pairs.length ? '' : 'disabled'}>计算表达量 → 导入 Prism</button></div>
    </details>`;
  }
  function wbConflictModalHtml() {
    const c = state.quant.wbConflict;
    if (!c) return '';
    return `<div class="wb-modal-backdrop" id="wb-conflict-backdrop"><div class="wb-modal is-compact" role="dialog" aria-modal="true" aria-label="重测冲突确认">
      <div class="wb-modal-hd"><h3>检测到重复蛋白记录</h3><button type="button" class="btn btn-xs" data-action="wb-conflict-cancel">×</button></div>
      <p>${esc(c.message)}</p>
      <div class="wb-modal-ft">
        <button type="button" class="btn" data-action="wb-conflict-cancel">取消</button>
        <button type="button" class="btn" id="btn-conflict-new-blot" data-action="wb-conflict-new-blot">另存为「${esc(c.suggestedNewBlotId)}」</button>
        <button type="button" class="btn btn-primary" id="btn-conflict-replace" data-action="wb-conflict-replace">覆盖更新该蛋白（推荐）</button>
      </div></div></div>`;
  }
  function wbPairModalHtml() {
    const m = state.quant.wbPairModal;
    if (!m) return '';
    const meta = currentWbMeta(), allProts = [...new Set((meta.wbBlots || []).flatMap(b => (b.proteins || []).map(p => p.proteinName)))];
    const p = m.preview || {};
    const pairs = p.pairs || [], warnings = p.diagnostics?.warnings || [], groups = p.availableGroups || [];
    const thumbHtml = (p.targetThumbnailURL || p.internalThumbnailURL) ? `<div class="wb-pair-thumbs">
      ${p.targetThumbnailURL ? `<div class="wb-pair-thumb-row"><span class="wb-pair-thumb-label">目的蛋白 · ${esc(m.targetProtein)}（${esc(p.targetImageFile || '')}）</span><img src="${p.targetThumbnailURL}" alt="目的蛋白条带缩略图" draggable="false"></div>` : ''}
      ${p.internalThumbnailURL ? `<div class="wb-pair-thumb-row"><span class="wb-pair-thumb-label">内参/参照 · ${esc(m.internalProtein)}（${esc(p.internalImageFile || '')}）</span><img src="${p.internalThumbnailURL}" alt="内参条带缩略图" draggable="false"></div>` : ''}
    </div>` : '';
    const warnHtml = warnings.length ? `<div class="wb-pair-warn">${warnings.map(w => `<div>${esc(w)}</div>`).join('')}</div>` : '';
    const errHtml = p.error ? `<div class="error-line">${esc(p.error)}</div>` : '';
    const rowsHtml = pairs.map(r => `<tr class="${r.excluded ? 'is-excluded' : ''}">
      <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-pair-toggle="${esc(r.pairKey)}" ${r.excluded ? '' : 'checked'} aria-label="纳入 ${esc(r.blotId)} 泳道 ${r.laneIndex}"></td>
      <td>${esc(r.blotId)}</td><td class="num">${r.laneIndex}</td><td>${esc(r.group)}</td>
      <td class="num">${fmt(r.targetValue)}</td><td class="num">${fmt(r.internalValue)}</td>
      <td class="num">${fmt(r.rawRatio)}</td><td class="num">${p.ok ? fmt(r.normalizedValue) : '—'}</td></tr>`).join('');
    return `<div class="wb-modal-backdrop" id="wb-pair-backdrop"><div class="wb-modal" role="dialog" aria-modal="true" aria-label="WB 跨条带内参配对预览">
      <div class="wb-modal-hd"><h3>WB 跨条带内参配对 · 表达量预览</h3><button type="button" class="btn btn-xs" data-action="close-wb-pair">×</button></div>
      <div class="wb-pair-controls">
        <label class="param-control">目的蛋白<select class="work-select" id="pair-target">${options(allProts, m.targetProtein)}</select></label>
        <label class="param-control">内参/参照蛋白<select class="work-select" id="pair-internal">${options(allProts, m.internalProtein)}</select></label>
        <label class="param-control">归一化方式<select class="work-select" id="pair-norm-mode">
          <option value="fold_change_per_blot" ${m.normalizationMode === 'fold_change_per_blot' ? 'selected' : ''}>按每张膜对照组归 1（推荐）</option>
          <option value="fold_change_global" ${m.normalizationMode === 'fold_change_global' ? 'selected' : ''}>全局对照组归 1</option>
          <option value="ratio" ${m.normalizationMode === 'ratio' ? 'selected' : ''}>原始比值（目的 ÷ 内参）</option></select></label>
        ${m.normalizationMode !== 'ratio' && groups.length ? `<label class="param-control">对照组<select class="work-select" id="pair-control">${options(groups, m.controlGroup || p.controlGroup)}</select></label>` : ''}
      </div>
      ${thumbHtml}${warnHtml}${errHtml}
      <div class="work-table-wrap"><table class="wb-pair-table"><thead><tr><th>纳入</th><th>膜组</th><th class="num">泳道</th><th>分组</th><th class="num">目的灰度</th><th class="num">内参灰度</th><th class="num">原始比值</th><th class="num">${m.normalizationMode === 'ratio' ? '比值' : '归 1 表达量'}</th></tr></thead>
      <tbody>${rowsHtml || '<tr><td colspan="8">暂无匹配泳道</td></tr>'}</tbody></table></div>
      <div class="wb-modal-ft">
        <button type="button" class="btn" id="btn-copy-pair-tsv" data-action="copy-pair-tsv" ${p.ok ? '' : 'disabled'}>复制配对明细（TSV）</button>
        <button type="button" class="btn" data-action="close-wb-pair">关闭</button>
        <button type="button" class="btn btn-primary" id="btn-import-wb-pair" data-action="import-wb-pair" ${p.ok ? '' : 'disabled'}>导入 Prism 工作台</button>
      </div></div></div>`;
  }
  function measurementResults() {
    const rows = quantImageRows(), last = state.lastMeasurement || {}, q = state.quant;
    const profile = q.profile, image = state.image;
    const metricCards = `<div class="metric-grid cols-3"><div class="metric-card"><div class="metric-label">面积 px²</div><div class="metric-value">${fmt(last.areaPx)}</div></div><div class="metric-card"><div class="metric-label">均值 / 峰 AUC</div><div class="metric-value">${fmt(last.primaryValue ?? last.mean)}</div></div><div class="metric-card"><div class="metric-label">峰数 / 净计数</div><div class="metric-value">${fmt(profile?.peakCount ?? last.cellCount)}</div></div><div class="metric-card"><div class="metric-label">峰面积占比</div><div class="metric-value">${fmt(last.peakAreaPct ?? last.healingRatePct ?? last.positiveAreaPct)}%</div></div><div class="metric-card"><div class="metric-label">旋转 / 通道</div><div class="metric-value">${Number(q.rotationDeg).toFixed(1)}° · ${esc(image?.channel || q.channel)}</div></div><div class="metric-card"><div class="metric-label">分组 · 内参比值</div><div class="metric-value">${esc(last.group || q.group)} · ${fmt(last.relativePeakRatio ?? last.ratio)}</div></div></div>`;
    return `<h3 class="work-title">实时指标</h3>${metricCards}${wbBlotSummaryHtml()}<h3 class="work-title result-table-title">测量结果表 · 直连第 2 步</h3><p class="work-muted">${esc(state.project.roles?.grayRecords || 'gray_records.xlsx')} · 记录先进入项目草稿；第 2 步按相同主指标计算统计。</p>${quantRowsHtml(rows)}`;
  }
  function renderWB(keepToolbar = false) {
    if (keepToolbar) cancelDrag();
    if (state.quant.wbLayout !== 'legacy' && state.quant.mode === 'wb') return renderWbNotebook();
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const image = state.image, geometry = imagePreviewGeometry(), q = state.quant;
    const points = q.points || [], displayPoints = points.map(p => sourcePointToDisplay(p.x, p.y));
    const shownRoi = sourceRectToDisplay(state.roi);
    const polygon = displayPoints.length >= 2 ? `<svg class="quant-overlay-svg" viewBox="0 ${0} ${geometry.width || 1} ${geometry.height || 1}" preserveAspectRatio="none"><polyline class="roi-polyline-draft" points="${displayPoints.map(p => `${p.x},${p.y}`).join(' ')}"/>${displayPoints.length >= 3 ? `<polygon class="roi-polygon" points="${displayPoints.map(p => `${p.x},${p.y}`).join(' ')}"/>` : ''}</svg>` : '';
    const rectOverlay = `<div class="roi-overlay" id="roi-overlay" style="display:${shownRoi ? 'block' : 'none'};left:${geometry.width && shownRoi ? shownRoi.x / geometry.width * 100 : 0}%;top:${geometry.height && shownRoi ? shownRoi.y / geometry.height * 100 : 0}%;width:${geometry.width && shownRoi ? shownRoi.width / geometry.width * 100 : 0}%;height:${geometry.height && shownRoi ? shownRoi.height / geometry.height * 100 : 0}%"></div>`;
    const highlight = '<div class="peak-highlight" id="peak-highlight" style="display:none"></div>';
    const markers = state.transwellMarkers.map(marker => { const p = sourcePointToDisplay(marker.x, marker.y); return `<span class="cell-marker ${marker.kind === 'manual-add' ? 'is-manual' : ''} ${marker.excluded ? 'is-deleted' : ''}" style="left:${geometry.width ? p.x / geometry.width * 100 : 0}%;top:${geometry.height ? p.y / geometry.height * 100 : 0}%">${marker.excluded ? '×' : marker.kind === 'manual-add' ? '+' : ''}</span>`; }).join('');
    const preview = image?.previewDataURL ? `<div class="img-canvas-mat"><div class="canvas-hud"><div class="canvas-tools">
      <button class="tool-btn ${q.tool === 'rect' ? 'is-active' : ''}" data-quant-tool="rect">▭ 选框</button>
      <button class="tool-btn ${q.tool === 'polygon' ? 'is-active' : ''}" data-quant-tool="polygon">⌁ 多边形</button>
      ${q.mode === 'transwell' ? `<button class="tool-btn ${q.tool === 'add-point' ? 'is-active' : ''}" data-quant-tool="add-point">+ 补点</button><button class="tool-btn ${q.tool === 'del-point' ? 'is-active' : ''}" data-quant-tool="del-point">× 删误判</button>` : ''}
      </div><div class="canvas-zoom"><button class="tool-btn" data-action="zoom-out">缩小</button><button class="tool-btn" data-action="zoom-in">放大</button><button class="tool-btn" data-action="zoom-fit">适配</button></div>
      <div class="rotation-stepper" role="group" aria-label="精细旋转">
        <button data-rotate-step="-0.5" aria-label="逆时针 0.5 度">−</button>
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="rotation-number" type="number" step="any" min="-360" max="360" value="${q.rotationDeg}" aria-label="旋转角度">
        <span>°</span><button data-rotate-step="0.5" aria-label="顺时针 0.5 度">+</button>
      </div>
      <button class="tool-btn" id="rotation-reset" data-rotate-step="0" ${q.rotationDeg ? '' : 'disabled'} title="复位">0°</button>
      <button class="tool-btn" id="alignment-grid" data-action="grid-toggle" aria-pressed="${q.alignGrid}" title="对齐参考网格线">网格</button>
      <button class="tool-btn" data-action="rotate-large-left">−90°</button>
      <button class="tool-btn" data-action="rotate-large-right">+90°</button>
      <span class="canvas-status" id="rotation-status">原图只读 · ${esc(image.channel || q.channel)}</span></div>
      <div class="canvas-viewport" id="canvas-viewport"><div class="image-frame ${q.alignGrid ? 'show-align-grid' : ''}" id="image-frame" data-tool="${esc(q.tool)}"><img id="wb-image" draggable="false" src="${image.previewDataURL}" alt="${esc(image.path || '项目图像')}">${rectOverlay}${highlight}${polygon}${markers}</div></div></div>` : `<div class="img-canvas-mat"><div class="canvas-viewport"><div class="error-line">${esc(image?.previewError?.message || '选择项目内 PNG、TIFF 或 JPG 图像；原图只读。')}</div></div></div>`;
    const modeTabLabels = { wb: 'WB', wound: '划痕', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    const modeTabs = Object.keys(modeTabLabels).map(mode => `<button class="mode-btn ${q.mode === mode ? 'is-active' : ''}" data-quant-mode="${mode}">${modeTabLabels[mode]}</button>`).join('');
    const wbMode = `<div class="mode-seg wb-mode-tabs"><button class="mode-btn ${q.wbMode === 'batch' ? 'is-active' : ''}" data-wb-measure-mode="batch">波峰批量测多条带</button><button class="mode-btn ${q.wbMode === 'single' ? 'is-active' : ''}" data-wb-measure-mode="single">单框精测</button><button class="mode-btn" type="button" data-action="nb-back-notebook">← 返回一页式记录本</button></div>`;
    const params = q.mode === 'wb' ? `<label class="param-control">背景均值<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-background" type="number" step="any" value="${esc(q.backgroundMean)}"></label><label class="param-control">内参积分密度<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-reference" type="number" step="any" value="${esc(q.referenceValue)}" placeholder="可留空"></label>` :
      q.mode === 'wound' ? `<label class="param-control">识别方式<select class="work-select" id="quant-wound-method"><option value="polygon" ${q.woundMethod === 'polygon' ? 'selected' : ''}>多边形 ROI</option><option value="threshold" ${q.woundMethod === 'threshold' ? 'selected' : ''}>ImageJ 阈值识别空白区</option></select></label><label class="param-control">阈值下限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-low" type="number" min="0" max="255" value="${esc(q.thresholdLow)}"></label><label class="param-control">阈值上限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-high" type="number" min="0" max="255" value="${esc(q.thresholdHigh)}"></label>` :
      q.mode === 'transwell' ? `<label class="param-control">阈值下限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-low" type="number" min="0" max="255" value="${esc(q.thresholdLow)}"></label><label class="param-control">阈值上限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-high" type="number" min="0" max="255" value="${esc(q.thresholdHigh)}"></label><label class="param-control">最小面积 px²<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-min-size" type="number" min="0" value="${esc(q.minSize)}"></label><label class="param-control">最大面积 px²<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-max-size" type="number" min="0" value="${esc(q.maxSize)}"></label>` :
      `<label class="param-control">阳性阈值下限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-low" type="number" min="0" max="255" value="${esc(q.thresholdLow)}"></label><label class="param-control">阳性阈值上限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-high" type="number" min="0" max="255" value="${esc(q.thresholdHigh)}"></label><label class="param-control">比例尺 μm/px<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-pixel-width" type="number" min="0.000001" step="any" value="${esc(q.pixelWidth)}"></label>`;
    const profile = q.profile;
    const profileControls = q.mode === 'wb' && q.wbMode === 'batch' ? `<section class="work-card profile-card"><div class="work-row profile-head"><div><h3 class="work-title">ImageJ Gel Lane Profile · Peak AUC</h3><p class="work-muted">${profile ? `${profile.peakCount} 个候选波峰 · ${esc(profile.axis)} 轴 · ${esc(profile.baseline)} 基线` : '默认反相：白底黑条带转为黑底高峰。拖框或全图扫峰。'}</p></div><div class="work-actions"><button class="btn" data-action="profile-scan">一键全图扫峰</button><button class="btn btn-primary" id="profile-write" data-action="profile-write" ${!profile?.bands?.length ? 'disabled' : ''}>批量写入全部选中波峰（${profile?.bands?.filter(b => b.included !== false).length || 0} 条）</button></div></div>
      <div class="profile-options"><label>条带极性<select id="profile-polarity" class="work-select"><option value="dark_bands" ${q.polarity === 'dark_bands' ? 'selected' : ''}>白底黑条带 · 反相 255−灰度</option><option value="bright_bands" ${q.polarity === 'bright_bands' ? 'selected' : ''}>黑底白条带 · 正向灰度</option></select></label><label>主轴<select id="profile-axis" class="work-select"><option value="auto" ${q.profileAxis === 'auto' ? 'selected' : ''}>按选框自动</option><option value="x" ${q.profileAxis === 'x' ? 'selected' : ''}>横向 · 按列均值</option><option value="y" ${q.profileAxis === 'y' ? 'selected' : ''}>纵向 · 按行均值</option></select></label><label>平滑<select id="profile-smoothing" class="work-select"><option value="1" ${q.smoothing === 1 ? 'selected' : ''}>关闭</option><option value="3" ${q.smoothing === 3 ? 'selected' : ''}>3 点</option><option value="5" ${q.smoothing === 5 ? 'selected' : ''}>5 点</option></select></label><label>灵敏度<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="profile-sensitivity" class="work-input" type="number" min="0" max="1" step="0.05" value="${esc(q.sensitivity)}"></label><label>最小突出度<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="profile-prominence" class="work-input" type="number" min="0" step="0.1" value="${esc(q.minProminence)}"></label><label>最小峰距 px<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="profile-distance" class="work-input" type="number" min="0" step="1" value="${esc(q.minPeakDistance)}"></label><label>封底基线<select id="profile-baseline" class="work-select"><option value="local" ${q.baseline === 'local' ? 'selected' : ''}>局部线性基线</option><option value="global_min" ${q.baseline === 'global_min' ? 'selected' : ''}>全局最低基线</option><option value="none" ${q.baseline === 'none' ? 'selected' : ''}>不扣基线</option></select></label></div>
      ${profileSvg(profile)}<p class="profile-tip">曲线点击峰区可联动画布；点击空白处添加谷底切点，点击虚线移除切点。面积按梯形法沿采样点积分，局部线性基线按端点直线扣除，不做亚像素拟合。</p>
      <fieldset id="band-editor" aria-label="条带分组与命名">${bandEditor(profile?.bands || [])}</fieldset>
      ${state.lastBatchWrite ? `<div class="status-line">最近批量写入 ${state.lastBatchWrite.count} 行 · <button class="btn btn-sm" data-action="profile-undo">撤销这批写入</button></div>` : ''}</section>` : '';
    const modeLabels = { wb: 'WB 定量', wound: '划痕', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    const wbBlotBar = q.mode === 'wb' ? `<div class="wb-blot-meta">
      <label class="meta-field">膜组 <select id="wb-blot-select" class="work-select">${options(blotChoices(), q.blotId)}</select></label>
      <button type="button" class="btn btn-xs" id="btn-add-blot" data-action="toggle-add-blot">＋ 新膜组</button>
      ${q.addingBlot ? `<span class="wb-inline-pop"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="new-blot-input" placeholder="如 膜组 2" style="width:100px;height:26px"><button type="button" class="btn btn-primary btn-xs" data-action="confirm-add-blot">确定</button><button type="button" class="btn btn-xs" data-action="cancel-add-blot">取消</button></span>` : ''}
      <span class="wb-role-seg" role="group" aria-label="条带角色">
        <button type="button" class="wb-role-btn ${q.proteinRole !== 'internal' ? 'is-active' : ''}" data-wb-role="target">目的蛋白</button>
        <button type="button" class="wb-role-btn ${q.proteinRole === 'internal' ? 'is-active' : ''}" data-wb-role="internal">内参</button>
      </span>
      <label class="meta-field">蛋白名 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="wb-protein-name" value="${esc(q.proteinName)}" placeholder="${q.proteinRole === 'internal' ? '如 GAPDH' : '如 CD146'}"></label>
      ${q.proteinRole === 'internal' ? `<span class="wb-protein-chips">${WB_INTERNAL_PRESETS.map(p => `<button type="button" class="btn btn-xs" data-preset-protein="${esc(p)}">${esc(p)}</button>`).join('')}</span>` : ''}
    </div>` : '';
    const content = `<div class="work-content"><div class="quant-head"><div class="mode-seg">${modeTabs}</div><span class="pill p-info">ImageJ1 1.54p · 离线分析</span></div>
      <div class="quant-meta-bar"><label class="meta-field">图像 ${fileSelect('wb-image-select', images, image?.path, 'image-select')}</label><button class="btn btn-sm" data-action="import-images">导入图片…</button><label class="meta-field">分组 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-group" value="${esc(q.group)}"></label><label class="meta-field">样本/视野 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-sample" value="${esc(q.sample)}"></label><label class="meta-field">时间点 <select id="quant-timepoint" class="work-select">${options(['0h','12h','24h','48h'], q.timepoint)}</select></label><label class="meta-field">通道 <select id="quant-channel" class="work-select">${options(['gray','r','g','b'], q.channel, {gray:'灰阶',r:'R',g:'G',b:'B'})}</select></label></div>${wbBlotBar}
      <div class="image-layout"><section class="work-card image-work-card"><div class="work-row"><div><h2 class="work-title">${modeLabels[q.mode]}</h2><p class="work-muted">${esc(image?.path || '尚未选择')} · 原图 SHA-256 ${esc(image?.originalSha256 || '—')}</p></div>${q.mode === 'wb' ? wbMode : ''}</div>${preview}
        ${q.mode === 'wb' && q.wbMode === 'single' ? `<div class="quant-param-grid">${params}</div><div class="work-actions"><button class="btn btn-primary" data-action="quant-measure" ${image?.previewDataURL ? '' : 'disabled'}>单框精测并追加记录</button></div>` : ''}
        ${q.mode !== 'wb' ? `<div class="quant-param-grid">${params}</div><div class="work-actions"><button class="btn btn-primary" data-action="quant-measure" ${image?.previewDataURL ? '' : 'disabled'}>${q.mode === 'wound' ? '计算划痕面积与愈合率' : q.mode === 'transwell' ? '保存当前视野计数' : '测量 ROI 并追加记录'}</button>${q.mode === 'transwell' ? '<button class="btn" data-action="quant-auto-count">ImageJ 一键数细胞</button>' : ''}${q.mode === 'if_ihc' ? '<button class="btn" data-action="quant-calibrate">应用比例尺标定</button>' : ''}</div>` : ''}
        <div class="status-line">拖动画布创建大选框；当前图像为从原图一次性派生的 ${Number(q.rotationDeg).toFixed(1)}° 预览。${esc(image?.precisionLimit || '')}</div></section>
      ${profileControls}<section class="work-card result-work-card">${measurementResults()}</section></div>${wbConflictModalHtml()}${wbPairModalHtml()}</div>`;
    // Keep the live stepper and any text being typed during the RPC.
    const stage = $('stage');
    if (keepToolbar && stage.querySelector?.('.canvas-hud')) {
      const next = document.createElement('div');
      next.innerHTML = content;
      for (const selector of ['.image-frame', '.image-work-card > .status-line',
                              '.profile-card', '.result-work-card']) {
        const replacement = next.querySelector(selector);
        if (replacement) stage.querySelector(selector)?.replaceWith(replacement);
      }
    } else {
      const top = stage.firstElementChild?.scrollTop || 0;
      stage.innerHTML = content;
      if (stage.firstElementChild) stage.firstElementChild.scrollTop = top;
    }
    setupImageDrag();
    showRotation();
    updatePeakHighlight(inBatchMode() ? q.activePeak : null);
    syncWriteButton();
    const profileChart = document.querySelector ? document.querySelector('[data-profile-svg]') : null;
    if (profileChart) profileChart.addEventListener('pointerover', event => {
      const item = event.target.closest('[data-profile-band]');
      if (item) updatePeakHighlight(Number(item.dataset.profileBand));
    });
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
        return `<td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-cell ${type === 'text' ? 'text-cell' : ''}" data-grid-role="${esc(role)}" data-cell="${esc(c + row.row)}" data-type="${esc(type)}" value="${esc(item.value)}" ${formula ? 'readonly title="公式单元格由工作簿引擎维护"' : ''}></td>`;
      }).join('')}</tr>`).join('')}
      </tbody></table></div>`;
  }
  const prism = window.createPrism({state, beginDrag, call, esc, $, render, showError, configureStats, toast});
  function renderData() {
    prism.render(legacyData);
  }
  function legacyData() {
    const books = selectFiles(['.xlsx']);
    const stats = {...state.stats};
    if (stats.prismSummary?.analysisId) {
      stats.result = stats.legacyResult;
      stats.error = stats.legacyError;
    }
    const result = stats.result || {};
    const values = result.values || {};
    const summary = stats.summary || {};
    const imageSource = stats.source === 'image';
    state.statsSource = stats.source || state.statsSource;
    const sourceTabs = `<div class="seg"><button class="seg-b ${imageSource ? 'is-active' : ''}" data-stats-source="image">图像定量结果（直连第 1 步）<span class="seg-count">${stats.imageRows?.length || 0}</span></button><button class="seg-b ${!imageSource ? 'is-active' : ''}" data-stats-source="workbook">实验组/对照组工作簿</button></div>`;
    const filters = imageSource ? `<div class="work-row" style="margin-top:10px"><label>模式 <select class="work-select" id="stats-mode">${options(stats.options?.modes || [], stats.mode, {wb:'WB',wound:'划痕',transwell:'Transwell',if_ihc:'IF/IHC'})}</select></label>
      <label>主指标 <select class="work-select" id="stats-metric">${options(stats.options?.metrics || [], stats.metric)}</select></label>
      ${(stats.options?.timepoints || []).length ? `<label>时间点 <select class="work-select" id="stats-timepoint">${options(stats.options.timepoints, stats.timepoint)}</select></label>` : ''}
      ${(stats.options?.channels || []).length > 1 ? `<label>通道 <select class="work-select" id="stats-channel">${options(stats.options.channels, stats.selection?.channel)}</select></label>` : ''}</div>` :
      `<div class="work-row" style="margin-top:10px"><label>工作簿 <select class="work-select" id="grid-role"><option value="experiment" ${state.gridRole === 'experiment' ? 'selected' : ''}>实验组工作簿</option><option value="control" ${state.gridRole === 'control' ? 'selected' : ''}>对照组工作簿</option></select></label>${fileSelect('grid-file', books, state.grid?.path, 'grid-file')}</div>`;
    const inputGrid = imageSource ? quantRowsHtml((state.grid?.rows || []).filter(row => row.cells?.F?.value && row.cells?.A?.value)) : gridHtml(state.grid, state.gridRole);
    const groups = (stats.groups || []).map(group => `<div class="metric-card"><div class="metric-label">${esc(group.name)} · n=${esc(group.n)}</div><div class="metric-value copy-text">${fmt(group.mean)} ± ${fmt(group.sd)}</div></div>`).join('');
    const anova = result.anova || {};
    const comparisons = result.multipleComparisons?.comparisons || [];
    const comparisonRows = comparisons.map(c => `<tr><td>${esc(c.groupA?.name || c.group1Name || c.group1 || '')} vs ${esc(c.groupB?.name || c.group2Name || c.group2 || '')}</td><td>${fmt(c.meanDifference ?? c.difference)}</td><td>${fmt(c.adjustedPValue ?? c.adjustedP)}</td></tr>`).join('');
    const statHead = result.method?.includes('anova') ? 'Prism 单因素 ANOVA' : '真实双样本 t 检验';
    const statCards = result.method?.includes('anova') ? `<div class="metric-grid cols-3"><div class="metric-card"><div class="metric-label">F (${esc(anova.dfBetween)}，${esc(anova.dfWithin)})</div><div class="metric-value copy-text">${fmt(values.fValue)}</div></div><div class="metric-card"><div class="metric-label">P 值</div><div class="metric-value copy-text">${values.pValue == null ? '—' : Number(values.pValue).toPrecision(12)}</div></div><div class="metric-card"><div class="metric-label">η²</div><div class="metric-value copy-text">${fmt(values.etaSquared)}</div></div></div>` :
      `<div class="metric-grid cols-3"><div class="metric-card"><div class="metric-label">t / df</div><div class="metric-value copy-text">${fmt(values.t)} / ${fmt(values.df)}</div></div><div class="metric-card"><div class="metric-label">P 值</div><div class="metric-value copy-text">${values.pValue == null ? '—' : Number(values.pValue).toPrecision(12)}</div></div><div class="metric-card"><div class="metric-label">均值差</div><div class="metric-value copy-text">${fmt(values.difference)}</div></div></div>`;
    return `<div class="work-content"><div class="work-grid"><section class="work-card"><h2 class="work-title">数据与统计</h2>${sourceTabs}${filters}
      <p class="work-muted">数据源：${imageSource ? 'gray_records.xlsx · ImageJ1 测量记录' : esc(state.grid?.path || '实验组/对照组工作簿')} · 仅编辑当前来源；更改后立即重算。</p>${inputGrid}</section>
      <aside class="work-card"><h3 class="work-title">${statHead}</h3>
        ${!imageSource && stats.summary?.groupCount === 2 ? `<label class="work-row work-muted"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="welch-toggle" ${stats.welch ? 'checked' : ''}> Welch 方差校正</label>` : ''}
        <div class="metric-grid cols-3">${groups}</div>${statCards}
        ${stats.error ? `<div class="error-line">${esc(stats.error.message || stats.error.reason)}；当前结果为空，不沿用旧 P 值。</div>` : ''}
        ${stats.svg || ''}
        ${result.method?.includes('anova') ? `<div class="analysis-details"><strong>组间两两比较（Holm 校正）</strong><table><thead><tr><th>组别</th><th>差值</th><th>调整后 P</th></tr></thead><tbody>${comparisonRows || '<tr><td colspan="3">无可报告比较</td></tr>'}</tbody></table></div>` : ''}
        <p class="status-line">${esc(result.methodLabel || result.method || '等待足够且同量纲的样本')} · ${imageSource ? `模式 ${esc(stats.mode || '—')} · 指标 ${esc(stats.metric || '—')} · 时间点 ${esc(stats.timepoint || '—')}` : '数据由 editors/grid 读取；Prism / StatsEngine 重算。'}</p>
      </aside></div></div>`;
  }
  function fmt(value) { return value == null || !Number.isFinite(Number(value)) ? '—' : Number(value).toPrecision(7); }
  function renderPaper() {
    const d = state.document;
    const paragraphs = d?.blocks || [];
    const paper = `<div class="doc-paper">${paragraphs.map(p => `<p class="doc-block" data-block-id="${esc(p.id)}">${esc(p.text)}</p>`).join('') || '<p class="work-muted">文档无段落或格式不在支持子集中。</p>'}</div>`;
    const refs = state.references?.entries || [];
    const citationList = (d?.citations || []).map(c => `<div class="file-item copy-text"><span>${esc(c.displayText || c.entryId)}</span><span class="work-muted">${esc(c.pageLabel || '')}</span></div>`).join('');
    const bibliography = (d?.bibliography || []).map(item => `<div class="file-item copy-text">${esc(typeof item === 'string' ? item : item.text)}</div>`).join('');
    const stats = state.stats?.result?.values || {};
    $('stage').innerHTML = `<div class="work-content"><div class="work-row" style="margin:0 0 10px"><strong>打开 DOCX</strong>${fileSelect('document-file', selectFiles(['.docx']), d?.path, 'document-file')}<span class="work-muted">${esc(d?.path || '无可读 DOCX')}</span></div><div class="work-grid ${state.splitPaper ? '' : 'is-solo'}">
      <section>${paper}<div class="work-actions"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="paper-text" placeholder="插入一段正文…"><button class="btn" data-action="document-insert">插入正文</button></div></section>
      ${state.splitPaper ? `<aside class="work-card"><h3 class="work-title">实时结果对照</h3><div class="metric-card"><div class="metric-label">动态 P 值</div><div class="metric-value copy-text">${stats.pValue == null || d?.dynamic?.stale ? '—' : Number(stats.pValue).toPrecision(12)}</div><div class="status-line paper-source-status">${d?.dynamic?.stale ? '当前分析样本不足或来源已变化；动态字段已标为待刷新。' : `版本 ${esc(d?.dynamic?.bindingVersion || d?.dynamic?.documentVersion || '—')} · 同步`}</div></div>
        <div class="metric-card" style="margin-top:8px"><div class="metric-label">冻结快照</div><div class="metric-value copy-text">${esc(d?.frozen?.display || '—')}</div><div class="status-line">${esc(d?.frozen?.bindingVersion || '固定版本')} · 显式升级前保持不变</div></div>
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
    const entryRows = entries.map(e => `<div class="file-item copy-text"><span>${esc(e.title || '无题')} · ${esc(e.year || '')}</span><span class="work-muted">${esc(e.entryId)}</span></div>`).join('');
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
    if (state.scene === 'data') return refreshActiveScene();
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
    applyImageZoom();
    const imagePoint = event => {
      const rect = img.getBoundingClientRect();
      const geometry = imagePreviewGeometry();
      if (!(rect.width > 0 && rect.height > 0 && geometry.width > 0 && geometry.height > 0)) return null;
      const displayX = Math.max(0, Math.min(geometry.width - 1,
        Math.floor((event.clientX - rect.left) * geometry.width / rect.width)));
      const displayY = Math.max(0, Math.min(geometry.height - 1,
        Math.floor((event.clientY - rect.top) * geometry.height / rect.height)));
      return { ...displayPointToSource(displayX, displayY), rect };
    };
    frame.addEventListener('pointerdown', event => {
      if (rotationJob || openingImage || (event.button != null && event.button !== 0)) return;
      event.preventDefault();
      if (state.quant.mode === 'transwell' && ['add-point', 'del-point'].includes(state.quant.tool)) return;
      if (state.quant.mode === 'wound' && state.quant.tool === 'polygon') return;
      const rect = img.getBoundingClientRect();
      const geometry = imagePreviewGeometry();
      if (!(rect.width > 0 && rect.height > 0 && geometry.width > 0 && geometry.height > 0)) {
        state.dragging = null;
        return;
      }
      const overlay = $('roi-overlay'), previous = overlay?.style.cssText;
      if (!beginDrag(event, frame, committed => {
        if (!committed && overlay) overlay.style.cssText = previous;
        state.dragging = null;
      })) return;
      state.dragging = { id: event.pointerId, startX: event.clientX, startY: event.clientY, rect, currentX: event.clientX, currentY: event.clientY };
    });
    frame.addEventListener('pointermove', event => {
      if (state.dragging?.id !== event.pointerId) return;
      if (event.buttons === 0) return cancelDrag();
      event.preventDefault();
      state.dragging.currentX = event.clientX;
      state.dragging.currentY = event.clientY;
      paintRoiPreview(img);
    });
    frame.addEventListener('pointerup', async event => {
      if (state.dragging?.id !== event.pointerId) return;
      const drag = state.dragging;
      endDrag(event);
      const r = drag.rect;
      const geometry = imagePreviewGeometry();
      if (!(r.width > 0 && r.height > 0 && geometry.width > 0 && geometry.height > 0)) return;
      const px = value => Math.max(0, Math.min(geometry.width, (value - r.left) * geometry.width / r.width));
      const py = value => Math.max(0, Math.min(geometry.height, (value - r.top) * geometry.height / r.height));
      const displayX0 = Math.max(0, Math.min(geometry.width - 1,
        Math.floor(Math.min(px(drag.startX), px(event.clientX)))));
      const displayY0 = Math.max(0, Math.min(geometry.height - 1,
        Math.floor(Math.min(py(drag.startY), py(event.clientY)))));
      const displayX1 = Math.max(displayX0 + 1,
        Math.min(geometry.width, Math.ceil(Math.max(px(drag.startX), px(event.clientX)))));
      const displayY1 = Math.max(displayY0 + 1,
        Math.min(geometry.height, Math.ceil(Math.max(py(drag.startY), py(event.clientY)))));
      const roi = displayRectToSource(displayX0, displayY0, displayX1, displayY1);
      const epoch = imageEpoch;
      if (openingImage || rotationJob) return;
      try { await call('image.roi', roi);
        if (epoch !== imageEpoch || rotationJob) return;
        state.roi = roi; render(); await refreshProfile(); render(); }
      catch (_) {}
    });
    frame.addEventListener('click', async event => {
      if (rotationJob || openingImage) return;
      if (state.quant.mode === 'wound' && (state.quant.tool === 'polygon' || state.quant.woundMethod === 'polygon')) {
        const point = imagePoint(event);
        if (!point) return;
        const prior = state.quant.points || [];
        if (prior.length >= 3 && Math.hypot(point.x - prior[0].x, point.y - prior[0].y) <= 3) {
          state.quant.polygonClosed = true;
          try { await call('image.roi', { kind: 'polygon', points: prior.map(p => [p.x, p.y]) }); } catch (_) {}
        } else {
          state.quant.points = [...prior, { x: point.x, y: point.y }];
          state.quant.polygonClosed = false;
        }
        render();
        return;
      }
      if (state.quant.mode === 'transwell' && ['add-point', 'del-point'].includes(state.quant.tool)) {
        event.preventDefault();
        const point = imagePoint(event);
        if (!point) return;
        const actionName = state.quant.tool === 'del-point' || event.button === 2 ? 'delete' : 'add';
        try {
          const out = await call('measurement.point', { action: actionName, x: point.x, y: point.y });
          state.transwellMarkers = out.markers || [];
          render();
        } catch (_) {}
      }
    });
    frame.addEventListener('dblclick', async event => {
      if (rotationJob || openingImage) return;
      if (state.quant.mode !== 'wound' || state.quant.points.length < 3) return;
      event.preventDefault();
      state.quant.polygonClosed = true;
      try { await call('image.roi', { kind: 'polygon', points: state.quant.points.map(p => [p.x, p.y]) }); } catch (_) {}
      render();
    });
    frame.addEventListener('contextmenu', async event => {
      if (rotationJob || openingImage) return;
      if (state.quant.mode !== 'transwell') return;
      event.preventDefault();
      const point = imagePoint(event);
      if (!point) return;
      try {
        const out = await call('measurement.point', { action: 'delete', x: point.x, y: point.y });
        state.transwellMarkers = out.markers || [];
        render();
      } catch (_) {}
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
    overlay.style.display = 'block';
  }
  async function openImage(path, channel = state.quant.channel) {
    const q = state.quant, sameFile = state.image?.path === path;
    const angle = sameFile ? q.rotationDeg : 0;
    const previous = state.image;
    if (sameFile) profileMetadata();
    else resetImageContext();
    const epoch = ++imageEpoch;
    rotationJob = null;
    q.profileRequestSeq++;
    q.scanning = false;
    openingImage = true;
    syncWriteButton();
    try {
      const image = await call('image.open', {path, channel, rotationDeg: angle, padColor: q.padColor});
      if (epoch !== imageEpoch) return;
      if (image.originalSha256 !== previous?.originalSha256) {
        q.bandMetadata = {};
        q.activePeak = null;
        q.referencePeak = null;
        if (q.mode === 'wb') {
          const guessed = inferProteinFromFilename(path);
          q.proteinRole = guessed.proteinRole;
          q.proteinName = guessed.proteinName;
        }
      }
      state.image = image;
      q.channel = channel;
      q.profile = null;
      state.roi = null;
      q.points = [];
      q.polygonClosed = false;
      state.transwellMarkers = [];
    } finally {
      if (epoch === imageEpoch) {
        openingImage = false;
        q.rotationDeg = Number(state.image?.previewRotation || 0);
        q.alignGrid = q.rotationDeg !== 0;
        render();
      }
    }
    if (epoch === imageEpoch && await refreshProfile()) render();
  }
  function quantParams() {
    const q = state.quant;
    const params = { mode: q.mode, group: $('quant-group')?.value || q.group,
      sample: $('quant-sample')?.value || q.sample, timepoint: $('quant-timepoint')?.value || q.timepoint,
      thresholdLow: Number($('quant-low')?.value ?? q.thresholdLow),
      thresholdHigh: Number($('quant-high')?.value ?? q.thresholdHigh),
      minSize: Number($('quant-min-size')?.value ?? q.minSize),
      maxSize: Number($('quant-max-size')?.value ?? q.maxSize),
      backgroundMean: Number($('quant-background')?.value ?? q.backgroundMean),
      referenceValue: $('quant-reference')?.value ?? q.referenceValue };
    if (q.mode === 'wound') {
      params.woundMethod = $('quant-wound-method')?.value || q.woundMethod;
      if (params.woundMethod === 'polygon') params.points = q.points.map(p => [p.x, p.y]);
    }
    if (q.mode === 'if_ihc' && !state.roi) {
      params.x = 0; params.y = 0;
      params.width = state.image?.summary?.width || 1;
      params.height = state.image?.summary?.height || 1;
      params.kind = 'rectangle';
    } else if (state.roi) {
      Object.assign(params, state.roi, { kind: 'rectangle' });
    }
    return params;
  }
  async function configureStats(params) {
    const out = await call('stats.configure', params);
    await prism.load();
    state.stats = out;
    state.statsSource = out.source;
    state.gridRole = out.source === 'image' ? 'wb' : state.gridRole === 'wb' ? 'experiment' : state.gridRole;
    try { state.grid = await request('grid.open', { role: state.gridRole }); }
    catch (error) { state.grid=null; if(error.reason!=='workbook_not_found')showError(error); }
    if (state.scene === 'paper') state.document = await call('document.view');
    render();
  }
  async function action(action, target) {
    if (action === 'host-open') return native('host.openProject');
    if (action === 'host-demo') return native('host.newDemo');
    if (action === 'import-images') return native('host.importImages');
    if (action === 'zoom-in') {
      const current = Number(state.quant.zoomScale) > 0 ? state.quant.zoomScale : state.quant.fitScale;
      state.quant.zoomScale = Math.min(8, Math.max(.05, current * 1.25));
      render();
      return;
    }
    if (action === 'zoom-out') {
      const current = Number(state.quant.zoomScale) > 0 ? state.quant.zoomScale : state.quant.fitScale;
      state.quant.zoomScale = Math.max(.05, current / 1.25);
      render();
      return;
    }
    if (action === 'zoom-fit') { state.quant.zoomScale = null; render(); return; }
    if (action === 'rotate-large-left') { await rotateImage(Number(state.quant.rotationDeg || 0) - 90); return; }
    if (action === 'rotate-large-right') { await rotateImage(Number(state.quant.rotationDeg || 0) + 90); return; }
    if (action === 'profile-scan') {
      if (rotationJob || openingImage) return;
      state.roi = null;
      state.quant.profileBoundaries = null;
      if (await refreshProfile()) render();
      return;
    }
    if (action === 'nb-add-blot') {
      const nb = ensureNotebook();
      const idx = nb.blots.length + 1;
      const b = makeEmptyBlot(idx);
      const prev = nbActiveBlot();
      if (prev?.lanes?.length) b.lanes = prev.lanes.map(l => ({ ...l }));
      nb.blots.push(b);
      nb.activeBlotId = b.id;
      nb.mergeBlotIds.push(b.id);
      render(); return;
    }
    if (action === 'nb-add-target') {
      const blot = nbActiveBlot();
      nbStripSeq++;
      const count = blot.strips.filter(s => s.role === 'target').length + 1;
      blot.strips.push(makeEmptyStrip(blot.id, 'target', `${count}-${nbStripSeq}`));
      render(); return;
    }
    if (action === 'nb-lane-inc') {
      const blot = nbActiveBlot();
      nbEnsureLanesForCount(blot, blot.lanes.length + 1);
      nbScheduleSave(); render(); return;
    }
    if (action === 'nb-lane-dec') {
      const blot = nbActiveBlot();
      if (blot.lanes.length > 1) { blot.lanes.pop(); nbScheduleSave(); render(); }
      return;
    }
    if (action === 'nb-confirm-add-group') {
      const name = String($('new-group-input')?.value || '').trim();
      if (!name) return toast('请输入分组名称');
      ensureNotebook().activeBrushGroup = name;
      state.quant.addingGroup = false;
      await persistGroupTouch(name);
      render(); return;
    }
    if (action === 'nb-copy-tsv') {
      const res = nbComputeResults();
      if (!res.tsv) return toast('暂无可复制的配对明细');
      try { await navigator.clipboard?.writeText(res.tsv); } catch (_) {}
      ensureNotebook().lastCopiedTsv = res.tsv;
      toast(`已复制 ${res.tsv.split('\n').length - 1} 行完整数据，可直接粘贴进 Excel`); return;
    }
    if (action === 'nb-send-prism') return nbSendToPrism();
    if (action === 'nb-open-legacy') { state.quant.wbLayout = 'legacy'; render(); return; }
    if (action === 'nb-back-notebook') { state.quant.wbLayout = 'notebook'; render(); return; }
    if (action === 'profile-write' || action === 'wb-conflict-replace' || action === 'wb-conflict-new-blot') {
      const profile = state.quant.profile;
      if (!profile || rotationJob || openingImage || state.quant.scanning || state.writingBatch) return;
      const bands = profile.bands.map(b => ({ number: b.number, included: b.included !== false,
        laneIndex: Math.max(1, Number(b.laneIndex || b.number)),
        group: b.group.trim(), label: b.label.trim() || `条带${b.number}` }));
      if (bands.some(b => b.included && !b.group)) return toast('请补全纳入条带的组名');
      state.writingBatch = true;
      syncWriteButton();
      const projectId = state.project.projectId;
      const policy = action === 'wb-conflict-replace' ? 'replace' : (action === 'wb-conflict-new-blot' ? 'new_blot' : 'ask');
      const reqParams = { profileId: profile.profileId, bands,
        referencePeak: state.quant.referencePeak,
        blotId: state.quant.blotId,
        proteinRole: state.quant.proteinRole,
        proteinName: ($('wb-protein-name')?.value ?? state.quant.proteinName).trim(),
        conflictPolicy: policy,
        replaceExistingProtein: policy === 'replace',
        group: $('quant-group')?.value || state.quant.group,
        sample: $('quant-sample')?.value || state.quant.sample,
        timepoint: $('quant-timepoint')?.value || state.quant.timepoint };
      state.quant.wbConflict = null;
      try {
        const out = await call('image.measure_batch', reqParams);
        if (projectId !== state.project.projectId) return;
        if (out.conflict) {
          state.quant.wbConflict = out;
          render();
          return;
        }
        if (out.blotId) {
          state.quant.blotId = out.blotId;
          if (!state.quant.customBlots.includes(out.blotId)) state.quant.customBlots.push(out.blotId);
        }
        if (out.wbMeta) state.quant.wbMeta = out.wbMeta;
        state.wbGrid = out.grid; state.stats = out.stats; state.statsSource = 'image';
        state.lastBatchWrite = { count: out.count, rowIds: out.rowIds };
        state.project = await call('project.summary'); state.document = out.document;
        render(); toast(out.replacedCount ? `已覆盖更新 ${out.proteinName}（${out.count} 条）` : `已将 ${out.count} 个波峰写入 gray_records.xlsx 草稿`); return;
      } finally {
        state.writingBatch = false;
        syncWriteButton();
      }
    }
    if (action === 'wb-conflict-cancel') { state.quant.wbConflict = null; render(); return; }
    if (action === 'toggle-add-blot') {
      state.quant.addingBlot = !state.quant.addingBlot; render();
      if (state.quant.addingBlot) $('new-blot-input')?.focus();
      return;
    }
    if (action === 'cancel-add-blot') { state.quant.addingBlot = false; render(); return; }
    if (action === 'confirm-add-blot') {
      const name = String($('new-blot-input')?.value || '').trim();
      if (!name) return toast('请输入膜组名称');
      if (!state.quant.customBlots.includes(name)) state.quant.customBlots.push(name);
      state.quant.blotId = name; state.quant.addingBlot = false;
      if (state.quant.profile) applyLaneTemplateIfPresent(state.quant.profile.bands);
      render(); return;
    }
    if (action === 'lane-shift-up' || action === 'lane-shift-down' || action === 'lane-renumber') {
      const bandList = bands();
      if (action === 'lane-renumber') bandList.forEach((b, idx) => { b.laneIndex = idx + 1; });
      else {
        const delta = action === 'lane-shift-up' ? 1 : -1;
        if (delta < 0 && bandList.some(b => Number(b.laneIndex || b.number) <= 1)) return toast('已有泳道号为 1，无法继续减 1');
        bandList.forEach(b => { b.laneIndex = Number(b.laneIndex || b.number) + delta; });
      }
      render(); return;
    }
    if (action === 'open-wb-pair') {
      const meta = currentWbMeta(), first = (meta.wbSuggestedPairs || [])[0];
      if (!first) return toast('当前尚无同膜组可配对的目的蛋白与内参');
      state.quant.wbPairModal = {
        targetProtein: first.targetProtein, internalProtein: first.internalProtein,
        blotIds: [...(first.blotIds || [])], normalizationMode: 'fold_change_per_blot',
        controlGroup: first.defaultControlGroup || '', excludedPairKeys: [], preview: null
      };
      await refreshWbPairPreview(true);
      render(); return;
    }
    if (action === 'close-wb-pair') { state.quant.wbPairModal = null; render(); return; }
    if (action === 'copy-pair-tsv') {
      const tsv = state.quant.wbPairModal?.preview?.tsv || formatWbPairTsv(state.quant.wbPairModal?.preview?.pairs || []);
      if (!tsv) return toast('暂无可复制的配对明细');
      try { await navigator.clipboard?.writeText(tsv); } catch (_) {}
      state.quant.lastCopiedPairTsv = tsv;
      toast(`已复制配对明细（${tsv.split('\n').length - 1} 行 TSV，可直接粘贴进 Excel）`); return;
    }
    if (action === 'import-wb-pair') {
      const m = state.quant.wbPairModal;
      if (!m?.preview?.ok) return toast(m?.preview?.error || '当前配对结果无效');
      await call('prism.table.import_image', { mode: 'wb', wbPair: {
        targetProtein: m.targetProtein, internalProtein: m.internalProtein,
        blotIds: m.blotIds, normalizationMode: m.normalizationMode,
        controlGroup: m.controlGroup || m.preview.controlGroup,
        excludedPairKeys: m.excludedPairKeys
      }});
      state.quant.wbPairModal = null;
      state.scene = 'data';
      await refreshActiveScene();
      toast(`已导入 ${m.targetProtein} / ${m.internalProtein} 到 Prism 工作台`); return;
    }
    if (action === 'profile-undo') {
      const out = await call('image.measure_batch_undo');
      state.wbGrid = out.grid; state.stats = out.stats; state.lastBatchWrite = null;
      state.project = await call('project.summary'); render(); toast(`已撤销 ${out.count} 条波峰记录`); return;
    }
    if (action === 'grid-toggle') {
      state.quant.alignGrid = !state.quant.alignGrid;
      showRotation();
      return;
    }
    if (action === 'assign-groups') return assignGroups();
    if (action === 'name-bands') return nameBands();
    if (action === 'toggle-add-group') {
      state.quant.addingGroup = !state.quant.addingGroup;
      state.quant.moreGroupsOpen = false;
      render();
      if (state.quant.addingGroup) $('new-group-input')?.focus();
      return;
    }
    if (action === 'cancel-add-group') { state.quant.addingGroup = false; render(); return; }
    if (action === 'confirm-add-group') {
      const name = String($('new-group-input')?.value || '').trim();
      if (!name) return toast('请输入分组名称');
      return assignGroupAndRemember(name);
    }
    if (action === 'toggle-more-groups') { state.quant.moreGroupsOpen = !state.quant.moreGroupsOpen; render(); return; }
    if (action === 'clear-reference') { setReference(null); if (state.scene === 'wb' && state.quant.profile) render(); return; }
    if (action === 'quant-measure') {
      if (rotationJob || openingImage) return toast('请等待图像更新完成');
      const out = await call('image.measure', quantParams());
      state.lastMeasurement = out.measurement || {};
      state.wbGrid = out.grid;
      state.stats = out.stats;
      state.statsSource = out.stats?.source || 'image';
      state.transwellMarkers = out.markers || state.transwellMarkers;
      state.project = await call('project.summary');
      toast(`ImageJ1 已记录 ${state.lastMeasurement.primaryMetric || '测量值'}：${fmt(state.lastMeasurement.primaryValue ?? state.lastMeasurement.mean)}`);
      render();
      return;
    }
    if (action === 'quant-auto-count') {
      if (rotationJob || openingImage) return;
      const p = quantParams();
      const out = await call('image.particles', { low: p.thresholdLow, high: p.thresholdHigh, minSize: p.minSize, maxSize: p.maxSize });
      state.transwellMarkers = out.markers || [];
      state.lastMeasurement = { cellCount: out.netCount };
      render();
      toast(`ImageJ1 ParticleAnalyzer 自动检出 ${out.automaticCount} 个颗粒`);
      return;
    }
    if (action === 'quant-calibrate') {
      const pixelWidth = Number($('quant-pixel-width')?.value || state.quant.pixelWidth);
      await call('image.calibration', { pixelWidth, pixelHeight: pixelWidth, unit: 'um' });
      state.quant.pixelWidth = pixelWidth;
      toast(`已应用 ${fmt(pixelWidth)} μm/px ImageJ1 标定`);
      return;
    }
    if (action === 'image-next') { const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']); const i = images.findIndex(f => f.path === state.image?.path); return openImage(images[(i + 1) % images.length].path); }
    if (action === 'delete-measure') {
      const rowId = target.dataset.deleteMeasure, pending = deleting;
      if (pending.has(rowId) || target.disabled) return;
      pending.add(rowId);
      target.disabled = true;
      target.textContent = '删除中…';
      // The JSON Lines bridge executes in send order. Keep row positions stable
      // until the last response, including across an unrelated re-render.
      for (const input of document.querySelectorAll('[data-grid-role="wb"]')) input.disabled = true;
      try {
        const out = await request('measurement.delete', { rowId, projectId: state.project.projectId });
        if (pending !== deleting) return;
        state.wbGrid = out.grid;
        if (state.grid?.role === 'wb') state.grid = out.grid;
        state.stats = out.stats;
        state.project = out.project;
        if (state.lastMeasurement?.rowId === rowId) state.lastMeasurement = null;
      } catch (error) {
        if (pending === deleting) {
          toast('删除未确认，请核对记录后重试。' + error.message);
          try {
            const [grid, stats, project] = await Promise.all([
              request('grid.view', { role: 'wb' }), request('stats.view'), request('project.summary')
            ]);
            if (pending === deleting && project.projectId === state.project.projectId) {
              state.wbGrid = grid;
              if (state.grid?.role === 'wb') state.grid = grid;
              state.stats = stats;
              state.project = project;
            }
          } catch (_) { toast('暂时无法刷新，请重新打开项目核对。'); }
        }
      } finally {
        pending.delete(rowId);
        if (pending === deleting && !pending.size) {
          const card = state.scene === 'wb' && document.querySelector('.result-work-card');
          if (card) {
            updateShell();
            card.innerHTML = measurementResults();
          } else render();
        }
      }
      return;
    }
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

  document.addEventListener('compositionstart', () => { composing = true; $('foot-ime').hidden = false; });
  document.addEventListener('compositionend', event => { composing = false; $('foot-ime').hidden = true; editBandInput(event.target); });
  document.addEventListener('change', async event => {
    const el = event.target;
    try {
      if (el.id === 'grid-role') { state.gridRole = el.value; state.grid = await call('grid.open', { role: el.value }); state.stats = await call('stats.view'); render(); }
      else if (el.dataset.action === 'grid-file') { state.grid = await call('grid.open', { role: state.gridRole, path: el.value }); state.stats = await call('stats.view'); state.project = await call('project.summary'); render(); }
      else if (el.dataset.gridRole) {
        if (el.dataset.gridRole === 'wb' && deleting.size) return;
        const out = await call('grid.edit', { role: el.dataset.gridRole, cell: el.dataset.cell, value: el.value,
          valueType: el.dataset.type === 'text' ? 'text' : undefined });
        state.stats = out.stats;
        if (el.dataset.gridRole === 'wb') state.wbGrid = out.grid; else state.grid = out.grid;
        state.project = await call('project.summary');
        render();
      }
      else if (el.id === 'welch-toggle') { state.stats = await call('stats.set_welch', { welch: el.checked, legacyOnly: true }); state.document = state.scene === 'paper' ? await call('document.view') : state.document; render(); }
      else if (el.dataset.action === 'image-select' && el.value) await openImage(el.value, state.quant.channel);
      else if (el.id === 'quant-channel' && el.value) await openImage(state.image?.path, el.value);
      else if (el.id === 'quant-group') state.quant.group = el.value;
      else if (el.dataset.nbPickImage && el.value) await nbOpenStripImage(el.dataset.nbPickImage, el.value);
      else if (el.dataset.nbDenom) {
        const hit = nbFindStrip(el.dataset.nbDenom);
        if (hit) { hit.strip.denominatorSlotId = el.value; render(); }
      }
      else if (el.dataset.nbControl) { ensureNotebook().controlGroup = el.value; render(); }
      else if (el.dataset.nbMerge) {
        const nb = ensureNotebook(), set = new Set(nb.mergeBlotIds);
        if (el.checked) set.add(el.dataset.nbMerge); else set.delete(el.dataset.nbMerge);
        nb.mergeBlotIds = [...set]; render();
      }
      else if (el.dataset.nbRotInput) {
        const angle = Number(el.value);
        if (Number.isFinite(angle)) await nbUpdateStrip(el.dataset.nbRotInput, { rotationDeg: angle });
      }
      else if (el.dataset.nbOpt) {
        const [sid, key] = el.dataset.nbOpt.split('|');
        const val = key === 'sensitivity' ? Number(el.value) : el.value;
        await nbUpdateStrip(sid, { [key]: val });
      }
      else if (el.dataset.nbRename) {
        const hit = nbFindStrip(el.dataset.nbRename);
        if (hit && el.value.trim()) { hit.strip.proteinName = el.value.trim(); nbScheduleSave(); }
        ensureNotebook().renamingSlotId = null; render();
      }
      else if (el.id === 'wb-blot-select') {
        state.quant.blotId = el.value;
        if (state.quant.profile) applyLaneTemplateIfPresent(state.quant.profile.bands);
        render();
      }
      else if (el.id === 'wb-protein-name') state.quant.proteinName = el.value.trim();
      else if (el.dataset.peakLane) {
        const band = bands().find(b => b.number === Number(el.dataset.peakLane));
        const num = Math.max(1, Math.round(Number(el.value || 1)));
        if (band && Number.isFinite(num)) { band.laneIndex = num; el.value = String(num); }
      }
      else if (el.dataset.pairToggle && state.quant.wbPairModal) {
        const key = el.dataset.pairToggle;
        const set = new Set(state.quant.wbPairModal.excludedPairKeys || []);
        if (el.checked) set.delete(key); else set.add(key);
        state.quant.wbPairModal.excludedPairKeys = [...set];
        await refreshWbPairPreview(false);
        render();
      }
      else if (el.id === 'pair-target' && state.quant.wbPairModal) {
        state.quant.wbPairModal.targetProtein = el.value;
        state.quant.wbPairModal.excludedPairKeys = [];
        await refreshWbPairPreview(true);
        render();
      }
      else if (el.id === 'pair-internal' && state.quant.wbPairModal) {
        state.quant.wbPairModal.internalProtein = el.value;
        state.quant.wbPairModal.excludedPairKeys = [];
        await refreshWbPairPreview(true);
        render();
      }
      else if (el.id === 'pair-norm-mode' && state.quant.wbPairModal) {
        state.quant.wbPairModal.normalizationMode = el.value;
        await refreshWbPairPreview(false);
        render();
      }
      else if (el.id === 'pair-control' && state.quant.wbPairModal) {
        state.quant.wbPairModal.controlGroup = el.value;
        await refreshWbPairPreview(false);
        render();
      }
      else if (el.id === 'quant-sample') state.quant.sample = el.value;
      else if (el.id === 'quant-timepoint') state.quant.timepoint = el.value;
      else if (el.id === 'quant-background') state.quant.backgroundMean = Number(el.value || 0);
      else if (el.id === 'quant-reference') state.quant.referenceValue = el.value;
      else if (el.id === 'quant-low') state.quant.thresholdLow = Number(el.value);
      else if (el.id === 'quant-high') state.quant.thresholdHigh = Number(el.value);
      else if (el.id === 'quant-min-size') state.quant.minSize = Number(el.value);
      else if (el.id === 'quant-max-size') state.quant.maxSize = Number(el.value);
      else if (el.id === 'quant-pixel-width') state.quant.pixelWidth = Number(el.value);
      else if (el.id === 'profile-polarity') {
        state.quant.polarity = el.value;
        state.quant.padColor = el.value === 'dark_bands' ? 'FFFFFF' : '000000';
        await rotateImage(Number(state.quant.rotationDeg || 0), true);
      }
      else if (el.id === 'profile-axis') { state.quant.profileAxis = el.value; await refreshProfile(); render(); }
      else if (el.id === 'profile-smoothing') { state.quant.smoothing = Number(el.value); await refreshProfile(); render(); }
      else if (el.id === 'profile-sensitivity') { state.quant.sensitivity = Number(el.value); await refreshProfile(); render(); }
      else if (el.id === 'profile-prominence') { state.quant.minProminence = Number(el.value); await refreshProfile(); render(); }
      else if (el.id === 'profile-distance') { state.quant.minPeakDistance = Number(el.value); await refreshProfile(); render(); }
      else if (el.id === 'profile-baseline') { state.quant.baseline = el.value; await refreshProfile(); render(); }
      else if (el.id === 'profile-repeats') state.quant.repeats = Number(el.value);
      else if (el.id === 'include-all') {
        anchor = null;
        bands().forEach(b => setIncluded(b, el.checked));
        syncWriteButton();
      }
      else if (el.dataset.peakInclude) {
        const band = bands().find(b => b.number === Number(el.dataset.peakInclude));
        if (band) {
          if (sweep) { el.checked = band.included; return; }
          anchor = {rows:bands(), index:bands().indexOf(band)};
          band.included = el.checked;
          syncWriteButton();
        }
      }
      else if (el.dataset.peakGroup || el.dataset.peakLabel || ['profile-group-list','profile-protein'].includes(el.id)) {
        editBandInput(el, !composing);
      }
      else if (el.id === 'quant-wound-method') { state.quant.woundMethod = el.value; state.quant.tool = el.value === 'polygon' ? 'polygon' : 'rect'; render(); }
      else if (el.id === 'stats-mode') await configureStats({ source: 'image', mode: el.value, metric: '', timepoint: '', channel: '' });
      else if (el.id === 'stats-metric') await configureStats({ source: 'image', mode: state.stats.mode, metric: el.value, timepoint: state.stats.timepoint || '', channel: state.stats.selection?.channel || '' });
      else if (el.id === 'stats-timepoint') await configureStats({ source: 'image', mode: state.stats.mode, metric: state.stats.metric, timepoint: el.value, channel: state.stats.selection?.channel || '' });
      else if (el.id === 'stats-channel') await configureStats({ source: 'image', mode: state.stats.mode, metric: state.stats.metric, timepoint: state.stats.timepoint || '', channel: el.value });
      else if (el.dataset.action === 'reference-file' && el.value) { state.references = await call('references.open', { path: el.value }); state.project = await call('project.summary'); render(); }
      else if (el.dataset.action === 'document-file' && el.value) { state.document = await call('document.open', { path: el.value }); state.project = await call('project.summary'); render(); }
      else if (el.id === 'citation-style') { state.document = await call('document.citation_style', { style: el.value }); state.project = await call('project.summary'); render(); }
    } catch (_) {}
  });

  function editBandInput(el, commit = false) {
    const q = state.quant;
    if (el.id === 'rotation-number') el.dataset.editing = '1';
    else if (el.id === 'profile-group-list') {
      q.groupList = el.value;
      if (!composing) refreshChoices();
    } else if (el.id === 'profile-protein') {
      q.protein = el.value;
    } else if (el.id === 'wb-protein-name') {
      q.proteinName = el.value;
    } else if (el.dataset.peakGroup || el.dataset.peakLabel) {
      const group = !!el.dataset.peakGroup;
      const b = bands().find(row => row.number === Number(el.dataset.peakGroup || el.dataset.peakLabel));
      if (!b) return;
      if (commit) el.value = el.value.trim();
      b[group ? 'group' : 'label'] = el.value;
      syncBand(b);
      if (group && !composing) refreshChoices();
    }
  }
  document.addEventListener('input', event => editBandInput(event.target));
  document.addEventListener('focusin', event => {
    const row = event.target.closest('tr[data-profile-band]');
    if (row) updatePeakHighlight(row.dataset.profileBand);
  });
  function submitRotation(el, delta = 0) {
    delete el.dataset.editing;
    const angle = el.value.trim() === '' ? NaN : Number(el.value);
    return rotateImage(Math.round((angle + delta) * 1e6) / 1e6);
  }
  document.addEventListener('mousedown', event => {
    if (event.target.closest('[data-rotate-step]') || event.target.id === 'alignment-grid') {
      event.preventDefault();
      if (!composing && document.activeElement?.id === 'rotation-number') document.activeElement.blur();
    }
  });
  document.addEventListener('blur', event => {
    if (event.target.id === 'rotation-number') window.getSelection?.()?.removeAllRanges();
    if (event.target.id === 'rotation-number' && !composing) return submitRotation(event.target);
  }, true);
  document.addEventListener('keydown', event => {
    if (composing || event.isComposing || event.keyCode === 229) return;
    const el = event.target, key = event.key;
    if (el.id === 'new-group-input') {
      if (key === 'Enter') {
        event.preventDefault();
        const name = String(el.value || '').trim();
        if (!name) return toast('请输入分组名称');
        if (state.quant.wbLayout !== 'legacy' && state.quant.mode === 'wb') {
          ensureNotebook().activeBrushGroup = name;
          state.quant.addingGroup = false;
          return persistGroupTouch(name).then(() => render());
        }
        return assignGroupAndRemember(name);
      }
      if (key === 'Escape') {
        event.preventDefault();
        state.quant.addingGroup = false;
        render();
        return;
      }
      return;
    }
    if (el.dataset.nbRename) {
      if (key === 'Enter') {
        event.preventDefault();
        const hit = nbFindStrip(el.dataset.nbRename);
        if (hit && el.value.trim()) { hit.strip.proteinName = el.value.trim(); nbScheduleSave(); }
        ensureNotebook().renamingSlotId = null; render();
      } else if (key === 'Escape') {
        event.preventDefault(); ensureNotebook().renamingSlotId = null; render();
      }
      return;
    }
    if (el.id === 'new-blot-input') {
      if (key === 'Enter') {
        event.preventDefault();
        const name = String(el.value || '').trim();
        if (!name) return toast('请输入膜组名称');
        if (!state.quant.customBlots.includes(name)) state.quant.customBlots.push(name);
        state.quant.blotId = name; state.quant.addingBlot = false;
        if (state.quant.profile) applyLaneTemplateIfPresent(state.quant.profile.bands);
        render();
        return;
      }
      if (key === 'Escape') {
        event.preventDefault();
        state.quant.addingBlot = false;
        render();
        return;
      }
      return;
    }
    if (!['Enter', 'ArrowUp', 'ArrowDown'].includes(key)) return;
    if (el.id === 'rotation-number') {
      event.preventDefault();
      return submitRotation(el, key === 'Enter' ? 0 : key === 'ArrowUp' ? .5 : -.5);
    }
    if (el.dataset.peakLabel || el.dataset.peakGroup) {
      event.preventDefault();
      const prefix = el.dataset.peakGroup ? 'group-' : 'label-';
      const next = $(prefix + (Number(el.dataset.peakLabel || el.dataset.peakGroup) + (key === 'ArrowUp' ? -1 : 1)));
      if (next) { next.focus(); next.select(); }
    }
  });
  document.addEventListener('click', async event => {
    // WebKit may pre-toggle a checkbox before dispatching click. Cancel the
    // pointer activation without writing checked here. Keyboard/AT use change.
    if ((event.detail > 0 || event.pointerType) && event.target.closest('[data-include-cell]')) {
      event.preventDefault();
      return;
    }
    const scene = event.target.closest('[data-scene-go]'); if (scene) { state.scene = scene.dataset.sceneGo; await refreshActiveScene(); return; }
    const row = event.target.closest('tr[data-profile-band]');
    if (row) updatePeakHighlight(row.dataset.profileBand);
    const ref = event.target.closest('[data-reference]');
    if (ref) { setReference(Number(ref.dataset.reference)); if (state.scene === 'wb' && state.quant.profile) render(); return; }
    const wbRole = event.target.closest('[data-wb-role]');
    if (wbRole) { state.quant.proteinRole = wbRole.dataset.wbRole === 'internal' ? 'internal' : 'target'; render(); return; }
    const presetProt = event.target.closest('[data-preset-protein]');
    if (presetProt) { state.quant.proteinName = presetProt.dataset.presetProtein; state.quant.proteinRole = 'internal'; render(); return; }
    const delGrp = event.target.closest('[data-delete-group]');
    if (delGrp) {
      try {
        const out = await call('presets.wb_group', { action: 'delete', name: delGrp.dataset.deleteGroup });
        if (out && Array.isArray(out.wbGroups)) state.userPresets = out;
        render();
      } catch (_) {}
      return;
    }
    const nbBlotTab = event.target.closest('[data-nb-blot]');
    if (nbBlotTab) { ensureNotebook().activeBlotId = nbBlotTab.dataset.nbBlot; render(); return; }
    const nbBrush = event.target.closest('[data-nb-brush]');
    if (nbBrush) { ensureNotebook().activeBrushGroup = nbBrush.dataset.nbBrush; render(); return; }
    const nbNorm = event.target.closest('[data-nb-norm]');
    if (nbNorm) { ensureNotebook().normMode = nbNorm.dataset.nbNorm; render(); return; }
    const nbTargetTab = event.target.closest('[data-nb-target-tab]');
    if (nbTargetTab) { ensureNotebook().activeTargetKey = nbTargetTab.dataset.nbTargetTab; render(); return; }
    const nbToggleDrawer = event.target.closest('[data-nb-toggle-drawer]');
    if (nbToggleDrawer) {
      const hit = nbFindStrip(nbToggleDrawer.dataset.nbToggleDrawer);
      if (hit) { hit.strip.expanded = !hit.strip.expanded; render(); }
      return;
    }
    const nbRemoveStrip = event.target.closest('[data-nb-remove-strip]');
    if (nbRemoveStrip) {
      const hit = nbFindStrip(nbRemoveStrip.dataset.nbRemoveStrip);
      if (hit) {
        if (hit.strip.role === 'internal') {
          Object.assign(hit.strip, makeEmptyStrip(hit.blot.id, 'internal', 1), { slotId: hit.strip.slotId });
        } else {
          hit.blot.strips = hit.blot.strips.filter(s => s.slotId !== hit.strip.slotId);
        }
        nbScheduleSave(); render();
      }
      return;
    }
    const nbImport = event.target.closest('[data-nb-import]');
    if (nbImport) {
      state.quant.pendingImportSlotId = nbImport.dataset.nbImport;
      await action('import-images');
      return;
    }
    const nbPresetProt = event.target.closest('[data-nb-preset-prot]');
    if (nbPresetProt) {
      const [sid, pname] = nbPresetProt.dataset.nbPresetProt.split('|');
      const hit = nbFindStrip(sid);
      if (hit) { hit.strip.proteinName = pname; nbScheduleSave(); render(); }
      return;
    }
    const nbRot = event.target.closest('[data-nb-rot]');
    if (nbRot) {
      const [sid, rawDelta] = nbRot.dataset.nbRot.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        const d = Number(rawDelta);
        const nextAngle = d === 0 ? 0 : Math.round((Number(hit.strip.rotationDeg || 0) + d) * 1e4) / 1e4;
        await nbUpdateStrip(sid, { rotationDeg: nextAngle });
      }
      return;
    }
    const nbLaneShift = event.target.closest('[data-nb-lane-shift]');
    if (nbLaneShift) {
      const [sid, raw] = nbLaneShift.dataset.nbLaneShift.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        hit.strip.laneOffset = raw === 'reset' ? 0 : Math.max(-10, Number(hit.strip.laneOffset || 0) + Number(raw));
        nbScheduleSave(); render();
      }
      return;
    }
    const nbLaneToggle = event.target.closest('[data-nb-lane-toggle]');
    if (nbLaneToggle) {
      const laneIdx = Number(nbLaneToggle.dataset.nbLaneToggle);
      const lane = nbActiveBlot().lanes.find(l => Number(l.laneIndex) === laneIdx);
      if (lane) { lane.included = lane.included === false; nbScheduleSave(); render(); }
      return;
    }
    const nbRoiZoom = event.target.closest('[data-roi-zoom]');
    if (nbRoiZoom) {
      const [sid, raw] = nbRoiZoom.dataset.roiZoom.split('|');
      const hit = nbFindStrip(sid);
      if (hit) nbSetRoiZoom(sid, raw === 'reset' ? 1 : Number(hit.strip.roiZoom || 1) + Number(raw));
      return;
    }
    const nbAutoCrop = event.target.closest('[data-nb-auto-crop]');
    if (nbAutoCrop) { await nbUpdateStrip(nbAutoCrop.dataset.nbAutoCrop, { autoCrop: true }); return; }
    const nbResetCrop = event.target.closest('[data-nb-reset-crop]');
    if (nbResetCrop) { await nbUpdateStrip(nbResetCrop.dataset.nbResetCrop, { cropRoi: null }); return; }
    const nbEqSplit = event.target.closest('[data-nb-equal-split]');
    if (nbEqSplit) {
      const [sid, rawN] = nbEqSplit.dataset.nbEqualSplit.split('|');
      await nbUpdateStrip(sid, { equalSplitCount: Math.max(1, Number(rawN || 6)) });
      return;
    }
    const nbResetSplits = event.target.closest('[data-nb-reset-splits]');
    if (nbResetSplits) { await nbUpdateStrip(nbResetSplits.dataset.nbResetSplits, { resetSplits: true }); return; }
    const nbSplitDel = event.target.closest('[data-nb-split-del]');
    if (nbSplitDel) {
      event.stopPropagation?.();
      await nbDeleteSplit(nbSplitDel.dataset.nbSlot, Number(nbSplitDel.dataset.nbSplitDel));
      return;
    }
    const nbSurface = event.target.closest('[data-nb-surface]');
    if (nbSurface && !event.target.closest('[data-nb-split-drag]')) {
      const sid = nbSurface.dataset.nbSurface, hit = nbFindStrip(sid);
      const svg = nbSurface.closest?.('[data-nb-profile-svg]');
      const box = svg?.getBoundingClientRect?.();
      if (hit?.strip?.profile && box?.width > 0) {
        const minX = Number(svg.dataset.minX ?? hit.strip.profile.positions[0] ?? 0);
        const maxX = Number(svg.dataset.maxX ?? hit.strip.profile.positions[hit.strip.profile.positions.length - 1] ?? 1);
        const ratio = Math.max(0, Math.min(1, ((event.clientX - box.left) / box.width * 680 - 40) / 624));
        const pos = Math.round(minX + ratio * Math.max(1, maxX - minX));
        await nbAddSplit(sid, pos);
      }
      return;
    }
    const nbStripOv = event.target.closest('[data-nb-strip-overlay]');
    if (nbStripOv && !event.target.closest('[data-nb-split-drag]') && !event.target.closest('[data-nb-split-del]')) {
      const sid = nbStripOv.dataset.nbStripOverlay;
      const box = nbStripOv.getBoundingClientRect?.();
      if (box?.width > 0) {
        const minX = Number(nbStripOv.dataset.minX || 0), spanX = Math.max(1, Number(nbStripOv.dataset.spanX || 1));
        const ratio = Math.max(0, Math.min(1, (event.clientX - box.left) / box.width));
        await nbAddSplit(sid, Math.round(minX + ratio * spanX));
      }
      return;
    }
    const chip = event.target.closest('[data-assign-group]');
    if (chip && state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
      ensureNotebook().activeBrushGroup = chip.dataset.assignGroup;
      state.quant.moreGroupsOpen = false;
      await persistGroupTouch(chip.dataset.assignGroup);
      render(); return;
    }
    if (chip) return assignGroupAndRemember(chip.dataset.assignGroup);
    const rotateStep = event.target.closest('[data-rotate-step]');
    if (rotateStep) {
      const step = Number(rotateStep.dataset.rotateStep);
      const field = $('rotation-number');
      if (field) delete field.dataset.editing;
      await rotateImage(step === 0 ? 0 : Math.round((state.quant.rotationDeg + step) * 1e6) / 1e6, false, step !== 0);
      return;
    }
    const wbMeasureMode = event.target.closest('[data-wb-measure-mode]');
    if (wbMeasureMode) {
      state.quant.wbMode = wbMeasureMode.dataset.wbMeasureMode;
      profileMetadata(); state.quant.profile = null; state.quant.profileRequestSeq++; state.quant.scanning = false;
      render();
      if (state.quant.wbMode === 'batch' && !state.quant.profile) {
        await refreshProfile(); render();
      }
      return;
    }
    const profileSvgElement = event.target.closest('[data-profile-svg]');
    if (profileSvgElement) {
      const split = event.target.closest('[data-profile-split]');
      if (split) {
        const removeAt = Number(split.dataset.profileSplit);
        await editProfileBoundaries((state.quant.profile?.boundaries || []).filter(value => Number(value) !== removeAt));
        return;
      }
      const peakElement = event.target.closest('[data-profile-band]');
      if (peakElement) { updatePeakHighlight(Number(peakElement.dataset.profileBand)); return; }
      if (event.target.closest('[data-profile-edit-surface]')) {
        const profile = state.quant.profile, box = profileSvgElement.getBoundingClientRect();
        if (!profile || !(box.width > 0)) return;
        const ratio = Math.max(0, Math.min(1, (event.clientX - box.left - 48) / Math.max(1, box.width - 70)));
        const values = profile.smoothed || [], positions = profile.positions || [];
        const idx = Math.max(1, Math.min(values.length - 2, Math.round(ratio * (values.length - 1))));
        const start = Math.max(1, idx - 8), end = Math.min(values.length - 2, idx + 8);
        let valley = start;
        for (let i = start + 1; i <= end; i++) if (values[i] < values[valley]) valley = i;
        const position = Number(positions[valley]);
        const current = profile.boundaries || [];
        const nearby = current.slice(1, -1).find(value => Math.abs(Number(value) - position) <= 3);
        const next = nearby == null ? [...current, position] : current.filter(value => Number(value) !== Number(nearby));
        await editProfileBoundaries(next);
        return;
      }
    }
    const theme = event.target.closest('[data-theme-value]'); if (theme) { setTheme(theme.dataset.themeValue); return; }
    const source = event.target.closest('[data-stats-source]'); if (source) {
      const chosen = source.dataset.statsSource;
      await configureStats({ source: chosen });
      return;
    }
    const mode = event.target.closest('[data-quant-mode]'); if (mode) {
      state.quant.mode = mode.dataset.quantMode;
      profileMetadata(); state.quant.profile = null; state.quant.profileRequestSeq++; state.quant.scanning = false;
      state.quant.points = [];
      state.roi = null;
      state.quant.tool = state.quant.mode === 'wound' ? 'polygon' : 'rect';
      render();
      if (state.quant.mode === 'wb' && state.quant.wbMode === 'batch' && !state.quant.profile) {
        await refreshProfile(); render();
      }
      return;
    }
    const tool = event.target.closest('[data-quant-tool]'); if (tool) {
      state.quant.tool = tool.dataset.quantTool;
      render();
      return;
    }
    const merge = event.target.closest('[data-merge]'); if (merge) { const [primaryId, duplicateId] = merge.dataset.merge.split('|'); state.references = await call('references.merge', { primaryId, duplicateId }); render(); return; }
    const button = event.target.closest('button'); if (!button) return;
    const id = button.id;
    if (button.dataset.deleteMeasure) {
      if (!(event.detail > 1)) await action('delete-measure', button);
      return;
    }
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
    if (composing || event.isComposing || event.keyCode === 229) return;
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); $('pal-bg').hidden = false; $('pal-in').focus(); }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'z') { event.preventDefault(); call(event.shiftKey ? 'history.redo' : 'history.undo', { role: currentRoute() }).then(refreshAll).catch(() => {}); }
    if (event.key === 'Escape') { $('qa-pop').hidden = true; $('pal-bg').hidden = true; }
    if ((event.key === 'Delete' || event.key === 'Backspace') && state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
      const tag = String(event.target?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || event.target?.isContentEditable) return;
      const nb = ensureNotebook();
      const sid = nb.selectedSplitSlotId;
      const hit = sid ? nbFindStrip(sid) : null;
      if (hit?.strip && hit.strip.selectedSplit != null) {
        event.preventDefault();
        nbDeleteSplit(sid, hit.strip.selectedSplit).catch(() => {});
      }
    }
  });
  async function refreshQA() {
    const ping = await call('ping');
    $('qa-content').innerHTML = `<div>Python 子进程 PID：${esc(ping.pid)} · 本地 stdin/stdout JSON Lines</div>
      <div>项目路径：${esc(state.project?.projectPath || '尚未打开')}</div>
      <div>项目文件数：${esc(state.project?.fileCount || 0)} · ImageJ：${state.image ? esc(state.image.engine) : '未启动'}</div>
      <div>当前工作区：${esc(state.scene)} · 存储阶段：${esc(state.project?.saveStage || 'clean')}</div>`;
  }
  document.addEventListener('dblclick', event => {
    const rn = event.target.closest?.('[data-nb-dbl-rename]');
    if (rn) { ensureNotebook().renamingSlotId = rn.dataset.nbDblRename; render(); return; }
    const sp = event.target.closest?.('[data-nb-split-drag], [data-nb-split-group]');
    if (sp && !event.target.closest?.('[data-nb-split-del]')) {
      event.preventDefault?.();
      const sid = sp.dataset.nbSlot;
      const pos = Number(sp.dataset.nbSplitDrag ?? sp.dataset.nbSplitGroup);
      if (sid && Number.isFinite(pos)) nbDeleteSplit(sid, pos).catch(() => {});
    }
  });
  document.addEventListener('contextmenu', event => {
    const sp = event.target.closest?.('[data-nb-split-drag], [data-nb-split-group]');
    if (sp && !event.target.closest?.('[data-nb-split-del]')) {
      event.preventDefault?.();
      const sid = sp.dataset.nbSlot;
      const pos = Number(sp.dataset.nbSplitDrag ?? sp.dataset.nbSplitGroup);
      if (sid && Number.isFinite(pos)) nbDeleteSplit(sid, pos).catch(() => {});
    }
  });
  document.addEventListener('wheel', event => {
    const vp = event.target.closest?.('[data-roi-viewport]');
    if (!vp) return;
    event.preventDefault?.();
    const sid = vp.dataset.roiViewport, hit = nbFindStrip(sid);
    if (!hit) return;
    const box = vp.getBoundingClientRect?.();
    const ax = box?.width > 0 ? event.clientX - box.left : null;
    const ay = box?.height > 0 ? event.clientY - box.top : null;
    const delta = event.deltaY < 0 ? 0.5 : -0.5;
    nbSetRoiZoom(sid, Number(hit.strip.roiZoom || 1) + delta, ax, ay);
  }, { passive: false });
  function nbRoiPointerToPx(vp, clientX, clientY) {
    const sid = vp.dataset.roiViewport, srcW = Math.max(1, Number(vp.dataset.srcW || 1)), srcH = Math.max(1, Number(vp.dataset.srcH || 1));
    const world = vp.querySelector?.(`[data-roi-world="${sid}"]`);
    const wr = world?.getBoundingClientRect?.();
    if (wr?.width > 0 && wr?.height > 0) {
      return {
        x: Math.max(0, Math.min(srcW, (clientX - wr.left) / wr.width * srcW)),
        y: Math.max(0, Math.min(srcH, (clientY - wr.top) / wr.height * srcH)),
        srcW, srcH,
      };
    }
    const baseW = Math.max(1, Number(vp.dataset.baseW || srcW)), baseH = Math.max(1, Number(vp.dataset.baseH || srcH));
    const vr = vp.getBoundingClientRect?.() || { left: 0, top: 0 };
    const hit = nbFindStrip(sid), s = hit?.strip || {};
    const z = Math.max(1, Number(s.roiZoom || 1));
    const lx = ((clientX - vr.left) - Number(s.roiPanX || 0)) / z;
    const ly = ((clientY - vr.top) - Number(s.roiPanY || 0)) / z;
    return {
      x: Math.max(0, Math.min(srcW, lx / baseW * srcW)),
      y: Math.max(0, Math.min(srcH, ly / baseH * srcH)),
      srcW, srcH,
    };
  }
  function nbPaintRoiBox(vp, roi) {
    const sid = vp.dataset.roiViewport, box = vp.querySelector?.(`[data-roi-box="${sid}"]`);
    if (!box || !roi) return;
    const srcW = Math.max(1, Number(vp.dataset.srcW || 1)), srcH = Math.max(1, Number(vp.dataset.srcH || 1));
    const baseW = Math.max(1, Number(vp.dataset.baseW || srcW)), baseH = Math.max(1, Number(vp.dataset.baseH || srcH));
    box.style.left = `${(roi.x / srcW * baseW).toFixed(1)}px`;
    box.style.top = `${(roi.y / srcH * baseH).toFixed(1)}px`;
    box.style.width = `${Math.max(4, roi.width / srcW * baseW).toFixed(1)}px`;
    box.style.height = `${Math.max(4, roi.height / srcH * baseH).toFixed(1)}px`;
  }
  document.addEventListener('pointerdown', event => {
    const splitHit = event.target.closest?.('[data-nb-split-drag]');
    if (splitHit && !event.target.closest?.('[data-nb-split-del]') && event.button === 0) {
      const sid = splitHit.dataset.nbSlot, origPos = Number(splitHit.dataset.nbSplitDrag);
      const hit = nbFindStrip(sid);
      const svg = splitHit.closest?.('[data-nb-profile-svg]');
      const ov = splitHit.closest?.('[data-nb-strip-overlay]');
      const host = svg || ov;
      if (hit?.strip?.profile && host && beginDrag(event, splitHit, () => { nbSplitDrag = null; })) {
        const { start, end } = nbStripRoiSpan(hit.strip);
        const minX = svg ? Number(svg.dataset.minX ?? start) : Number(ov.dataset.minX ?? start);
        const maxX = svg ? Number(svg.dataset.maxX ?? end) : minX + Math.max(1, Number(ov.dataset.spanX ?? (end - start)));
        nbSplitDrag = {
          pointerId: event.pointerId, slotId: sid, mode: svg ? 'svg' : 'strip',
          host, minX, maxX, origPos, curPos: origPos, startX: event.clientX, moved: false,
        };
        hit.strip.selectedSplit = origPos;
        ensureNotebook().selectedSplitSlotId = sid;
        splitHit.closest?.('.wb-split-group')?.classList.add('is-dragging', 'is-selected');
        splitHit.classList?.add('is-selected');
      }
      return;
    }
    const vp = event.target.closest?.('[data-roi-viewport]');
    if (vp && (event.button === 0 || event.button === 1)) {
      const sid = vp.dataset.roiViewport, hit = nbFindStrip(sid);
      if (!hit || !beginDrag(event, vp, () => { nbRoiDrag = null; vp.classList?.remove('is-panning'); })) return;
      const srcW = Math.max(1, Number(vp.dataset.srcW || 1)), srcH = Math.max(1, Number(vp.dataset.srcH || 1));
      const baseRoi = hit.strip.cropRoi || { x: 0, y: 0, width: srcW, height: srcH };
      if (event.shiftKey || event.button === 1) {
        vp.classList?.add('is-panning');
        nbRoiDrag = { pointerId: event.pointerId, slotId: sid, vp, kind: 'pan', startX: event.clientX, startY: event.clientY, panX0: Number(hit.strip.roiPanX || 0), panY0: Number(hit.strip.roiPanY || 0) };
      } else {
        const handleEl = event.target.closest?.('[data-roi-handle]');
        const boxEl = event.target.closest?.('[data-roi-box]');
        const pt = nbRoiPointerToPx(vp, event.clientX, event.clientY);
        const kind = handleEl ? handleEl.dataset.roiHandle : (boxEl ? 'move' : 'draw');
        nbRoiDrag = { pointerId: event.pointerId, slotId: sid, vp, kind, startPt: pt, origRoi: { ...baseRoi }, curRoi: { ...baseRoi }, moved: false };
      }
      return;
    }
    const laneEl = event.target.closest?.('[data-nb-lane]');
    if (!laneEl || event.target.closest?.('[data-nb-lane-toggle]') || event.button !== 0) return;
    if (!beginDrag(event, laneEl, () => { nbDrag = null; })) return;
    const nb = ensureNotebook(), laneIdx = Number(laneEl.dataset.nbLane);
    const lane = nbActiveBlot().lanes.find(l => Number(l.laneIndex) === laneIdx);
    if (lane) { lane.group = nb.activeBrushGroup; laneEl.classList.add('is-swept'); }
    nbDrag = { pointerId: event.pointerId, group: nb.activeBrushGroup };
  });
  document.addEventListener('pointermove', event => {
    if (nbSplitDrag && nbSplitDrag.pointerId === event.pointerId) {
      const box = nbSplitDrag.host.getBoundingClientRect?.();
      if (box?.width > 0) {
        const ratio = nbSplitDrag.mode === 'svg'
          ? Math.max(0, Math.min(1, ((event.clientX - box.left) / box.width * 680 - 40) / 624))
          : Math.max(0, Math.min(1, (event.clientX - box.left) / box.width));
        const pos = Math.max(Math.round(nbSplitDrag.minX) + 2, Math.min(Math.round(nbSplitDrag.maxX) - 2,
          Math.round(nbSplitDrag.minX + ratio * Math.max(1, nbSplitDrag.maxX - nbSplitDrag.minX))));
        nbSplitDrag.curPos = pos;
        if (Math.abs(event.clientX - nbSplitDrag.startX) >= 2) nbSplitDrag.moved = true;
        if (nbSplitDrag.mode === 'svg') {
          const px = 40 + (pos - nbSplitDrag.minX) / Math.max(1, nbSplitDrag.maxX - nbSplitDrag.minX) * 624;
          const g = nbSplitDrag.host.querySelector?.(`[data-nb-split-group="${nbSplitDrag.origPos}"]`);
          const line = g?.querySelector?.('.wb-split-line'), hitR = g?.querySelector?.('.wb-split-hit');
          const c = g?.querySelector?.('.wb-split-del-hit'), tx = g?.querySelector?.('.wb-split-del-x');
          if (line) { line.setAttribute('x1', px.toFixed(1)); line.setAttribute('x2', px.toFixed(1)); }
          if (hitR) hitR.setAttribute('x', (px - 10).toFixed(1));
          if (c) c.setAttribute('cx', px.toFixed(1));
          if (tx) tx.setAttribute('x', px.toFixed(1));
        } else {
          const el = nbSplitDrag.host.querySelector?.(`[data-nb-split-drag="${nbSplitDrag.origPos}"]`);
          if (el) el.style.left = `${((pos - nbSplitDrag.minX) / Math.max(1, nbSplitDrag.maxX - nbSplitDrag.minX) * 100).toFixed(2)}%`;
        }
      }
      return;
    }
    if (nbRoiDrag && nbRoiDrag.pointerId === event.pointerId) {
      const hit = nbFindStrip(nbRoiDrag.slotId);
      if (!hit) return;
      if (nbRoiDrag.kind === 'pan') {
        hit.strip.roiPanX = nbRoiDrag.panX0 + (event.clientX - nbRoiDrag.startX);
        hit.strip.roiPanY = nbRoiDrag.panY0 + (event.clientY - nbRoiDrag.startY);
        nbApplyRoiTransform(nbRoiDrag.slotId);
        return;
      }
      const pt = nbRoiPointerToPx(nbRoiDrag.vp, event.clientX, event.clientY);
      const o = nbRoiDrag.origRoi, s = nbRoiDrag.startPt;
      let x0 = o.x, y0 = o.y, x1 = o.x + o.width, y1 = o.y + o.height;
      if (nbRoiDrag.kind === 'draw') {
        x0 = Math.min(s.x, pt.x); x1 = Math.max(s.x, pt.x);
        y0 = Math.min(s.y, pt.y); y1 = Math.max(s.y, pt.y);
      } else if (nbRoiDrag.kind === 'move') {
        const dx = pt.x - s.x, dy = pt.y - s.y;
        x0 = Math.max(0, Math.min(pt.srcW - o.width, o.x + dx));
        y0 = Math.max(0, Math.min(pt.srcH - o.height, o.y + dy));
        x1 = x0 + o.width; y1 = y0 + o.height;
      } else {
        if (nbRoiDrag.kind.includes('w')) x0 = Math.min(x1 - 8, pt.x);
        if (nbRoiDrag.kind.includes('e')) x1 = Math.max(x0 + 8, pt.x);
        if (nbRoiDrag.kind.includes('n')) y0 = Math.min(y1 - 8, pt.y);
        if (nbRoiDrag.kind.includes('s')) y1 = Math.max(y0 + 8, pt.y);
      }
      nbRoiDrag.curRoi = {
        x: Math.round(Math.max(0, x0)), y: Math.round(Math.max(0, y0)),
        width: Math.round(Math.max(1, x1 - x0)), height: Math.round(Math.max(1, y1 - y0)),
      };
      nbRoiDrag.moved = true;
      nbPaintRoiBox(nbRoiDrag.vp, nbRoiDrag.curRoi);
      return;
    }
    if (!nbDrag) {
      // Live ghost vertical dashed preview cursor on blank curve / magnified strip.
      const svg = event.target?.closest?.('[data-nb-profile-svg]');
      if (svg) {
        const sid = svg.dataset.nbProfileSvg, ghost = svg.querySelector?.(`[data-nb-ghost="${sid}"]`);
        const box = svg.getBoundingClientRect?.();
        if (ghost && box?.width > 0 && !event.target.closest?.('[data-nb-split-drag]') && !event.target.closest?.('[data-nb-split-del]')) {
          const sx = Math.max(40, Math.min(664, (event.clientX - box.left) / box.width * 680));
          ghost.setAttribute('x1', sx.toFixed(1)); ghost.setAttribute('x2', sx.toFixed(1));
          ghost.removeAttribute('hidden'); ghost.hidden = false;
        } else if (ghost) { ghost.hidden = true; ghost.setAttribute?.('hidden', ''); }
      }
      const ov = event.target?.closest?.('[data-nb-strip-overlay]');
      if (ov) {
        const sid = ov.dataset.nbStripOverlay, ghost = ov.querySelector?.(`[data-nb-strip-ghost="${sid}"]`);
        const box = ov.getBoundingClientRect?.();
        if (ghost && box?.width > 0 && !event.target.closest?.('[data-nb-split-drag]') && !event.target.closest?.('[data-nb-split-del]')) {
          const pct = Math.max(0, Math.min(100, (event.clientX - box.left) / box.width * 100));
          ghost.style.left = `${pct.toFixed(2)}%`; ghost.hidden = false; ghost.removeAttribute?.('hidden');
        } else if (ghost) { ghost.hidden = true; ghost.setAttribute?.('hidden', ''); }
      }
      return;
    }
    if (nbDrag.pointerId !== event.pointerId) return;
    const el = document.elementFromPoint?.(event.clientX, event.clientY)?.closest?.('[data-nb-lane]');
    if (!el) return;
    const laneIdx = Number(el.dataset.nbLane);
    const lane = nbActiveBlot().lanes.find(l => Number(l.laneIndex) === laneIdx);
    if (lane && lane.group !== nbDrag.group) { lane.group = nbDrag.group; el.classList.add('is-swept'); }
  });
  document.addEventListener('pointerout', event => {
    const svg = event.target?.closest?.('[data-nb-profile-svg]');
    if (svg && !svg.contains?.(event.relatedTarget)) {
      const g = svg.querySelector?.(`[data-nb-ghost="${svg.dataset.nbProfileSvg}"]`);
      if (g) { g.hidden = true; g.setAttribute?.('hidden', ''); }
    }
    const ov = event.target?.closest?.('[data-nb-strip-overlay]');
    if (ov && !ov.contains?.(event.relatedTarget)) {
      const g = ov.querySelector?.(`[data-nb-strip-ghost="${ov.dataset.nbStripOverlay}"]`);
      if (g) { g.hidden = true; g.setAttribute?.('hidden', ''); }
    }
  });
  document.addEventListener('pointerup', async event => {
    if (nbSplitDrag && nbSplitDrag.pointerId === event.pointerId) {
      const d = nbSplitDrag; nbSplitDrag = null;
      const hit = nbFindStrip(d.slotId);
      if (hit?.strip?.profile && d.moved && d.curPos !== d.origPos) {
        const next = nbNextSplitBoundaries(hit.strip, 'move', d.curPos, d.origPos);
        hit.strip.selectedSplit = d.curPos;
        await nbUpdateStrip(d.slotId, { boundaries: next });
      } else {
        render();
      }
      return;
    }
    if (nbRoiDrag && nbRoiDrag.pointerId === event.pointerId) {
      const d = nbRoiDrag; nbRoiDrag = null;
      d.vp.classList?.remove('is-panning');
      if (d.kind !== 'pan' && d.moved && d.curRoi && d.curRoi.width >= 8 && d.curRoi.height >= 8) {
        await nbUpdateStrip(d.slotId, { cropRoi: d.curRoi });
      }
      return;
    }
    if (!nbDrag || nbDrag.pointerId !== event.pointerId) return;
    nbDrag = null; nbScheduleSave(); render();
  });
  window.addEventListener?.('resize', nbAlignBubblesToImage);
  const startup = refreshProject();
  if (typeof window.__MAC_APP_TEST_HOOK__ === 'function') {
    window.__MAC_APP_TEST_HOOK__({ state, startup, refreshProject, refreshActiveScene, action,
      acceptProject, setTheme, render, configureStats, openImage, quantParams,
      refreshProfile, editProfileBoundaries, rotateImage,
      inferProteinFromFilename, formatWbPairTsv, refreshWbPairPreview,
      nbOpenStripImage, nbUpdateStrip, nbComputeResults, nbSendToPrism, ensureNotebook,
      computeContainRect, nbNextSplitBoundaries, nbDeleteSplit, nbAddSplit, nbSetRoiZoom,
      nbAlignBubblesToImage, nbStripImgXSpan, nbStripRoiSpan });
  }
})();
