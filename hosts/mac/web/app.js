(() => {
  'use strict';

  const ORDER = ['hub', 'wb', 'data'];
  const LABELS = { hub: '实验大厅', wb: '图像定量', cck8: 'CCK-8 增殖/毒性', data: '数据与作图' };
  const SAVE_STAGE_LABELS = { clean: '已自动保存', draft: '已自动保存', confirmed: '已自动保存', conflict: '发现外部改动', readonly: '只读' };
  const humanSaveStage = s => SAVE_STAGE_LABELS[s] || '已自动保存';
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
  const state = { scene: 'wb', project: null, files: [], recentProjects: [], gridRole: 'experiment', grid: null, wbGrid: null,
    stats: null, image: null, roi: null, document: null, references: null,
    guideOn: false, splitPaper: true, citationStyle: 'numeric', selectedReference: '',
    pending: new Map(), rpcSeq: 0, dragging: null, runtime: null, conflictPath: null,
    quant: { mode: 'wb', group: '实验组', sample: '视野1', timepoint: '0h', channel: 'gray',
      tool: 'rect', points: [], woundMethod: 'polygon', thresholdLow: 100, thresholdHigh: 255,
      minSize: 1, maxSize: 5000, backgroundMean: 0, referenceValue: '', pixelWidth: 1, pixelHeight: 1,
      calibrated: false, scaleLine: null,
      previewBrightness: 1.0, previewContrast: 1.0, previewInvert: false,
      watershed: true, excludeEdges: false, minCircularity: 0, maxCircularity: 1,
      transwellSubMode: 'count', transwellBrightCells: false,
      hsbHueMin: 170, hsbHueMax: 225, hsbSatMin: 100, hsbSatMax: 255, hsbBriMin: 0, hsbBriMax: 200,
      hsbMedianRadius: 8, hsbMinArea: 1800, transwellStainResult: null,
      showThresholdMask: true, ifPrimaryMetric: 'positiveAreaPct', ifViewMode: 'channel_mask',
      thresholdMask: null, transwellMeta: null, sendingNonWb: false, pendingImportSlotId: null,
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
    wbNotebookUndo: [],
    wbNotebookRedo: [],
    modeImageMap: { wb: null, wound: null, transwell: null, if_ihc: null },
    userPresets: { wbGroups: [{ name: '对照组', color: '#1A5FA3', builtin: true }, { name: '实验组', color: '#0D7A5F', builtin: true }], customPalettes: [], graphTemplates: [], wbAutoCrop: true },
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

  let activeWork=null;
  let projectLease = Object.freeze({});
  const inFlight = new Set(), wbEdits = new Set();
  function request(method, params = {}, lease = projectLease) {
    if(activeWork&&!params.prepareCommit&&method!=='operation.finish'&&!/^(host|updater|presets)\./.test(method)){
      return activeWork.done.then(()=>request(method,params,lease));
    }
    if (lease !== projectLease) return Promise.reject(Error('项目会话已结束'));
    if (lease.projectSessionId && !/^(host|updater|presets)\./.test(method)) params = {...lease, ...params};
    if (['image.roi','image.particles','measurement.point'].includes(method)) params={imageGeometry:geometry(),...params};
    const operation = new Promise((resolve, reject) => {
      const id = ++state.rpcSeq;
      state.pending.set(id, { resolve, reject, lease });
      try {
        window.webkit.messageHandlers.labarchive.postMessage({ id, method, params });
      } catch (error) {
        state.pending.delete(id);
        reject(error);
      }
    });
    if (!method.startsWith('host.') && !method.startsWith('updater.')) {
      inFlight.add(operation);
      const release=()=>inFlight.delete(operation);
      operation.then(release, release);
    }
    return operation;
  }
  window.__labReply = (id, response) => {
    const slot = state.pending.get(id);
    if (!slot) return;
    state.pending.delete(id);
    if (slot.lease !== projectLease) return slot.reject(Error("项目已切换，旧回包已失效"));
    if (response && response.ok) slot.resolve(response.result);
    else slot.reject(Object.assign(new Error(response?.error?.message || '本地服务请求失败'),
      { code: response?.error?.code, reason: response?.error?.reason,
        details: response?.error?.details, recoverable: response?.error?.recoverable }));
  };
  window.__projectOpened = result => {
    if (document.body) document.body.inert=false;
    if (!result?.ok) return showError(result?.error);
    acceptProject(result.result);
  };
  window.__beginDataDrop = async params=>{
    if(params.projectSessionId!==projectLease.projectSessionId)return;
    try{
      const result=await call('data.import_files',params);
      await window.__dataFilesDropped({ok:true,result});
    }catch(error){if(error.reason!=='user_cancelled')showError(error);}
  };
  window.__dataFilesDropped = async response => {
    if (!response?.ok) return showError(response?.error);
    const sources = response.result?.sources || [];
    if (response.result?.project) {
      state.project = response.result.project;
      state.files = state.project.files || state.files;
    }
    const hasPlate96 = sources.some(s => s.detectedKind === 'plate96');
    if (state.scene === 'cck8' || hasPlate96) {
      state.scene = 'cck8';
      await refreshActiveScene();
      await cck8?.handleDroppedData?.(response);
      return;
    }
    state.scene = 'data';
    await refreshActiveScene();
    const defaultStrat = sources.length > 1 ? 'timepoint_merge' : 'separate';
    prism.openExcelImportModal?.(defaultStrat, sources);
    toast(`已接收 ${sources.length} 份 Excel / CSV 文件，可在弹窗选择合并方式`);
  };
  window.__toast = message => toast(message);
  window.__menuAction = name => {
    if (name === 'undo' || name === 'redo') {
      const ae = typeof document !== 'undefined' ? document.activeElement : null;
      const tag = String(ae?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || ae?.isContentEditable) return;
      runAppHistory(name).catch(() => {});
      return;
    }
    if (name === 'save-draft' || name === 'sync-save') {
      if (!state.project) return toast('请先打开或新建项目文件夹');
      if(state.scene==='cck8'&&cck8?.getState?.().locked)return toast('会话损坏，无法保存孔板');
      (async () => {
        const wbRes = await window.__flushBeforeProjectSwitch();
        if (wbRes && wbRes.ok === false) {
          toast(`保存失败：${wbRes.error || '写入未完成'}，改动已保留待重试`);
          return;
        }
        if ((state.project?.saveStage || 'clean') === 'clean') return toast('所有改动已自动存盘');
        try {
          if (projectLease.projectSessionId) toast('已保存项目草稿'); else await action('save-draft');
        } catch (err) {
          toast(`保存失败：${err?.message || '草稿保存未完成'}，改动已保留待重试`);
        }
      })();
    }
  };
  window.__runtimeRecovered = response => {
    if (response?.ok && response.result?.projectId) {
      acceptProject(response.result);
      toast('本地分析服务已自动重启并恢复当前项目');
    } else {
      toast('本地分析服务已自动重启，请重新打开当前项目');
    }
  };
  function extractImportedPaths(res) {
    const raw = Array.isArray(res?.importedImages) ? res.importedImages : [];
    const out = [];
    for (const item of raw) {
      const relPath = typeof item === 'string' ? item : (item && typeof item === 'object' ? item.path : '');
      if (typeof relPath === 'string' && relPath.trim()) out.push(relPath.trim());
    }
    return out;
  }
  async function nbLoadImportedStrips(relPaths) {
    const nb = ensureNotebook();
    const blot = nbActiveBlot();
    let loadedCount = 0;
    const failedNames = [];
    for (const relPath of relPaths) {
      const guess = inferProteinFromFilename(relPath);
      let slot = null;
      let createdTemp = false;
      if (guess.proteinRole === 'internal') {
        slot = blot.strips.find(s => s.role === 'internal' && !s.path);
      }
      if (!slot) slot = blot.strips.find(s => s.role === 'target' && !s.path);
      if (!slot && guess.proteinRole !== 'internal') {
        nbStripSeq++;
        slot = makeEmptyStrip(blot.id, 'target', Date.now().toString(36) + '-' + nbStripSeq);
        blot.strips.push(slot);
        createdTemp = true;
      }
      if (!slot) slot = blot.strips.find(s => !s.path) || blot.strips[0];
      if (!slot) {
        failedNames.push(relPath.split(/[/\\]/).pop() || relPath);
        continue;
      }
      try {
        await nbOpenStripImage(slot.slotId, relPath);
        if (slot.path === relPath && slot.profile) {
          loadedCount++;
        } else {
          if (createdTemp) blot.strips = blot.strips.filter(s => s.slotId !== slot.slotId);
          failedNames.push(relPath.split(/[/\\]/).pop() || relPath);
        }
      } catch (_) {
        if (createdTemp) blot.strips = blot.strips.filter(s => s.slotId !== slot.slotId);
        failedNames.push(relPath.split(/[/\\]/).pop() || relPath);
      }
    }
    return { loadedCount, failedNames };
  }
  function mergeImportedProjectMeta(res) {
    if (!res || typeof res !== 'object') return;
    if (Array.isArray(res.files)) state.files = res.files;
    if (state.project && (!res.projectPath || res.projectPath === state.project.projectPath)) {
      state.project = { ...state.project, ...res };
    } else if (!state.project && res.projectPath) {
      state.project = res;
    }
  }
  window.__imagesDropped = async response => {
    if (!response?.ok) return showError(response?.error || '拖入图片导入失败');
    const res = response.result || {};
    mergeImportedProjectMeta(res);
    const relPaths = extractImportedPaths(res);
    if (!relPaths.length) return toast('未检测到可导入的新图片');
    if (state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
      const { loadedCount, failedNames } = await nbLoadImportedStrips(relPaths);
      if (loadedCount > 0 && failedNames.length === 0) {
        toast(`已拖入并载入 ${loadedCount} 张条带图`);
      } else if (loadedCount > 0) {
        render();
        toast(`已载入 ${loadedCount} 张条带图，${failedNames.length} 张失败（${failedNames.join('、')}）`);
      } else {
        render();
        toast(`拖入图片载入失败（${failedNames.join('、') || '无法读取'}），已清理空槽位`);
      }
      return;
    }
    if (state.scene === 'wb' && ['wound', 'transwell', 'if_ihc'].includes(state.quant.mode)) {
      try {
        await openImage(relPaths[0], state.quant.channel);
        toast(`已拖入 ${relPaths.length} 张图片并载入当前画布`);
      } catch (_) {
        render();
        toast('已导入图片到项目，但载入画布失败');
      }
      return;
    }
    render();
    toast(`已导入 ${relPaths.length} 张图片到项目`);
  };
  window.__imagesImported = async response => {
    const targetSlotId = state.quant.pendingImportSlotId || null;
    state.quant.pendingImportSlotId = null;
    if (!response?.ok) return showError(response?.error || '导入图片失败');
    const res = response.result || {};
    mergeImportedProjectMeta(res);
    const relPaths = extractImportedPaths(res);
    if (!relPaths.length) {
      render();
      return toast('未检测到可导入的新图片');
    }
    if (targetSlotId && nbFindStrip(targetSlotId)) {
      let loadedCount = 0;
      const failedNames = [];
      try {
        await nbOpenStripImage(targetSlotId, relPaths[0]);
        const hit = nbFindStrip(targetSlotId);
        if (hit?.strip?.path === relPaths[0] && hit.strip.profile) loadedCount++;
        else failedNames.push(relPaths[0].split(/[/\\]/).pop() || relPaths[0]);
      } catch (_) {
        failedNames.push(relPaths[0].split(/[/\\]/).pop() || relPaths[0]);
      }
      if (relPaths.length > 1) {
        const rest = await nbLoadImportedStrips(relPaths.slice(1));
        loadedCount += rest.loadedCount;
        failedNames.push(...rest.failedNames);
      }
      if (loadedCount > 0 && failedNames.length === 0) {
        toast(`已导入并载入 ${loadedCount} 张条带图`);
      } else if (loadedCount > 0) {
        render();
        toast(`已载入 ${loadedCount} 张条带图，${failedNames.length} 张失败（${failedNames.join('、')}）`);
      } else {
        render();
        toast(`导入图片载入失败（${failedNames.join('、') || '无法读取'}）`);
      }
      return;
    }
    if (state.scene === 'wb' && ['wound', 'transwell', 'if_ihc'].includes(state.quant.mode)) {
      try {
        await openImage(relPaths[0], state.quant.channel);
        toast(`已导入 ${relPaths.length} 张图片并载入当前画布`);
      } catch (_) {
        render();
        toast('已导入图片到项目，但载入画布失败');
      }
      return;
    }
    if (state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
      const { loadedCount, failedNames } = await nbLoadImportedStrips(relPaths);
      if (loadedCount > 0 && failedNames.length === 0) {
        toast(`已导入并载入 ${loadedCount} 张条带图`);
      } else if (loadedCount > 0) {
        render();
        toast(`已载入 ${loadedCount} 张条带图，${failedNames.length} 张失败（${failedNames.join('、')}）`);
      } else {
        render();
        toast(`导入图片载入失败（${failedNames.join('、') || '无法读取'}）`);
      }
      return;
    }
    if (state.scene === 'wb') {
      try {
        await openImage(relPaths[0], state.quant.channel);
        toast(`已导入 ${relPaths.length} 张图片并载入画布`);
      } catch (_) {
        render();
      }
      return;
    }
    render();
    toast(`已导入 ${relPaths.length} 张图片到项目`);
  };
  // Hide debug QA control unless explicitly requested in dev/test URL or runtime flag.
  try {
    const showQa = (typeof window !== 'undefined' && (window.__LABARCHIVE_SHOW_QA__ === true || /\bqa=1\b/.test(String(window.location?.search || ''))));
    const qaBtn = $('btn-qa');
    if (qaBtn) qaBtn.hidden = !showQa;
  } catch (_) {}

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
  function errorText(error) {
    let message = typeof error === 'string' ? error : (error?.message || '操作失败');
    for (const part of [error?.details?.detail, error?.reason]) {
      if (typeof part === 'string' && part.trim() && !message.includes(part)) message += ' · ' + part;
    }
    return message;
  }
  function showError(error) {
    const message = errorText(error);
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

  function workLabel(method,p){
    if(!projectLease.projectSessionId)return '';
    if(method==='image.open'||method==='wb_slot.open')return 'ImageJ 解码与预览';
    if(method==='image.measure'||method==='image.measure_batch')return 'ImageJ 测量';
    if((method==='data.import_files'&&!p?.addToCck8)||method==='table.import_spreadsheets'||(method==='host.importDataFiles'&&p?.mode==='prism'))return '读取并校验工作簿';
    if(p?.refit)return '重新拟合关联曲线';
    if(method==='prism.analysis.run'&&!p?.action)return '统计分析与拟合';
    return '';
  }
  async function prepareWork(method,params,label){
    if(activeWork)throw Error('已有任务进行中，请勿重复提交');
    const lease=projectLease,scene=state.scene,epoch=imageEpoch;
    const version=method==='image.measure'?maskKey():null;
    const box=document.createElement('div');
    box.id='local-operation';box.setAttribute('role','status');
    box.innerHTML='<span></span><button type="button" class="btn btn-sm">取消</button>';
    const message=box.querySelector('span'),button=box.querySelector('button');
    let release;
    const job=activeWork={cancel:false,committing:false,done:new Promise(resolve=>{release=resolve;})};
    message.textContent=label+'…';
    button.onclick=()=>{
      if(job.committing)return;
      job.cancel=true;button.disabled=true;message.textContent='已请求取消，等待当前计算结束…';
    };
    const display=setTimeout(()=>{if(activeWork===job)document.body.appendChild(box);},120);
    try{
      const ready=await request(method,{...params,prepareCommit:true},lease);
      if(!ready?.pendingTicket)return ready;
      const stale=scene!==state.scene||lease!==projectLease||
        (method.startsWith('image.')&&(epoch!==imageEpoch||(version!==null&&version!==maskKey())));
      job.committing=!(job.cancel||stale);
      button.disabled=true;
      message.textContent=job.committing?(method==='image.open'?'正在切换图像…':'正在写入并刷新，不能取消…'):'正在丢弃计算结果…';
      const result=await request('operation.finish',{ticket:ready.pendingTicket,commit:job.committing},lease);
      if(!job.committing)throw Object.assign(Error('已取消，未提交结果'),{reason:'user_cancelled'});
      return result;
    }finally{
      clearTimeout(display);box.remove();activeWork=null;release();
    }
  }
  async function call(method, params) {
    const label=workLabel(method,params);
    try { return label?await prepareWork(method,params,label):await request(method, params); }
    catch (error) { showError(error); throw error; }
  }
  function native(method, params = {}) {
    window.webkit.messageHandlers.labarchive.postMessage({ id: ++state.rpcSeq, method, params });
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
  function formatWbPairTsv(pairs, includeExcluded = false, source = null) {
    const header = '膜组\t泳道\t分组\t目的蛋白\t目的灰度\t内参蛋白\t内参灰度\t原始比值\t归1表达量\t源图文件名\t测量模式\t位深\t框坐标(x,y,w,h)\t背景均值\t饱和占比%';
    const lines = [source ? header + '\t计算来源' : header];
    for (const p of pairs || []) {
      if (p.excluded && !includeExcluded) continue;
      const src = [p.targetImageFile, p.internalImageFile].filter(Boolean).join(', ');
      const fn = v => v == null || !Number.isFinite(Number(v)) ? '' : String(Number(Number(v).toPrecision(6)));
      const boxStr = p.box ? `${p.box.x},${p.box.y},${p.box.width},${p.box.height}` : '';
      const satStr = p.saturatedPct != null && Number.isFinite(Number(p.saturatedPct)) ? (Number(p.saturatedPct) * 100).toFixed(2) : '';
      const qm = p.quantMethod === 'uniform_box' ? '等宽框逐道' : (p.quantMethod === 'profile_peak' ? '波峰切分' : '');
      lines.push([p.blotId || '', p.laneIndex || '', p.group || '', p.targetProtein || '',
        fn(p.targetValue), p.internalProtein || '', fn(p.internalValue), fn(p.rawRatio),
        fn(p.normalizedValue), src, qm, p.bitDepth ? `${p.bitDepth}-bit` : '', boxStr,
        fn(p.bgMean), satStr, ...(source ? [JSON.stringify(source)] : [])].join('\t'));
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
    if (!project || !project.projectPath) {
      state.project = null;
      renderWelcome();
      return;
    }
    projectLease = Object.freeze({projectId:project.projectId, projectSessionId:project.projectSessionId});
    for (const pending of nbRotPending.values()) clearTimeout(pending.timer);
    nbRotPending.clear();
    nbSlotReqSeq.clear();
    deleting = new Set();
    prism.reset();
    cck8?.reset?.();
    state.gridRole='experiment';
    resetImageContext();
    state.lastBatchWrite = null;
    state.quant.wbMeta = { wbBlots: [], wbSuggestedPairs: [], blotLaneTemplates: {} };
    state.wbNotebook = null;
    state.wbNotebookUndo = [];
    state.wbNotebookRedo = [];
    state.quant.thresholdMask = null;
    state.quant.transwellMeta = null;
    state.quant.independentFields=false;
    state.quant.pendingImportSlotId = null;
    state.modeImageMap = { wb: null, wound: null, transwell: null, if_ihc: null };
    state.quant.roiUndoStack = [];state.quant.roiRedoStack = [];
    ++nbSaveRevision;
    if (nbSaveTimer) { clearTimeout(nbSaveTimer); nbSaveTimer = null; }
    state.project = project;
    if ($('cloud-badge')) {
      $('cloud-badge').hidden = false;
      $('cloud-badge').onclick = () => { openCloudDrawer(); };
      cloudStatus();
    }
    state.files = project.files || [];
    if (project.wbNotebook && Array.isArray(project.wbNotebook.blots) && project.wbNotebook.blots.length) {
      nbHydrateFromSaved(project.wbNotebook);
    }
    loadUserPresets().then(() => { if (state.scene === 'wb' && state.quant.profile) refreshChoices(); }).catch(() => {});
    state.scene = 'hub';
    state.grid = null;
    state.wbGrid = null;
    state.stats = null;
    state.image = null;
    state.roi = null;
    state.quant.points = [];
    state.transwellMarkers = [];
    state.document = null;
    state.references = null;
    const displayName = project.name || String(project.projectPath).split(/[/\\]/).filter(Boolean).pop() || '本地项目';
    $('project-path').textContent = displayName;
    $('project-path').title = project.projectPath || '';
    const warns = Array.isArray(project.warnings) ? project.warnings.filter(Boolean) : [];
    const bar = $('alert-bar');
    if (warns.length) {
      bar.hidden = false;
      bar.className = 'alert-bar warn';
      bar.innerHTML = `<span>${esc(warns.join(' · '))}</span>`;
    } else {
      bar.hidden = true;
    }
    render();
    refreshActiveScene({ skipSummaryRefresh: true }).catch(() => {});
    if (project.wbNotebook?.blots?.length) {
      nbRestoreStrips(project.projectId).catch(() => {});
    }
    toast(`已打开项目：${displayName}`);
  }
  async function refreshProject() {
    try {
      const summary = await request('project.summary');
      if (!summary?.projectId || !summary?.projectPath) {
        state.project = null;
        renderWelcome();
        try {
          const rec = await request('host.getRecentProjects');
          if (Array.isArray(rec?.projects)) { state.recentProjects = rec.projects; renderWelcome(); }
        } catch (_) {}
        return;
      }
      acceptProject(summary);
    } catch (error) {
      state.project = null;
      renderWelcome();
      if (error?.reason !== 'project_not_open') showError(error);
    }
  }
  async function refreshActiveScene(opts = {}) {
    if (!state.project) return;
    const pRef = state.project;
    if (!['hub', 'wb', 'cck8', 'data'].includes(state.scene)) state.scene = 'wb';
    if (state.scene === 'hub') {
      prism.stopObservers?.();
      if (!opts?.skipSummaryRefresh) {
        try {
          const fresh = await request('project.summary');
          if (state.project === pRef && fresh?.projectId === state.project.projectId) {
            state.project.hubStats = fresh.hubStats || state.project.hubStats;
            state.project.saveStage = fresh.saveStage || state.project.saveStage;
            state.project.fileCount = fresh.fileCount ?? state.project.fileCount;
            if (Array.isArray(fresh.files) && fresh.files.length >= (state.files?.length || 0)) {
              state.files = fresh.files;
            }
          }
        } catch (_) {}
      }
      if (state.project !== pRef || state.scene !== 'hub') return;
    } else if (state.scene === 'cck8') {
      prism.stopObservers?.();
      if (cck8) await cck8.load();
      if (state.project !== pRef || state.scene !== 'cck8') return;
    } else if (state.scene === 'data') {
      await prism.load();
      if (state.project !== pRef || state.scene !== 'data') return;
      try { state.stats = await request('stats.view'); } catch (_) { state.stats = null; }
      if (state.project !== pRef || state.scene !== 'data') return;
      state.statsSource = state.stats?.source || state.statsSource;
      state.gridRole = state.statsSource === 'image' ? 'wb' : state.gridRole === 'wb' ? 'experiment' : state.gridRole;
      try { state.grid = await request('grid.open', { role: state.gridRole }); }
      catch (error) { state.grid = null; if(error.reason!=='workbook_not_found')showError(error); }
      if (state.project !== pRef || state.scene !== 'data') return;
    } else if (state.scene === 'wb') {
      prism.stopObservers?.();
      try { state.wbGrid = await request('grid.view', { role: 'wb' }); }
      catch (_) { state.wbGrid = null; }
      if (state.project !== pRef || state.scene !== 'wb') return;
      try { state.stats = await request('stats.view'); } catch (_) {}
      if (state.project !== pRef || state.scene !== 'wb') return;
      const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
      if (state.quant.mode === 'wb' && state.quant.wbLayout === 'legacy' && images.length && (!state.image || !images.some(item => item.path === state.image.path))) {
        const importedFirst = images.find(item => item.path === state.project.roles?.image);
        const preferred = importedFirst || images.find(item => item.path.toLowerCase().includes('wb-band-01')) || images[0];
        try { await openImage(preferred.path, state.quant.channel); }
        catch (error) { /* call() already reported the failed open or scan. */ }
        if (state.project !== pRef || state.scene !== 'wb') return;
      }
      if (state.quant.wbLayout !== 'legacy' && state.quant.mode === 'wb') {
        ensureNotebook();
      }
    }
    if (state.project !== pRef) return;
    render();
  }
  function renderWelcome() {
    if ($('cloud-badge')) $('cloud-badge').hidden = true;
    closeCloudDrawer({ restoreFocus: false });
    updateShell();
    const recent = Array.isArray(state.recentProjects) ? state.recentProjects.filter(r => r?.path) : [];
    const recentHtml = recent.length ? `<div class="project-empty-recent">
      <div class="project-empty-recent-title">最近打开</div>
      ${recent.map(r => {
        const name = r.name || r.path.split(/[/\\]/).filter(Boolean).pop() || '本地项目';
        const meta = r.modifiedAt || r.updatedAt || '本地项目';
        return `<button type="button" class="recent-project-btn" data-open-recent="${esc(r.path)}" title="${esc(r.path)}"><span class="recent-project-row1"><strong class="recent-project-name">${esc(name)}</strong><span class="recent-project-meta">${esc(meta)}</span></span><span class="recent-project-path">${esc(r.path)}</span></button>`;
      }).join('')}
    </div>` : '';
    $('stage').innerHTML = `<div class="work-content"><section class="work-card project-empty">
      <img src="app-icon.png" alt="实验档案" class="brand-icon-img is-welcome" width="48" height="48">
      <h1 class="work-title" style="font-size:20px;margin:0">实验档案工作站</h1>
      <p class="work-muted" style="margin:0;font-weight:600;color:var(--ink-2)">纯粹的科研图像定量与统计作图工具（NIH ImageJ 1.54p · SciPy · Prism 级出图）</p>
      <p class="work-muted project-empty-sub" style="margin:0">打开、新建或直接拖入项目文件夹，即刻开展 WB、划痕、Transwell 与 IF-IHC 定量作图。</p>
      <div class="work-actions" style="justify-content:center;margin-top:6px">
        <button class="btn btn-primary" id="welcome-open" data-action="host-open">打开项目文件夹…</button>
        <button class="btn" id="welcome-demo" data-action="host-demo">新建示例项目…</button>
      </div>
      ${recentHtml}
    </section></div>`;
  }
  function currentRoute() {
    if (state.scene === 'data') return prism.active() ? 'prism' : state.gridRole;
    return 'wb';
  }
  async function runAppHistory(kind) {
    if (!state.project) return;
    if (state.scene === 'cck8') {
      if (kind === 'redo') await cck8?.redo?.();
      else await cck8?.undo?.();
      updateShell();
      return;
    }
    if (state.scene === 'data' && prism.active?.() && prism.runHistory) {
      await prism.runHistory(kind);
    } else if (state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy'
               && (kind === 'redo' ? state.wbNotebookRedo?.length : state.wbNotebookUndo?.length)) {
      await nbRunHistory(kind);
    } else {
      await call(kind === 'redo' ? 'history.redo' : 'history.undo', { role: currentRoute() });
      await refreshAll();
    }
  }
  function updateShell() {
    if (!['hub', 'wb', 'cck8', 'data'].includes(state.scene)) state.scene = 'wb';
    if (typeof window !== 'undefined') window.__LABARCHIVE_SCENE__ = state.scene;
    const activeExpLabels = { wb: 'WB 定量', wound: '细胞划痕', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    if (state.scene === 'cck8') state.lastExpScene = 'cck8';
    else if (state.scene === 'wb') state.lastExpScene = 'wb';
    const expBtn = $('btn-active-exp');
    const expLabel = $('active-exp-label');
    const expTarget = (state.scene === 'cck8' || (state.scene === 'data' && state.lastExpScene === 'cck8')) ? 'cck8' : 'wb';
    if (expBtn && expLabel) {
      expBtn.dataset.sceneGo = expTarget;
      expLabel.textContent = expTarget === 'cck8' ? 'CCK-8 增殖/毒性' : (activeExpLabels[state.quant.mode] || '图像定量');
    }
    document.querySelectorAll('[data-scene-go]').forEach(button => {
      const target = button.dataset.sceneGo;
      const isActive = Boolean(state.project) && (target === state.scene);
      button.classList.toggle('is-active', isActive);
    });
    const env = {
      hub: '项目实验大厅',
      wb: activeExpLabels[state.quant.mode] || '图像定量工作区',
      cck8: 'CCK-8 增殖与毒性工作区',
      data: '数据与作图工作区',
    }[state.scene];
    $('env-tag').textContent = state.project ? (env + (
      state.scene === 'wb' ? ' · ImageJ1 1.54p + SciPy' :
      state.scene === 'cck8' ? ' · openpyxl + SciPy' :
      state.scene === 'data' ? ' · Prism · SciPy / NumPy' :
      ' · 实验专精工作站'
    )) : '';
    const wbNext = (state.project && state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy')
      ? nbNextActionState(nbComputeResults(), ensureNotebook()) : null;
    const nonWbRowsCount = (state.project && state.scene === 'wb' && state.quant.mode !== 'wb')
      ? quantImageRows().filter(r => r.cells?.F?.value === state.quant.mode).length : 0;
    const wbNextLabel = wbNext ? wbNext.footerLabel
      : (state.quant.mode !== 'wb' && nonWbRowsCount > 0 ? '一键送入 Prism 作图 →' : '直接进入数据与作图 →');
    const wbGuideBtnText = wbNextLabel.replace(/\s*→$/, '');
    const showGuide = Boolean(state.project && state.guideOn);
    $('guide-strip').hidden = !showGuide;
    $('guide-strip').innerHTML = showGuide ? `<div class="guide-left"><span class="guide-badge">本步指引</span>
      <span>${esc({
        hub: '从下方实验大厅选择本次要开展的专项实验（WB / 划痕 / Transwell / IF-IHC / CCK-8 / 通用 Excel 导入），或直接进入 Prism 作图中心',
        wb: `目标：框选条带或测区完成定量 → 下一步：核对结果后点底部「${wbGuideBtnText}」 → 完成标志：结果自动存盘并可随时作图`,
        cck8: '目标：批量导入多时间点 96 孔板 Excel/CSV 并分配空白/对照/实验组 → 下一步：点右侧「一键生成 Prism 数据表与科研图」',
        data: '目标：整理数据、权威统计与发表级出图 → 下一步：调样式或点右上「导出 ▾」贴进 AI / PPT → 完成标志：结果自动存盘并随时可导出',
      }[state.scene])}</span></div>
      <button class="btn btn-ghost btn-sm" id="btn-guide-hide">收起引导 ×</button>` : '';
    if ($('btn-guide')) {
      $('btn-guide').hidden = !state.project;
      $('btn-guide').classList.toggle('is-active', Boolean(state.project && state.guideOn));
    }
    if ($('btn-undo')) {
      $('btn-undo').hidden = !state.project || state.scene === 'hub';
      $('btn-undo').disabled = state.scene === 'cck8' ? !cck8?.canUndo?.() : false;
    }
    if ($('btn-redo')) {
      $('btn-redo').hidden = !state.project || state.scene === 'hub';
      $('btn-redo').disabled = state.scene === 'cck8' ? !cck8?.canRedo?.() : false;
    }
    if ($('auto-save-hint')) {
      $('auto-save-hint').hidden = !state.project;
      const ss = state.project?.saveStage || 'clean';
      const saving = Boolean(nbSaveTimer || nbSaveInFlight || state.wbNotebook?.syncStatus === 'saving');
      const saveErr = state.wbNotebook?.syncStatus === 'error';
      if(state.scene==='cck8' && cck8?.getState?.().locked){
        $('auto-save-hint').textContent='● 孔板已锁定';
        $('auto-save-hint').title='会话损坏，已暂停编辑';
      } else if (saving) {
        $('auto-save-hint').textContent = '保存中…';
        $('auto-save-hint').title = '正在保存修改到项目目录…';
      } else if (saveErr) {
        $('auto-save-hint').textContent = '● 保存失败';
        $('auto-save-hint').title = '自动保存失败，请按 ⌘S 重试';
      } else {
        $('auto-save-hint').textContent = ss === 'conflict' ? '● 外部改动' : (ss === 'readonly' ? '● 只读' : '● 已保存');
        $('auto-save-hint').title = ss === 'conflict' ? '发现外部改动，请注意备份' : (ss === 'readonly' ? '当前项目为只读模式' : '结果已自动保存');
      }
    }
    if ($('project-path')) {
      $('project-path').textContent = state.project ? (state.project.name || String(state.project.projectPath || '').split(/[/\\]/).filter(Boolean).pop() || '本地项目') : '尚未打开项目';
      $('project-path').title = state.project?.projectPath || '';
    }
    if (!state.project) {
      $('btn-step-prev').hidden = true;
      $('btn-step-prev').disabled = true;
      $('btn-step-prev').textContent = '← 已是首步';
      $('btn-step-next').hidden = true;
      $('btn-step-next').disabled = true;
    } else if (state.scene === 'hub') {
      $('btn-step-prev').hidden = true;
      $('btn-step-prev').disabled = true;
      $('btn-step-next').hidden = false;
      $('btn-step-next').disabled = false;
      $('btn-step-next').textContent = '进入 Prism 作图中心 →';
    } else {
      const showPrev = state.scene === 'data' || state.scene === 'cck8';
      $('btn-step-prev').hidden = !showPrev;
      $('btn-step-prev').disabled = !showPrev;
      const backLabel = state.lastExpScene === 'cck8' ? '← 返回 CCK-8' : '← 返回图像定量';
      $('btn-step-prev').textContent = state.scene === 'data' ? backLabel : (state.scene === 'cck8' ? '← 返回实验大厅' : '← 已是首步');
      if (state.scene === 'data') {
        $('btn-step-next').hidden = true;
        $('btn-step-next').disabled = true;
      } else if (state.scene === 'cck8') {
        $('btn-step-next').hidden = false;
        $('btn-step-next').disabled = false;
        $('btn-step-next').textContent = '直接进入数据与作图 →';
      } else {
        $('btn-step-next').hidden = false;
        $('btn-step-next').disabled = false;
        $('btn-step-next').textContent = wbNextLabel;
      }
    }
    $('foot-status').textContent = state.project ? `${env} · ${state.project.name || state.project.projectPath}` : '尚未打开项目';
    const wbHistTip = (state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy')
      ? { undo: (state.wbNotebookUndo || []).length, redo: (state.wbNotebookRedo || []).length } : null;
    const histTip = state.scene === 'data' && prism.historyHint ? prism.historyHint() : wbHistTip;
    if ($('btn-undo')) $('btn-undo').title = histTip ? `撤销当前修改 (⌘Z) · 可撤销 ${histTip.undo} 步` : '撤销当前修改 (⌘Z)';
    if ($('btn-redo')) $('btn-redo').title = histTip ? `重做 (⇧⌘Z) · 可重做 ${histTip.redo} 步` : '重做 (⇧⌘Z)';
    if(state.scene==='wb'&&state.quant.mode!=='wb'){
      if($('btn-undo'))$('btn-undo').title='撤销项目记录 (⌘Z)，选区和点位请用参数栏';
      if($('btn-redo'))$('btn-redo').title='重做项目记录 (⇧⌘Z)';
    }
    const prismOn = state.scene === 'data' && prism.active?.();
    const dataFoot = prismOn ? (prism.activeSummary?.() || '数据与作图工作区') : '';
    const hs = state.project?.hubStats || {};
    $('foot-metric').textContent = !state.project ? '请选择或新建本地项目文件夹' :
      prismOn ? dataFoot :
      state.scene === 'hub' ? `图像 ${hs.images ?? 0} · 数据表 ${hs.prismTables ?? 0} · 科研图 ${hs.prismGraphs ?? 0} · CCK-8 板 ${hs.cck8Sources ?? 0}` :
      state.scene === 'cck8' ? `CCK-8 多源酶标仪工作台 · openpyxl + SciPy` :
      state.scene === 'data' && state.stats?.result?.values ?
      `${state.stats.result.values.pValue == null ? 'F = ' + Number(state.stats.result.values.fValue).toFixed(3) : 'P = ' + humanP(state.stats.result.values.pValue)} · ${humanMethod(state.stats.result.values.method)}` :
      state.scene === 'data' && state.stats?.error ? state.stats.error.message :
      state.scene === 'wb' && state.image ? `${state.image.path} · ImageJ1` :
      `项目文件 ${state.project.fileCount || 0} 个 · 已自动保存`;
  }
  function renderHub() {
    const p = state.project || {};
    const hs = p.hubStats || {};
    const displayName = p.name || String(p.projectPath || '').split(/[/\\]/).filter(Boolean).pop() || '当前科研项目';
    const wbHas = (hs.wbStrips || 0) + (hs.wbRecords || 0);
    const badge = (n, unit) => n > 0 ? `<span class="hub-card-badge is-live">${n} ${unit}</span>` : '<span class="hub-card-badge">点击开始</span>';
    $('stage').innerHTML = `<div class="work-content hub-stage" id="experiment-hub">
      <div class="hub-hero">
        <div class="hub-hero-left">
          <div class="hub-kicker">实验大厅 · EXPERIMENT HUB</div>
          <h1 class="hub-title">${esc(displayName)}</h1>
          <p class="hub-sub">按实验类型进入专注工作台，所有测量与酶标仪计算均自动保存并直连 Prism 统计出图。</p>
        </div>
        <div class="hub-hero-right">
          <div class="hub-stat-pills">
            <span class="hub-pill"><strong>${hs.images ?? 0}</strong> 图像</span>
            <span class="hub-pill"><strong>${hs.prismTables ?? 0}</strong> 数据表</span>
            <span class="hub-pill"><strong>${hs.prismGraphs ?? 0}</strong> 科研图</span>
            <span class="hub-pill"><strong>${hs.prismFigures ?? 0}</strong> 拼版</span>
          </div>
        </div>
      </div>

      <section class="hub-section" data-hub-section="image">
        <div class="hub-sec-hd">
          <div><h2 class="hub-sec-title">图像定量专精实验</h2><span class="hub-sec-sub">权威 NIH ImageJ1 1.54p 引擎 · 原图全程只读</span></div>
        </div>
        <div class="hub-grid cols-4">
          <button type="button" class="hub-card" data-hub-enter="wb">
            <div class="hub-card-top"><span class="hub-icon is-wb">WB</span>${badge(wbHas, '条带/记录')}</div>
            <div class="hub-card-name">Western Blot (WB)</div>
            <p class="hub-card-desc">胶条记录本、多块重复胶、等宽框定量与内参归一化，一键直出发表图。</p>
          </button>
          <button type="button" class="hub-card" data-hub-enter="wound">
            <div class="hub-card-top"><span class="hub-icon is-wound">划</span>${badge(hs.woundRecords || 0, '条记录')}</div>
            <div class="hub-card-name">细胞划痕 (Wound Healing)</div>
            <p class="hub-card-desc">多时间点划痕空白面积、实时阈值掩膜叠加、双向动态愈合率测算。</p>
          </button>
          <button type="button" class="hub-card" data-hub-enter="transwell">
            <div class="hub-card-top"><span class="hub-icon is-tw">TW</span>${badge(hs.transwellRecords || 0, '条记录')}</div>
            <div class="hub-card-name">Transwell 迁移/侵袭</div>
            <p class="hub-card-desc">EDM 粘连分水岭自动计数、手动补点删点、多视野密度汇总。</p>
          </button>
          <button type="button" class="hub-card" data-hub-enter="if_ihc">
            <div class="hub-card-top"><span class="hub-icon is-if">IF</span>${badge(hs.ifIhcRecords || 0, '条记录')}</div>
            <div class="hub-card-name">免疫荧光 / 组化 (IF / IHC)</div>
            <p class="hub-card-desc">单通道分离阈值、阳性面积占比、平均荧光强度 MFI 与面均强度。</p>
          </button>
        </div>
      </section>

      <section class="hub-section" data-hub-section="plate">
        <div class="hub-sec-hd">
          <div><h2 class="hub-sec-title">酶标仪与表格实验</h2><span class="hub-sec-sub">权威 openpyxl + NumPy / SciPy 引擎 · 多文件多时间点批量导入</span></div>
        </div>
        <div class="hub-grid cols-2">
          <button type="button" class="hub-card is-featured" data-hub-enter="cck8">
            <div class="hub-card-top"><span class="hub-icon is-cck8">96</span>${badge(hs.cck8Sources || 0, '份孔板')}</div>
            <div class="hub-card-name">CCK-8 细胞增殖与毒性</div>
            <p class="hub-card-desc">多文件 / 多时间点 Excel (<code>.xlsx</code>/<code>.csv</code>/<code>.tsv</code>) 批量导入、96 孔板可视化排板映射、各板独立扣空白算活力% / 增殖倍数 / 4PL IC50、一键直出科研图。</p>
          </button>
          <button type="button" class="hub-card" data-hub-enter="excel_import">
            <div class="hub-card-top"><span class="hub-icon is-xls">XL</span>${badge(hs.dataFiles || 0, '份表格')}</div>
            <div class="hub-card-name">通用多源 Excel / CSV 导入作图</div>
            <p class="hub-card-desc">同时导入 1 个或多个 Excel / CSV 表格，支持按时间点合并、纵向追加或分表导入，直接进入 Prism 统计检验与发表级作图。</p>
          </button>
        </div>
      </section>

      <section class="hub-section" data-hub-section="prism">
        <div class="hub-sec-hd">
          <div><h2 class="hub-sec-title">项目汇总与出图中心</h2><span class="hub-sec-sub">Prism 级统计分析 · SCI 配色与矢量导出 · 多图综合拼版</span></div>
        </div>
        <div class="hub-grid cols-1">
          <button type="button" class="hub-card is-prism-wide" data-hub-enter="data">
            <div class="hub-prism-left">
              <span class="hub-icon is-prism">PR</span>
              <div>
                <div class="hub-card-name">数据统计与科研作图中心（Prism 工作台）</div>
                <p class="hub-card-desc">统一管理本项目全部实验生成的数据表、ANOVA / t 检验 / 4PL 拟合、顶刊图表样式与多图拼版导出。</p>
              </div>
            </div>
            <div class="hub-prism-counts">
              <span><strong>${hs.prismTables ?? 0}</strong> 数据表</span>
              <span><strong>${hs.prismAnalyses ?? 0}</strong> 统计分析</span>
              <span><strong>${hs.prismGraphs ?? 0}</strong> 科研图表</span>
              <span><strong>${hs.prismFigures ?? 0}</strong> 多图拼版</span>
            </div>
          </button>
        </div>
      </section>
    </div>`;
  }
  function renderCck8() {
    const stage = $('stage');
    if (!cck8) {
      stage.innerHTML = '<div class="work-content"><section class="work-card"><p class="work-muted">CCK-8 模块未加载。</p></section></div>';
      return;
    }
    stage.innerHTML = cck8.renderHtml();
    cck8.bind(stage);
  }
  function render() {
    cancelDrag();
    if (!state.project) return renderWelcome();
    updateShell();
    try {
      if (state.scene === 'hub') renderHub();
      else if (state.scene === 'cck8') renderCck8();
      else if (state.scene === 'data') renderData();
      else renderWB();
    } catch (error) {
      $('stage').innerHTML = `<div class="work-content"><section class="work-card"><h2 class="work-title">视图渲染异常</h2><p class="work-muted">已安全隔离错误，其他页面仍可正常切换。</p><div class="error-line">${esc(error?.message || '未知界面错误')}</div></section></div>`;
      toast('切换视图时遇到错误，请重试');
    }
  }
  function selectFiles(extension) {
    return state.files.filter(f => extension.includes(f.extension));
  }
  function fileSelect(id, files, current, action, placeholder = '') {
    const emptyOpt = (!current && placeholder) ? `<option value="" selected>${esc(placeholder)}</option>` : '';
    return `<select id="${id}" class="work-select" data-action="${action}">
      ${files.length ? emptyOpt + files.map(f => `<option value="${esc(f.path)}" ${f.path === current ? 'selected' : ''}>${esc(f.path)}</option>`).join('') : '<option value="">项目内无匹配文件</option>'}
    </select>`;
  }
  function options(values, selected, labels = {}) {
    return (values || []).map(value => `<option value="${esc(value)}" ${value === selected ? 'selected' : ''}>${esc(labels[value] || value)}</option>`).join('');
  }
  function quantImageRows(rawRows = null) {
    const HEADER_A = new Set(['记录编号', '记录', 'rowId', 'ID', 'id']);
    const HEADER_F = new Set(['实验模式', '模式', 'mode', 'Mode']);
    const items = Array.isArray(rawRows) ? rawRows : (state.wbGrid?.rows || []);
    return items.filter(row => {
      const a = String(row.cells?.A?.value ?? '').trim();
      const f = String(row.cells?.F?.value ?? '').trim();
      if (!a || !f) return false;
      if (row.row === 1 && (HEADER_A.has(a) || HEADER_F.has(f))) return false;
      if (HEADER_A.has(a) && HEADER_F.has(f)) return false;
      return true;
    });
  }
  function fmtPhysicalArea(areaUm2, areaPx, calibrated = state.quant.calibrated) {
    const pxNum = Number(areaPx);
    const pxText = areaPx != null && Number.isFinite(pxNum) ? `${Math.round(pxNum).toLocaleString('en-US')} px²` : '—';
    const umNum = Number(areaUm2);
    if (!calibrated || areaUm2 == null || !Number.isFinite(umNum)) return { primary: pxText, secondary: '', calibrated: false };
    const main = umNum >= 1e6
      ? `${(umNum / 1e6).toFixed(3)} mm²`
      : (umNum >= 1000 ? `${Math.round(umNum).toLocaleString('en-US')} μm²` : `${umNum.toFixed(1)} μm²`);
    return { primary: main, secondary: pxText, calibrated: true };
  }
  function nonWbPreviewFilterStyle() {
    const q = state.quant;
    const b = Math.max(0.5, Math.min(2.0, Number(q.previewBrightness ?? 1.0)));
    const c = Math.max(0.5, Math.min(2.0, Number(q.previewContrast ?? 1.0)));
    const inv = !!q.previewInvert;
    if (Math.abs(b - 1) < 1e-3 && Math.abs(c - 1) < 1e-3 && !inv) return '';
    const parts = [];
    if (Math.abs(b - 1) >= 1e-3) parts.push(`brightness(${b.toFixed(2)})`);
    if (Math.abs(c - 1) >= 1e-3) parts.push(`contrast(${c.toFixed(2)})`);
    if (inv) parts.push('invert(100%)');
    return `filter:${parts.join(' ')}`;
  }
  function applyNonWbPreviewFilterDom() {
    const img = $('wb-image');
    if (img) {
      const st = nonWbPreviewFilterStyle();
      img.style.filter = st ? st.slice(7) : '';
    }
    const q = state.quant;
    const prevChanged = Math.abs(Number(q.previewBrightness ?? 1) - 1) > 1e-3 ||
      Math.abs(Number(q.previewContrast ?? 1) - 1) > 1e-3 || !!q.previewInvert;
    $('btn-qpop-preview')?.classList?.toggle?.('has-active', prevChanged);
  }
  let step1Pop = { id: null, triggerId: null, kind: null };
  function placeStep1Popover(popEl, triggerEl, opts = {}) {
    if (!popEl || typeof window === 'undefined') return;
    const ar = triggerEl?.getBoundingClientRect?.() || { left: 960, right: 1180, top: 180, bottom: 212, width: 120, height: 32 };
    const vw = window.innerWidth || 1280, vh = window.innerHeight || 800, pad = 10;
    const mw = popEl.offsetWidth || opts.fallbackW || 248;
    const mh = popEl.offsetHeight || opts.fallbackH || 180;
    const rawLeft = opts.align === 'left' ? ar.left : (ar.right - mw);
    const left = Math.round(Math.max(pad, Math.min(vw - mw - pad, rawLeft)));
    let top;
    if (ar.bottom + 6 + mh <= vh - pad) top = ar.bottom + 6;
    else if (ar.top - 6 - mh >= pad) top = ar.top - 6 - mh;
    else top = Math.max(pad, Math.min(vh - mh - pad, ar.bottom + 6));
    popEl.style.left = `${left}px`;
    popEl.style.top = `${Math.round(top)}px`;
  }
  function closeStep1Pop(restoreFocus = false) {
    const prevTrigId = step1Pop.triggerId;
    if (typeof document !== 'undefined') {
      for (const pid of ['hud-pop-zoom', 'hud-pop-rotate', 'qpop-filter', 'qpop-scale', 'qpop-preview', 'qpop-imginfo', 'project-menu-pop']) {
        const el = $(pid);
        if (el) el.hidden = true;
      }
      document.getElementById?.('wb-nb-prot-popover')?.remove?.();
      for (const b of document.querySelectorAll?.('[data-hud-pop],[data-qpop],[data-nb-prot-pop]') || []) {
        b.classList?.remove?.('is-open');
        b.setAttribute?.('aria-expanded', 'false');
      }
    }
    step1Pop = { id: null, triggerId: null, kind: null };
    if (restoreFocus && prevTrigId) {
      document.getElementById?.(prevTrigId)?.focus?.();
    }
  }
  function toggleStep1Pop(popId, triggerEl, opts = {}) {
    const wasOpen = step1Pop.id === popId && $(popId) && !$(popId).hidden;
    closeStep1Pop(false);
    nbCloseCtxMenu();
    nbCloseImgPicker();
    if (wasOpen) return;
    const popEl = $(popId);
    if (!popEl) return;
    popEl.hidden = false;
    triggerEl?.classList?.add?.('is-open');
    triggerEl?.setAttribute?.('aria-expanded', 'true');
    placeStep1Popover(popEl, triggerEl, opts);
    step1Pop = { id: popId, triggerId: triggerEl?.id || null, kind: opts.kind || popId };
  }
  function openNbProtPop(slotId, triggerEl) {
    if (typeof document === 'undefined' || !document.createElement) return;
    const wasSame = step1Pop.id === 'wb-nb-prot-popover' && step1Pop.kind === slotId;
    closeStep1Pop(false);
    nbCloseCtxMenu();
    nbCloseImgPicker();
    if (wasSame) return;
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const curName = String(hit.strip.proteinName || '').trim();
    const pop = document.createElement('div');
    pop.id = 'wb-nb-prot-popover';
    pop.className = 'ui-popover wb-nb-prot-popover';
    pop.setAttribute?.('role', 'menu');
    pop.innerHTML = `<div class="ui-pop-hd"><span>常用内参蛋白</span></div>` +
      WB_INTERNAL_PRESETS.map(p => `<button type="button" class="ui-pop-menu-item ${curName === p ? 'is-active' : ''}" data-nb-preset-prot="${esc(slotId)}|${esc(p)}"><span>${curName === p ? '✓ ' : ''}${esc(p)}</span></button>`).join('');
    document.body?.appendChild?.(pop);
    triggerEl?.classList?.add?.('is-open');
    triggerEl?.setAttribute?.('aria-expanded', 'true');
    placeStep1Popover(pop, triggerEl, { align: 'left', fallbackW: 164, fallbackH: 156 });
    step1Pop = { id: 'wb-nb-prot-popover', triggerId: triggerEl?.id || null, kind: slotId };
  }
  function quantRowsHtml(rows) {
    if (!rows.length) return '<p class="work-muted">尚无测量记录。完成第 1 步测量后，这张表会直接出现在第 2 步。</p>';
    const hasPhysArea = rows.some(r => ['wound', 'transwell', 'if_ihc'].includes(r.cells?.F?.value) && r.cells?.M?.value != null && Number.isFinite(Number(r.cells.M.value)));
    return `<div class="work-table-wrap"><table class="work-table"><thead><tr><th>记录</th><th>模式</th><th>组别</th><th>条带名称</th><th>样本/时间点</th><th>主指标</th><th>数值</th>${hasPhysArea ? '<th>物理面积</th>' : ''}<th>单位</th><th>动作</th></tr></thead><tbody>
      ${rows.map(row => {
        const cells = row.cells || {};
        const busy = deleting.has(cells.A?.value);
        const modeVal = cells.F?.value || '';
        const areaUm = cells.M?.value;
        const areaPx = cells.L?.value;
        const physCell = hasPhysArea ? (() => {
          if (!['wound', 'transwell', 'if_ihc'].includes(modeVal) || areaUm == null || !Number.isFinite(Number(areaUm))) return '<td class="work-muted">—</td>';
          const fa = fmtPhysicalArea(areaUm, areaPx, true);
          return `<td class="mono" title="${esc(fa.secondary)}">${esc(fa.primary)}</td>`;
        })() : '';
        return `<tr><th>${esc(cells.A?.value || row.row)}</th><td>${esc(modeVal)}</td>
          <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-cell text-cell" data-grid-role="wb" data-cell="G${row.row}" data-type="text" value="${esc(cells.G?.value || '')}" aria-label="编辑组别"></td>
          <td>${esc(cells.AO?.value)}</td><td>${esc(cells.H?.value || '')}${cells.I?.value ? ` · ${esc(cells.I.value)}` : ''}</td>
          <td>${esc(cells.V?.value || '')}</td>
          <td><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-cell" data-grid-role="wb" data-cell="W${row.row}" data-type="number" value="${esc(cells.W?.value ?? '')}" aria-label="编辑指标值"></td>
          ${physCell}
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
  function resetImageContext(invalidate=true) {
    cancelDrag();
    anchor = null;
    if(invalidate)imageEpoch++;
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
    const rotBtn = $('btn-hud-rot-pop');
    const rotBadge = $('hud-rot-badge');
    const rotOn = Math.abs(Number(q.rotationDeg || 0)) > 1e-6;
    if (rotBtn) rotBtn.classList?.toggle?.('has-active', rotOn || !!q.alignGrid);
    if (rotBadge) {
      rotBadge.textContent = rotOn ? `↻ ${Number(q.rotationDeg).toFixed(1)}°` : (q.alignGrid ? '网格' : '');
      rotBadge.hidden = !rotOn && !q.alignGrid;
    }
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
    ++maskReqSeq;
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
        const image = await request('image.set_display', {rotationDeg: q.rotationDeg, padColor: q.padColor, imageGeometry:geometryFor(job.confirmed)});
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
      const oldView=spatialView();
      state.image = job.confirmed;
      if (changed && $('wb-image')) {
        $('wb-image').src = state.image.previewDataURL;
        applyImageZoom();
        restoreSpatialView(oldView);
      }
      q.rotationDeg = Number(state.image.previewRotation || 0);
      if (changed) {
        ++maskReqSeq; ++imageEpoch;
        clearTimeout(maskDebounceTimer); maskDebounceTimer=null;
        Object.assign(q,{thresholdMask:null,transwellStainResult:null,transwellMeta:null,maskKey:null,
          polygonClosed:false,roiUndoStack:[],roiRedoStack:[],pointUndo:false,pointRedo:false,hasCount:false,scaleLine:null,maskStatus:null});
        profileMetadata();
        q.profile = null;
        q.points = [];
        state.roi = state.dragging = null;
        state.transwellMarkers = [];
        state.lastMeasurement = null;
      }
      if(changed){
        snapshotModeImage();
        if(needsMask()){
          maskStatus('pending');
          if(q.mode==='transwell')await refreshTranswellStainArea({force:true});
          else await refreshThresholdMask({force:true});
        }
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
    const profileBands = profile.bands || [];
    const fills = profileBands.map((band, index) => {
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
  function beginDrag(e, owner, finish, allowedButtons = [0]) {
    if (dragLock || (e.button != null && !allowedButtons.includes(e.button))) return false;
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
  for (const type of ['pointerup','pointercancel']) document.addEventListener(type, endDrag);
  document.addEventListener('lostpointercapture', event => { if (!nbSplitDrag) endDrag(event); });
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
  function wbGroupByBuiltin(builtinKey, fallback) {
    const hit = savedWbGroups().find(g => (g.builtinKey || (g.builtin ? g.name : '')) === builtinKey);
    return hit ? hit.name : fallback;
  }
  function defaultControlGroupName() { return wbGroupByBuiltin('对照组', '对照组'); }
  function defaultExperimentGroupName() { return wbGroupByBuiltin('实验组', '实验组'); }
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
  let nbSaveTimer = null, nbSaveRevision = 0, nbSaveInFlight = null;
  let nbDrag = null;
  let nbSplitDrag = null;
  let nbRoiDrag = null;
  let nbBoxDrag = null;
  let nbPeakRoiDrag = null;
  let nbRotPending = new Map();
  const nbRollback = new WeakMap();
  let nbSlotReqSeq = new Map();
  let nbRightPan = null;
  let nbSuppressCtxMenuUntil = 0;
  let nbCtxState = null;
  let nbPickerState = null;
  const nbThumbCache = new Map();
  let nbPickerReqSeq = 0;
  let spaceHeld = false;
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
      quantMethod: 'uniform_box', bitDepth: 8, maxVal: 255,
      boxW: null, boxH: null, bgBandPx: 8, bgMethod: 'ring_mean', rollingBallRadius: 0, customBoxes: [],
      firstLaneMarker: false, visualBrightness: 1.0, visualContrast: 1.0, visualInvert: false,
      cardZoom: 1, cardPanX: 0, cardPanY: 0, cardTool: 'box', moveAllMode: false, selectedBoxNum: null,
      roiZoom: 1, roiPanX: 0, roiPanY: 0, selectedSplit: null,
      markerBandNumbers: [], drawerTab: 'splits',
      profile: null,
      laneOffset: 0, expanded: false, polarity: 'dark_bands', baseline: 'local', smoothing: 3, sensitivity: 0.65,
    };
  }
  function nbVisualFilterStyle(strip) {
    const b = Math.max(0.5, Math.min(2.5, Number(strip?.visualBrightness ?? 1.0)));
    const c = Math.max(0.5, Math.min(3.0, Number(strip?.visualContrast ?? 1.0)));
    const inv = !!strip?.visualInvert;
    if (Math.abs(b - 1) < 1e-3 && Math.abs(c - 1) < 1e-3 && !inv) return '';
    const parts = [];
    if (Math.abs(b - 1) >= 1e-3) parts.push(`brightness(${b.toFixed(2)})`);
    if (Math.abs(c - 1) >= 1e-3) parts.push(`contrast(${c.toFixed(2)})`);
    if (inv) parts.push('invert(100%)');
    return `filter:${parts.join(' ')}`;
  }
  function nbPreserveScroll(fn) {
    const sc = $('stage')?.querySelector?.('.work-content');
    const savedY = sc && typeof sc.scrollTop === 'number' ? sc.scrollTop : null;
    fn();
    if (savedY != null) {
      const sc2 = $('stage')?.querySelector?.('.work-content');
      if (sc2) sc2.scrollTop = savedY;
      if (savedY > 0 && typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(() => {
          const sc3 = $('stage')?.querySelector?.('.work-content');
          if (sc3 && sc3.scrollTop === 0) sc3.scrollTop = savedY;
        });
      }
    }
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
    const span = Math.max(1, Number(axis === 'y' ? r.height : r.width) - 1);
    return { axis, roi: r, start, span, end: start + span };
  }
  function nbStripImgXSpan(strip) {
    const r = nbFullBox(strip) ? nbGetRoi(strip) : strip?.profile?.roi || strip?.cropRoi || { x: 0, width: Number(strip?.sourceWidth || strip?.profile?.width || strip?.previewWidth || 1) };
    return { x0: Number(r.x || 0), w: Math.max(1, Number(r.width || 1) - 1) };
  }
  function nbCenterFocus(vp) {
    const world = vp?.querySelector?.('[data-nb-card-world]');
    if (!world || !vp.dataset.focusX) return;
    const r = world.getBoundingClientRect(), v = vp.getBoundingClientRect();
    vp.scrollLeft += r.left + r.width * Number(vp.dataset.focusX) - v.left - v.width/2;
    vp.scrollTop += r.top + r.height * Number(vp.dataset.focusY) - v.top - v.height/2;
    vp.dataset.positioned = '1';
  }
  function nbAlignBubblesToImage() {
    if (typeof document === 'undefined' || !document.querySelectorAll) return;
    document.querySelectorAll('[data-nb-canvas]').forEach(canvas => {
      if (canvas.dataset?.focusX && !canvas.dataset.positioned) nbCenterFocus(canvas);
      const img = canvas.querySelector('img');
      const layer = canvas.querySelector('.wb-nb-bubble-layer');
      if (!img || !layer) return;
      if (!img.complete) img.addEventListener?.('load', nbAlignBubblesToImage, { once: true });
      const rect = img.getBoundingClientRect?.();
      const parent = layer.parentElement?.getBoundingClientRect?.();
      if (rect?.width > 0 && parent) {
        layer.style.left = `${rect.left - parent.left}px`;
        layer.style.width = `${rect.width}px`;
        layer.style.right = 'auto';
      }
    });
  }
  function nbNextSplitBoundaries(strip, action, pos, replacePos = null) {
    const p = strip?.profile;
    if (!p) return [];
    const cur = (p.boundaries || []).map(Number).filter(Number.isFinite);
    const { start, end } = nbStripRoiSpan(strip);
    const lo = start + 2, hi = end - 2;
    const outer = [start, end];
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
    ensureNotebook().selectedBoxSlotId = null;
    ensureNotebook().selectedSplitSlotId = slotId;
    await nbUpdateStrip(slotId, { boundaries: next });
  }
  function nbApplyRoiTransform(slotId, anchor = null) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const vp = document.querySelector?.(`[data-roi-viewport="${slotId}"]`);
    const world = document.querySelector?.(`[data-roi-world="${slotId}"]`);
    const z = Math.max(1, Math.min(6, Number(hit.strip.roiZoom || 1)));
    const baseW = Math.max(1, Number(vp?.dataset?.baseW || world?.dataset?.baseW || 0));
    const baseH = Math.max(1, Number(vp?.dataset?.baseH || world?.dataset?.baseH || 0));
    if (world && baseW > 0 && baseH > 0) {
      const nextW = Math.max(1, Math.round(baseW * z));
      const nextH = Math.max(1, Math.round(baseH * z));
      world.style.width = `${nextW}px`;
      world.style.height = `${nextH}px`;
      world.style.transform = '';
      if (vp) {
        if (z <= 1.001) { vp.scrollLeft = 0; vp.scrollTop = 0; }
        else if (anchor && vp.clientWidth > 0 && vp.clientHeight > 0) {
          const padL = nextW < vp.clientWidth ? (vp.clientWidth - nextW) / 2 : 0;
          const padT = nextH < vp.clientHeight ? (vp.clientHeight - nextH) / 2 : 0;
          vp.scrollLeft = Math.max(0, Math.round(padL + anchor.relX * nextW - anchor.vx));
          vp.scrollTop = Math.max(0, Math.round(padT + anchor.relY * nextH - anchor.vy));
        }
      }
    }
    const lbl = document.querySelector?.(`[data-roi-zoom-label="${slotId}"]`);
    if (lbl) lbl.textContent = `${Math.round(z * 100)}%`;
  }
  function nbSetRoiZoom(slotId, nextZoom, anchorX = null, anchorY = null) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const s = hit.strip;
    const z = Math.max(1, Math.min(6, Math.round(Number(nextZoom || 1) * 100) / 100));
    let anchor = null;
    if (anchorX != null && anchorY != null && typeof document !== 'undefined') {
      const vp = document.querySelector?.(`[data-roi-viewport="${slotId}"]`);
      const world = document.querySelector?.(`[data-roi-world="${slotId}"]`);
      const vr = vp?.getBoundingClientRect?.();
      const wr = world?.getBoundingClientRect?.();
      if (vr && wr && wr.width > 0 && wr.height > 0) {
        const cx = vr.left + anchorX, cy = vr.top + anchorY;
        anchor = {
          relX: Math.max(0, Math.min(1, (cx - wr.left) / wr.width)),
          relY: Math.max(0, Math.min(1, (cy - wr.top) / wr.height)),
          vx: anchorX, vy: anchorY,
        };
      }
    }
    if (z <= 1.001) { s.roiZoom = 1; s.roiPanX = 0; s.roiPanY = 0; }
    else { s.roiZoom = z; }
    nbApplyRoiTransform(slotId, anchor);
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
        blots: [b1], activeBlotId: b1.id, activeBrushGroup: defaultControlGroupName(),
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
    const ctrlName = defaultControlGroupName();
    const expName = defaultExperimentGroupName();
    if (!blot.lanes.length) {
      const half = Math.ceil(n / 2);
      blot.lanes = Array.from({ length: n }, (_, i) => ({
        laneIndex: i + 1, group: i < half ? ctrlName : expName, included: true,
      }));
    } else if (n > blot.lanes.length) {
      const lastGrp = blot.lanes[blot.lanes.length - 1]?.group || expName;
      for (let i = blot.lanes.length + 1; i <= n; i++) {
        blot.lanes.push({ laneIndex: i, group: lastGrp, included: true });
      }
    }
  }
  function nbAllStripBands(strip) {
    const bandItems = strip?.profile?.bands || [];
    const off = Number(strip?.laneOffset || 0);
    const markers = new Set((strip?.markerBandNumbers || []).map(Number));
    let seq = 1;
    return bandItems.map(b => {
      const isMarker = markers.has(Number(b.number));
      const laneIndex = isMarker ? null : Math.max(1, (seq++) + off);
      return { ...b, isMarker, laneIndex };
    });
  }
  function nbStripBands(strip) {
    return nbAllStripBands(strip).filter(b => !b.isMarker);
  }
  function nbSyncLanesToMaxActive(blot) {
    if (!blot) return false;
    const loadedStrips = (blot.strips || []).filter(s => s.path && s.profile);
    if (!loadedStrips.length) return false;
    const maxActive = Math.max(0, ...loadedStrips.map(s => nbStripBands(s).length));
    if (!maxActive) return false;
    const beforeLen = (blot.lanes || []).length;
    if (!beforeLen || beforeLen < maxActive) {
      nbEnsureLanesForCount(blot, maxActive);
    } else if (beforeLen > maxActive) {
      while (blot.lanes.length > maxActive && !blot.lanes[blot.lanes.length - 1]?.manualAdded) {
        blot.lanes.pop();
      }
    }
    return blot.lanes.length !== beforeLen;
  }
  const NB_UNDO_LIMIT = 25;
  let nbApplyingUndo = false;
  let nbNudgeTimer = null;
  let nbNudgePending = null;
  function nbCaptureUndoSnapshot() {
    const nb = ensureNotebook();
    return {
      activeBlotId: nb.activeBlotId,
      selectedBoxSlotId: nb.selectedBoxSlotId || null,
      blots: (nb.blots || []).map(b => ({
        id: b.id,
        name: b.name,
        lanes: (b.lanes || []).map(l => ({
          laneIndex: Number(l.laneIndex),
          group: String(l.group || ''),
          included: l.included !== false,
          ...(l.manualAdded ? { manualAdded: true } : {}),
        })),
        strips: (b.strips || []).map(s => {
          const qm = s.profile?.quantMethod || s.quantMethod || 'uniform_box';
          const boxes = qm === 'uniform_box'
            ? (Array.isArray(s.customBoxes) ? s.customBoxes.map(c => ({ cx: Number(c.cx), cy: Number(c.cy) }))
               : (s.profile?.bands || []).map(bd => ({ cx: Number(bd.cx), cy: Number(bd.cy) })))
            : null;
          return {
            slotId: s.slotId,
            proteinName: s.proteinName || '',
            denominatorSlotId: s.denominatorSlotId || 'auto',
            quantMethod: qm,
            boxW: s.profile?.boxW ?? s.boxW ?? null,
            boxH: s.profile?.boxH ?? s.boxH ?? null,
            bgBandPx: s.profile?.bgBandPx ?? s.bgBandPx ?? 8,
            bgMethod: s.profile?.bgMethod ?? s.bgMethod ?? 'ring_mean',
            customBoxes: boxes,
            markerBandNumbers: [...(s.markerBandNumbers || []).map(Number)],
            firstLaneMarker: !!s.firstLaneMarker,
            laneOffset: Number(s.laneOffset || 0),
            rotationDeg: Number(s.rotationDeg || 0),
            cropRoi: s.cropRoi ? { ...s.cropRoi } : null, autoCropped: !!s.autoCropped, padColor:s.padColor,
            boundaries: qm === 'profile_peak' && Array.isArray(s.profile?.boundaries) ? [...s.profile.boundaries] : null,
            selectedBoxNum: s.selectedBoxNum != null ? Number(s.selectedBoxNum) : null,
          };
        }),
      })),
    };
  }
  function nbPushUndo(label = '') {
    if (nbApplyingUndo || !state.wbNotebook) return;
    if (!Array.isArray(state.wbNotebookUndo)) state.wbNotebookUndo = [];
    if (!Array.isArray(state.wbNotebookRedo)) state.wbNotebookRedo = [];
    const snap = nbCaptureUndoSnapshot();
    snap._label = label;
    state.wbNotebookUndo.push(snap);
    if (state.wbNotebookUndo.length > NB_UNDO_LIMIT) state.wbNotebookUndo.shift();
    state.wbNotebookRedo = [];
    updateShell();
  }
  async function nbRestoreUndoSnapshot(snap) {
    if (!snap || !state.wbNotebook) return false;
    nbApplyingUndo = true;
    try {
      const nb = ensureNotebook();
      nb.activeBlotId = snap.activeBlotId || nb.activeBlotId;
      nb.selectedBoxSlotId = snap.selectedBoxSlotId || null;
      const pendingUpdates = [];
      for (const bSnap of snap.blots || []) {
        const blot = nb.blots.find(b => b.id === bSnap.id);
        if (!blot) continue;
        blot.lanes = (bSnap.lanes || []).map(l => ({ ...l }));
        for (const sSnap of bSnap.strips || []) {
          const strip = blot.strips.find(s => s.slotId === sSnap.slotId);
          if (!strip) continue;
          strip.proteinName = sSnap.proteinName;
          strip.denominatorSlotId = sSnap.denominatorSlotId;
          strip.markerBandNumbers = [...(sSnap.markerBandNumbers || [])];
          strip.firstLaneMarker = !!sSnap.firstLaneMarker;
          strip.laneOffset = Number(sSnap.laneOffset || 0);
          strip.selectedBoxNum = sSnap.selectedBoxNum != null ? Number(sSnap.selectedBoxNum) : null;
          if (!strip.path || !strip.profile) continue;
          const curQm = strip.profile?.quantMethod || strip.quantMethod || 'uniform_box';
          const curBoxes = (strip.profile?.bands || []).map(bd => ({ cx: Number(bd.cx), cy: Number(bd.cy) }));
          const curRoi = strip.cropRoi ? JSON.stringify(strip.cropRoi) : 'null';
          const tgtRoi = sSnap.cropRoi ? JSON.stringify(sSnap.cropRoi) : 'null';
          const rotChanged = Math.abs(Number(strip.rotationDeg || 0) - Number(sSnap.rotationDeg || 0)) > 1e-6;
          const qmChanged = curQm !== sSnap.quantMethod;
          const roiChanged = curRoi !== tgtRoi;
          const boxChanged = sSnap.quantMethod === 'uniform_box' && (
            JSON.stringify(curBoxes) !== JSON.stringify(sSnap.customBoxes || [])
            || Number(strip.profile?.boxW || 0) !== Number(sSnap.boxW || 0)
            || Number(strip.profile?.boxH || 0) !== Number(sSnap.boxH || 0)
            || Number(strip.profile?.bgBandPx || 8) !== Number(sSnap.bgBandPx || 8)
            || (strip.profile?.bgMethod || 'ring_mean') !== (sSnap.bgMethod || 'ring_mean')
          );
          const bndChanged = sSnap.quantMethod === 'profile_peak' && Array.isArray(sSnap.boundaries)
            && JSON.stringify(strip.profile?.boundaries || []) !== JSON.stringify(sSnap.boundaries);
          if (rotChanged || qmChanged || roiChanged || boxChanged || bndChanged) {
            const patch = { quantMethod: sSnap.quantMethod };
            if (rotChanged) patch.rotationDeg = sSnap.rotationDeg;
            if (rotChanged) patch.padColor = sSnap.padColor;
            if (roiChanged) { patch.cropRoi = sSnap.cropRoi; patch._autoCrop = !!sSnap.autoCropped; }
            if (sSnap.quantMethod === 'uniform_box') {
              patch.customBoxes = sSnap.customBoxes || [];
              patch.boxW = sSnap.boxW;
              patch.boxH = sSnap.boxH;
              patch.bgBandPx = sSnap.bgBandPx;
              patch.bgMethod = sSnap.bgMethod;
            } else if (Array.isArray(sSnap.boundaries)) {
              patch.boundaries = sSnap.boundaries;
            }
            pendingUpdates.push([strip.slotId, patch]);
          }
        }
      }
      for (const [sid, patch] of pendingUpdates) {
        await nbUpdateStrip(sid, patch);
      }
      nbScheduleSave();
      nbPreserveScroll(renderWbNotebook);
      updateShell();
      return true;
    } finally {
      nbApplyingUndo = false;
    }
  }
  async function nbRunHistory(kind = 'undo') {
    const isRedo = kind === 'redo';
    const src = isRedo ? state.wbNotebookRedo : state.wbNotebookUndo;
    const dst = isRedo ? state.wbNotebookUndo : state.wbNotebookRedo;
    if (!Array.isArray(src) || !src.length) return false;
    const current = nbCaptureUndoSnapshot();
    const target = src.pop();
    dst.push(current);
    if (dst.length > NB_UNDO_LIMIT) dst.shift();
    await nbRestoreUndoSnapshot(target);
    toast(isRedo ? '已重做 WB 操作' : '已撤销 WB 操作');
    return true;
  }
  function nbToggleMarker(slotId, bandNumber) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    nbPushUndo('marker');
    const num = Number(bandNumber);
    const cur = new Set((hit.strip.markerBandNumbers || []).map(Number));
    if (cur.has(num)) cur.delete(num); else cur.add(num);
    hit.strip.markerBandNumbers = [...cur].sort((a, b) => a - b);
    hit.strip.firstLaneMarker = cur.has(1);
    const lanesChanged = nbSyncLanesToMaxActive(hit.blot);
    nbScheduleSave();
    if (lanesChanged || !nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook);
    else nbPatchResults();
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
    const curBuiltin = defaultControlGroupName().trim().toLowerCase();
    const builtinHit = groups.find(g => g.trim().toLowerCase() === curBuiltin);
    if (builtinHit) return builtinHit;
    for (const c of ['对照组', 'ctrl', 'control', 'nc', 'mock']) {
      const hit = groups.find(g => g.trim().toLowerCase() === c.toLowerCase());
      if (hit) return hit;
    }
    return groups[0];
  }
  let nbCalculation;
  async function nbReadyResults() {
    const res = nbComputeResults();
    if (!res.pending) return res;
    await nbCalculation.promise;
    return nbComputeResults();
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
    let rawRows = [];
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
        const laneInfo = laneMap.get(Number(tb.laneIndex)) || { laneIndex: tb.laneIndex, group: defaultControlGroupName(), included: true };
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
        if (dStrip && tb.normCx != null && db.normCx != null && Math.abs(Number(tb.normCx) - Number(db.normCx)) > 0.12) {
          warnings.push(`检测到泳道横向位置可能错位（${blot.name} L${tb.laneIndex} 偏差 ${Math.round(Math.abs(Number(tb.normCx) - Number(db.normCx)) * 100)}%），建议核对`);
        }
        alignedCount++;

        rawRows.push({
          blotId: blot.name, laneIndex: Number(tb.laneIndex), group: laneInfo.group || defaultControlGroupName(),
          excluded, targetProtein: activeTarget, targetValue: Number(tb.netArea),
          internalProtein: dStrip ? (dStrip.proteinName || dStrip.imageFile || '内参').trim() : '',
          internalValue: dStrip ? Number(db.netArea) : null,

          targetImageFile: tStrip.imageFile || '', internalImageFile: dStrip?.imageFile || '',
          quantMethod: tStrip.profile?.quantMethod || tStrip.quantMethod || 'uniform_box',
          bitDepth: tStrip.profile?.bitDepth || tStrip.bitDepth || 8,
          box: tb.box || null, bgMean: tb.bgMean ?? null,
          saturatedPct: tb.saturatedPct ?? null, saturatedWarning: !!tb.saturatedWarning,
        });
      }
    }
    const groupsAvail = [...new Set(rawRows.map(r => r.group))];
    const controlGroup = groupsAvail.includes(nb.controlGroup) ? nb.controlGroup : nbDefaultControl(groupsAvail);
    let errorMsg = '';
    const useFold = hasDenom && nb.normMode !== 'ratio';
    const payload = {rows:rawRows, controlGroup, useFold};
    const key = JSON.stringify(payload);
    if (nbCalculation?.nb !== nb || nbCalculation.key !== key) {
      const job = nbCalculation = {key, nb};
      job.promise = request('wb.notebook.compute', payload).then(result => {
        job.result = result;
      }).catch(e => {
        job.result = {rows:[],groups:[],error:e.message || '统计失败'};
      }).then(() => {
        if (nbCalculation !== job || ensureNotebook() !== nb) return;
        nbPatchResults();
        for (const strip of activeBlot.strips) {
          if (strip.profile) nbPatchStripCard(strip.slotId);
        }
      });
    }
    const computed = nbCalculation.result;
    const groups = computed?.groups || [];
    rawRows = computed?.rows || [];
    activeCount = rawRows.filter(r => !r.excluded).length;
    errorMsg = computed?.error || '';
    const engineProvenance = computed?.engineProvenance;
    const activeBlotTargets = activeBlot.strips.filter(s => s.role === 'target' && s.path && s.profile);
    const activeBlotDenom = nbResolveDenom(activeBlot, activeBlotTargets[0]);
    let statusText = '';
    let statusTone = 'idle';
    if (errorMsg) { statusText = errorMsg; statusTone = 'warn'; }
    else if (warnings.length) { statusText = warnings[0]; statusTone = 'warn'; }
    else if (activeBlotTargets.length && activeBlotDenom) {
      const tN = nbStripBands(activeBlotTargets[0]).length;
      const dN = nbStripBands(activeBlotDenom).length;
      const mCnt = activeBlot.strips.filter(s => s.path && s.profile).reduce((sum, s) => sum + (s.markerBandNumbers?.length || 0), 0);
      const mNote = mCnt > 0 ? `（已忽略 ${mCnt} 个 Marker）` : '';
      statusText = `上下 ${activeCount}/${alignedCount} 泳道已对齐${mNote}`;
      statusTone = 'ok';
    } else if (activeBlotTargets.length) {
      const mCnt = activeBlotTargets.reduce((sum, s) => sum + (s.markerBandNumbers?.length || 0), 0);
      const mNote = mCnt > 0 ? `，已忽略 ${mCnt} 个 Marker` : '';
      statusText = `已检出 ${activeCount} 道（无内参${mNote}）`;
      statusTone = 'ok';
    }
    const unit = !hasDenom ? 'intensity·px²' : (useFold ? '相对表达量（对照组=1）' : '比值（目的/内参）');
    const tsv = errorMsg ? '' : formatWbPairTsv(rawRows, false, engineProvenance);
    return {
      pending: !computed, engineProvenance, ok: rawRows.length > 0 && !errorMsg, error: errorMsg, targetNames, activeTarget,
      hasDenom, denomName, useFold, rows: rawRows, groups, warnings, unit,
      controlGroup, controlGroups: groupsAvail, statusText, statusTone, tsv,
    };
  }
  function nbSerialize() {
    const nb = ensureNotebook();
    return {
      version: 1,
      activeBlotId: nb.activeBlotId,
      activeBrushGroup: nb.activeBrushGroup,
      normMode: nb.normMode,
      controlGroup: nb.controlGroup,
      mergeBlotIds: [...(nb.mergeBlotIds || [])],
      activeTargetKey: nb.activeTargetKey || '',
      sentState: nb.sentState ? {
        digest: String(nb.sentState.digest || ''),
        firstTableId: nb.sentState.firstTableId || null,
        firstGraphId: nb.sentState.firstGraphId || null,
        firstAnalysisId: nb.sentState.firstAnalysisId || null,
        tableIds: [...(nb.sentState.tableIds || [])],
        analysisIds: [...(nb.sentState.analysisIds || [])],
        graphIds: [...(nb.sentState.graphIds || [])],
        targetsMap: { ...(nb.sentState.targetsMap || {}) },
        sentAt: String(nb.sentState.sentAt || ''),
      } : null,
      blots: nb.blots.map(b => ({
        id: b.id, name: b.name,
        lanes: (b.lanes || []).map(l => ({ laneIndex: Number(l.laneIndex), group: l.group || defaultControlGroupName(), included: l.included !== false })),
        strips: (b.strips || []).map(s => ({
          slotId: s.slotId, role: s.role, proteinName: s.proteinName || '',
          denominatorSlotId: s.denominatorSlotId, path: s.path || '', imageFile: s.imageFile || '',
          channel: s.channel || 'gray', rotationDeg: Number(s.rotationDeg || 0), padColor: s.padColor || 'FFFFFF',
          laneOffset: Number(s.laneOffset || 0), polarity: s.polarity || 'dark_bands',
          baseline: s.baseline || 'local', smoothing: Number(s.smoothing || 3),
          sensitivity: Number(s.sensitivity ?? 0.65),
          cropRoi: s.cropRoi ? { x: s.cropRoi.x, y: s.cropRoi.y, width: s.cropRoi.width, height: s.cropRoi.height } : null,
          autoCropped: !!s.autoCropped, boxKind: s.boxKind || 'already_cropped',
          quantMethod: s.quantMethod === 'profile_peak' ? 'profile_peak' : 'uniform_box',
          peakRoiConfirmed: !!s.peakRoiConfirmed,
          boxW: s.boxW ? Number(s.boxW) : null,
          boxH: s.boxH ? Number(s.boxH) : null,
          bgBandPx: Number(s.bgBandPx || 8),
          bgMethod: s.bgMethod === 'ring_median' ? 'ring_median' : 'ring_mean',
          rollingBallRadius: Math.max(0, Math.min(500, Number(s.rollingBallRadius || 0))),
          customBoxes: Array.isArray(s.customBoxes) ? s.customBoxes.map(cb => ({ cx: Number(cb.cx), cy: Number(cb.cy) })) : null,
          firstLaneMarker: !!s.firstLaneMarker,
          visualBrightness: Number(s.visualBrightness ?? 1.0),
          visualContrast: Number(s.visualContrast ?? 1.0),
          visualInvert: !!s.visualInvert,
          boundaries: s.profile?.manualSplits && Array.isArray(s.profile?.boundaries) ? [...s.profile.boundaries] : (Array.isArray(s._savedBoundaries) ? [...s._savedBoundaries] : null),
          manualSplits: !!(s.profile?.manualSplits || s._savedManualSplits),
          keepEmptySegments: !!(s._keepEmptySegments || s.profile?.manualSplits),
          markerBandNumbers: [...new Set((s.markerBandNumbers || []).map(Number).filter(n => n >= 1))].sort((a, b) => a - b),
        })),
      })),
    };
  }
  function nbHydrateFromSaved(saved) {
    if (!saved || !Array.isArray(saved.blots) || !saved.blots.length) return;
    const blots = saved.blots.map((b, bi) => {
      const id = b.id || `blot-${bi + 1}`;
      return {
        id, name: b.name || `第 ${bi + 1} 块胶`,
        lanes: Array.isArray(b.lanes) ? b.lanes.map(l => ({ laneIndex: Number(l.laneIndex), group: l.group || defaultControlGroupName(), included: l.included !== false })) : [],
        strips: Array.isArray(b.strips) && b.strips.length ? b.strips.map((s, si) => ({
          ...makeEmptyStrip(id, s.role === 'internal' ? 'internal' : 'target', si + 1),
          slotId: s.slotId || `${id}-${s.role || 'target'}-${si + 1}`,
          role: s.role === 'internal' ? 'internal' : 'target',
          proteinName: s.proteinName || '',
          denominatorSlotId: s.denominatorSlotId ?? (s.role === 'internal' ? null : 'auto'),
          path: s.path || '', imageFile: s.imageFile || '',
          channel: s.channel || 'gray', rotationDeg: Number(s.rotationDeg || 0), padColor: s.padColor || 'FFFFFF',
          laneOffset: Number(s.laneOffset || 0), polarity: s.polarity || 'dark_bands',
          baseline: s.baseline || 'local', smoothing: Number(s.smoothing || 3),
          sensitivity: Number(s.sensitivity ?? 0.65),
          cropRoi: s.cropRoi || null, autoCropped: !!s.autoCropped, boxKind: s.boxKind || 'already_cropped',
          quantMethod: s.quantMethod === 'profile_peak' ? 'profile_peak' : 'uniform_box',
          peakRoiConfirmed: s.quantMethod === 'profile_peak' && !!(s.peakRoiConfirmed || s.cropRoi || s.manualSplits),
          _peakRestored: s.quantMethod === 'profile_peak',
          boxW: s.boxW ? Number(s.boxW) : null,
          boxH: s.boxH ? Number(s.boxH) : null,
          bgBandPx: Number(s.bgBandPx || 8),
          bgMethod: s.bgMethod === 'ring_median' ? 'ring_median' : 'ring_mean',
          rollingBallRadius: Math.max(0, Math.min(500, Number(s.rollingBallRadius || 0))),
          customBoxes: Array.isArray(s.customBoxes) ? s.customBoxes : null,
          firstLaneMarker: !!s.firstLaneMarker,
          visualBrightness: Number(s.visualBrightness ?? 1.0),
          visualContrast: Number(s.visualContrast ?? 1.0),
          visualInvert: !!s.visualInvert,
          _savedBoundaries: Array.isArray(s.boundaries) ? s.boundaries : null,
          _savedManualSplits: !!s.manualSplits,
          _keepEmptySegments: !!s.keepEmptySegments,
          markerBandNumbers: Array.isArray(s.markerBandNumbers) ? [...new Set(s.markerBandNumbers.map(Number).filter(n => n >= 1))].sort((a, b) => a - b) : [],
        })) : [makeEmptyStrip(id, 'internal', 1), makeEmptyStrip(id, 'target', 1)],
      };
    });
    state.wbNotebook = {
      blots,
      activeBlotId: blots.some(b => b.id === saved.activeBlotId) ? saved.activeBlotId : blots[0].id,
      activeBrushGroup: saved.activeBrushGroup || defaultControlGroupName(),
      normMode: saved.normMode || 'fold_change_per_blot',
      controlGroup: saved.controlGroup || '',
      mergeBlotIds: Array.isArray(saved.mergeBlotIds) && saved.mergeBlotIds.length ? saved.mergeBlotIds : [blots[0].id],
      activeTargetKey: saved.activeTargetKey || '',
      sentState: saved.sentState && typeof saved.sentState === 'object' ? { ...saved.sentState } : null,
      renamingSlotId: null, sendingToPrism: false,
      syncStatus: 'idle', advancedOpen: false, lastCopiedTsv: '',
    };
  }
  async function nbRestoreStrips(projectId) {
    const opened=projectLease;
    const nb = state.wbNotebook;
    if (!nb || !state.project || state.project.projectId !== projectId) return;
    const missing = [];
    for (const blot of nb.blots) {
      for (const strip of blot.strips) {
        if (!strip.path) continue;
        if (!state.files.some(f => f.path === strip.path)) {
          missing.push(strip.imageFile || strip.path);
          strip.missingFile = true;
          continue;
        }
        try {
          const openParams = {
            slotId: strip.slotId, path: strip.path,
            channel: strip.channel || 'gray', rotationDeg: Number(strip.rotationDeg || 0),
            padColor: strip.padColor || 'FFFFFF',
            polarity: strip.polarity || 'dark_bands',
            baseline: strip.baseline || 'local',
            smoothing: Number(strip.smoothing || 3),
            sensitivity: Number(strip.sensitivity ?? 0.65),
            quantMethod: strip.quantMethod === 'profile_peak' ? 'profile_peak' : 'uniform_box',
            bgBandPx: Number(strip.bgBandPx || 8),
            bgMethod: strip.bgMethod === 'ring_median' ? 'ring_median' : 'ring_mean',
            rollingBallRadius: Math.max(0, Math.min(500, Number(strip.rollingBallRadius || 0))),
            firstLaneMarker: !!strip.firstLaneMarker,
          };
          if (strip.boxW) openParams.boxW = Number(strip.boxW);
          if (strip.boxH) openParams.boxH = Number(strip.boxH);
          if (Array.isArray(strip.customBoxes)) {
            openParams.customBoxes = strip.customBoxes;
            if (strip.customBoxes.length === 0 && strip.quantMethod !== 'profile_peak') {
              openParams.initialEmpty = true;
            }
          }
          if ('cropRoi' in strip && strip.cropRoi !== undefined) {
            openParams.cropRoi = strip.cropRoi;
            if (strip.autoCropped) {
              openParams._autoCrop = true;
              openParams.boxKind = strip.boxKind;
            }
          }
          if (strip._savedManualSplits && Array.isArray(strip._savedBoundaries) && strip._savedBoundaries.length >= 2) {
            openParams.boundaries = strip._savedBoundaries;
            openParams.keepEmptySegments = !!strip._keepEmptySegments;
          }
          const out = await request('wb_slot.open', openParams);
          if (opened!==projectLease || !state.project || state.project.projectId !== projectId) return;
          Object.assign(strip, {
            path: out.path, imageFile: out.imageFile, originalSha256: out.originalSha256,
            channel: out.channel, rotationDeg: out.rotationDeg, padColor: out.padColor,
            previewVersion: out.previewVersion, previewDataURL: out.previewDataURL, previewWidth: out.previewWidth, previewHeight: out.previewHeight,
            fullPreviewDataURL: out.fullPreviewDataURL || out.previewDataURL,
            sourceWidth: out.sourceWidth || out.previewWidth, sourceHeight: out.sourceHeight || out.previewHeight,
            cropRoi: out.cropRoi || null, autoCropped: strip.autoCropped || !!out.autoCropped,
            boxKind: strip.boxKind !== 'already_cropped' ? strip.boxKind : (out.boxKind || 'already_cropped'),
            quantMethod: out.quantMethod || strip.quantMethod || 'uniform_box',
            bitDepth: out.bitDepth || 8, maxVal: out.maxVal || 255,
            profile: out.profile, missingFile: false,
          });
          if (strip._savedManualSplits) strip.profile.manualSplits = true;
        } catch (_) {
          missing.push(strip.imageFile || strip.path);
        }
      }
    }
    if (missing.length) toast(`以下已保存条带图缺失或无法读取：${missing.slice(0, 3).join('、')}`);
    nbComputeResults();
    render();
  }
  function nbPreviewSvg(res) {
    if (!res.groups.length) {
      return '<div class="work-muted" style="font-size:12px">放入条带图后，这里将 0 延迟实时生成柱状+散点预览图</div>';
    }
    const W = 420, H = 230, L = 58, R = 16, T = 26, B = 42, pw = W - L - R, ph = H - T - B;
    const allVals = res.groups.flatMap(g => [...g.values, g.sdUpper, res.useFold ? 1.0 : 0]);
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
        return `<circle cx="${(cx + dx).toFixed(1)}" cy="${y(v).toFixed(1)}" r="3.4" fill="${col}" stroke="var(--panel,#ffffff)" stroke-width="0.9"/>`;
      }).join('');
      const eb = g.sd > 0 ? `<line x1="${cx}" y1="${y(g.mean)}" x2="${cx}" y2="${y(g.sdUpper)}" stroke="currentColor" stroke-width="1.3"/><line x1="${cx - 6}" y1="${y(g.sdUpper)}" x2="${cx + 6}" y2="${y(g.sdUpper)}" stroke="currentColor" stroke-width="1.3"/>` : '';
      return `<rect x="${(cx - bw / 2).toFixed(1)}" y="${y(g.mean).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${col}" fill-opacity="0.72" stroke="${col}" stroke-width="1.2"/>${eb}${dots}<text x="${cx}" y="${H - 22}" text-anchor="middle" font-size="11.5" font-weight="600" fill="currentColor">${esc(g.name)}</text><text x="${cx}" y="${H - 8}" text-anchor="middle" font-size="10" fill="var(--ink-3,#64748b)">n=${g.n}</text>`;
    }).join('');
    const refLine = res.useFold ? `<line x1="${L}" y1="${y(1).toFixed(1)}" x2="${W - R}" y2="${y(1).toFixed(1)}" stroke="#64748b" stroke-width="1" stroke-dasharray="4 3"/>` : '';
    const tickHtml = ticks.map(t => `<line x1="${L - 5}" y1="${y(t).toFixed(1)}" x2="${L}" y2="${y(t).toFixed(1)}" stroke="currentColor" stroke-width="1.1"/><text x="${L - 8}" y="${(y(t) + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="currentColor">${fmtTick(t)}</text>`).join('');
    const title = res.hasDenom ? `${res.activeTarget} / ${res.denomName}` : res.activeTarget;
    return `<svg class="wb-nb-preview-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title)} 实时预览柱状图">
      <metadata>${esc(JSON.stringify({engineProvenance:res.engineProvenance}))}</metadata>
      <text x="${(L + W - R) / 2}" y="16" text-anchor="middle" font-size="12.5" font-weight="700" fill="currentColor">${esc(title)}（${esc(res.unit)}）</text>
      ${refLine}${tickHtml}<line x1="${L}" y1="${T}" x2="${L}" y2="${H - B}" stroke="currentColor" stroke-width="1.3"/><line x1="${L}" y1="${H - B}" x2="${W - R}" y2="${H - B}" stroke="currentColor" stroke-width="1.3"/>${bars}</svg>`;
  }
  function nbSyncPayload(blot) {
    const laneMap = new Map(blot.lanes.map(l => [Number(l.laneIndex), l]));
    const strips = blot.strips.filter(s => s.path && s.profile).map(s => {
      const pname = (s.proteinName || s.imageFile || (s.role === 'internal' ? '内参' : '目的蛋白')).trim();
      const stripBands = nbStripBands(s).map(b => {
        const l = laneMap.get(Number(b.laneIndex)) || { group: '对照组', included: true };
        return { number: b.number, laneIndex: b.laneIndex, included: l.included !== false, group: l.group || '对照组', label: `${pname}-L${b.laneIndex}` };
      });
      return { slotId: s.slotId, proteinRole: s.role, proteinName: pname, bands: stripBands };
    });
    return { blotId: blot.name, strips };
  }
  function nbSaveHint(nb) {
    return nb.syncStatus === 'saving' ? ' · 正在自动保存…' : nb.syncStatus === 'saved' ? ' · 已自动存盘' : nb.syncStatus === 'error' ? ' · 自动保存失败' : '';
  }
  function nbFormatTopStatus(res, nb) {
    const base = res?.statusText || '';
    const hint = nbSaveHint(nb);
    if (!base) return hint ? hint.replace(/^ · /, '') : '';
    return base + hint;
  }
  function nbUpdateAutoSaveHint() {
    const el = $('auto-save-hint');
    if (!el || !state.project) return;
    const ss = state.project?.saveStage || 'clean';
    const saving = Boolean(nbSaveTimer || nbSaveInFlight || state.wbNotebook?.syncStatus === 'saving');
    if(state.scene==='cck8' && cck8?.getState?.().locked){
      el.textContent='● 孔板已锁定';
      el.title='会话损坏，已暂停编辑';
    } else if (saving) {
      el.textContent = '保存中…';
      el.title = '正在保存修改到项目目录…';
    } else if (state.wbNotebook?.syncStatus === 'error') {
      el.textContent = '● 保存失败';
      el.title = '自动保存失败，请按 ⌘S 重试';
    } else {
      el.textContent = ss === 'conflict' ? '● 外部改动' : (ss === 'readonly' ? '● 只读' : '● 已保存');
      el.title = ss === 'conflict' ? '发现外部改动，请注意备份' : (ss === 'readonly' ? '当前项目为只读模式' : '结果已自动保存');
    }
  }
  async function nbExecuteSave(revision, projectId, lease=projectLease) {
    if (lease!==projectLease || revision!==nbSaveRevision) return {ok:true, superseded:true};
    const nb = ensureNotebook();
    const current = () => revision === nbSaveRevision && projectId === state.project?.projectId;
    function status(value) {
      if (!current()) return;
      nb.syncStatus = value;
      const st = $('nb-status');
      if (st) st.textContent = nbFormatTopStatus(nbComputeResults(), nb);
      nbUpdateAutoSaveHint();
    }
    if (!state.project || state.project.projectId !== projectId) return { ok: true, skipped: true };
    const blot = nbActiveBlot();
    const payload = nbSyncPayload(blot);
    const p = (async () => {
      try {
        await request('wb_notebook.save', { wbNotebook: nbSerialize() }, lease);
        if (!current()) return { ok: true, superseded: true };
        if (!payload.strips.length) {
          nb.dirty = false;
          status('saved');
          return { ok: true };
        }
        const out = await request('wb_slot.sync_blot', payload, lease);
        if (!current()) return { ok: true, superseded: true };
        nb.dirty = false;
        status('saved');
        if (out.wbMeta) state.quant.wbMeta = out.wbMeta;
        if (out.grid) state.wbGrid = out.grid;
        if (out.stats) state.stats = out.stats;
        if (out.projectSaveStage) state.project.saveStage = out.projectSaveStage;
        return { ok: true };
      } catch (err) {
        nb.dirty = true;
        status('error');
        return { ok: false, error: err?.message || String(err || '保存失败') };
      } finally {
        if (nbSaveInFlight === p) nbSaveInFlight = null;
        nbUpdateAutoSaveHint();
      }
    })();
    nbSaveInFlight = p;
    nbUpdateAutoSaveHint();
    return p;
  }
  async function flushPendingWbSave() {
    if (!state.project) return { ok: true };
    if (nbSaveTimer) {
      clearTimeout(nbSaveTimer);
      nbSaveTimer = null;
      return await nbExecuteSave(nbSaveRevision, state.project.projectId);
    }
    if (nbSaveInFlight) {
      const res = await nbSaveInFlight;
      if (res && res.ok === false) return res;
      if (nbSaveTimer) {
        clearTimeout(nbSaveTimer);
        nbSaveTimer = null;
        return await nbExecuteSave(nbSaveRevision, state.project.projectId);
      }
      if (state.wbNotebook && (state.wbNotebook.syncStatus === 'error' || state.wbNotebook.dirty)) {
        return await nbExecuteSave(nbSaveRevision, state.project.projectId);
      }
      return res && typeof res === 'object' ? res : { ok: state.wbNotebook?.syncStatus !== 'error' };
    }
    if (state.wbNotebook && (state.wbNotebook.syncStatus === 'error' || state.wbNotebook.dirty)) {
      return await nbExecuteSave(nbSaveRevision, state.project.projectId);
    }
    return { ok: true };
  }
  let barrier = null;
  async function drainProject(lease) {
    if (!state.project) return {ok:true};
    try {
      if (composing) throw Error('请先完成输入法组字');
      await activeWork?.done;
      await spatialQueue;
      for (const [id,pending] of nbRotPending) {
        clearTimeout(pending.timer);
        nbRotPending.delete(id);
        if(await nbUpdateStrip(id,{rotationDeg:pending.targetDeg})===false){
          nbRotPending.set(id,pending);
          throw Error('条带旋转未保存');
        }
      }
      for (;;) {
        if (lease!==projectLease) throw Error('项目已切换');
        if((await Promise.all([...wbEdits])).includes(false))throw Error('条带更新未完成');
        await prism.flushDrafts?.();
        await cck8?.flushDrafts?.();
        const wb=await flushPendingWbSave();
        if (wb?.ok===false) throw Error(wb.error||'WB 保存失败');
        if (inFlight.size) { await Promise.all([...inFlight]); continue; }
        if (nbSaveTimer || nbSaveInFlight || wbEdits.size) continue;
        break;
      }
      if (lease.projectSessionId) {
        const out=await request('project.flush',{},lease);
        if (out.projectSaveStage) state.project.saveStage=out.projectSaveStage;
      }
      return {ok:true,error:null};
    } catch (error) {
      toast('保存失败，改动已保留待重试 · '+error.message);
      return {ok:false,error:error.message};
    }
  }
  window.__flushBeforeProjectSwitch = () => barrier ||= drainProject(projectLease).finally(()=>{barrier=null;});
  window.__prepareNativeSwitch = async () => {
    if (document.body) document.body.inert=true;
    const result=await window.__flushBeforeProjectSwitch();
    if (!result.ok && document.body) document.body.inert=false;
    return result;
  };
  async function switchProjectWithFlush(openFn) {
    const res = await window.__flushBeforeProjectSwitch();
    if (!res.ok) return res;
    return openFn();
  }
  function nbScheduleSave() {
    const nb = ensureNotebook();
    const lease = projectLease;
    const revision = ++nbSaveRevision;
    const projectId = state.project?.projectId;
    const current = () => revision === nbSaveRevision && projectId === state.project?.projectId;
    nb.dirty = true;
    if (current()) {
      nb.syncStatus = 'saving';
      const st = $('nb-status');
      if (st) st.textContent = nbFormatTopStatus(nbComputeResults(), nb);
    }
    if (nbSaveTimer) clearTimeout(nbSaveTimer);
    nbSaveTimer = setTimeout(() => {
      nbSaveTimer = null;
      nbExecuteSave(revision, projectId, lease);
    }, 320);
    nbUpdateAutoSaveHint();
  }
  async function nbOpenStripImage(slotId, relPath, extraOpts = {}) {
    const hit = nbFindStrip(slotId);
    if (!hit || !relPath) return;
    if(activeWork)throw Error('已有任务进行中，请稍后重试');
    const { blot, strip } = hit;
    const seq = (nbSlotReqSeq.get(slotId) || 0) + 1;
    nbSlotReqSeq.set(slotId, seq);
    clearTimeout(nbRotPending.get(slotId)?.timer);
    nbRotPending.delete(slotId);
    const reqMethod = extraOpts.quantMethod || strip.quantMethod || 'uniform_box';
    const useInitialEmpty = (extraOpts.initialEmpty !== undefined)
      ? !!extraOpts.initialEmpty
      : (reqMethod === 'uniform_box' && !Array.isArray(extraOpts.customBoxes) && !extraOpts.autoDetectBoxes);
    const out = await call('wb_slot.open', {
      slotId, path: relPath, channel: 'gray', rotationDeg: 0, padColor: strip.padColor || 'FFFFFF',
      autoCrop: !!state.userPresets?.wbAutoCrop,
      quantMethod: reqMethod,
      rollingBallRadius: Math.max(0, Math.min(500, Number(strip.rollingBallRadius || 0))),
      initialEmpty: useInitialEmpty,
      ...extraOpts,
    });
    if (nbSlotReqSeq.get(slotId) !== seq || nbFindStrip(slotId)?.strip !== strip) return;
    nbRollback.delete(strip);
    Object.assign(strip, {
      path: out.path, imageFile: out.imageFile, originalSha256: out.originalSha256,
      channel: out.channel, rotationDeg: out.rotationDeg, padColor: out.padColor,
      previewVersion: out.previewVersion, previewDataURL: out.previewDataURL, previewWidth: out.previewWidth, previewHeight: out.previewHeight,
      fullPreviewDataURL: out.fullPreviewDataURL || out.previewDataURL,
      sourceWidth: out.sourceWidth || out.previewWidth, sourceHeight: out.sourceHeight || out.previewHeight,
      cropRoi: out.cropRoi || null, autoCropped: !!out.autoCropped,
      boxKind: out.boxKind || 'already_cropped',
      quantMethod: out.quantMethod || out.profile?.quantMethod || 'uniform_box',
      bitDepth: out.bitDepth || out.profile?.bitDepth || 8,
      maxVal: out.maxVal || out.profile?.maxVal || 255,
      polarity: out.profile?.polarity || strip.polarity,
      boxW: out.profile?.boxW || null,
      boxH: out.profile?.boxH || null,
      roiZoom: 1, roiPanX: 0, roiPanY: 0, selectedSplit: null,
      cardZoom: 1, cardPanX: 0, cardPanY: 0, selectedBoxNum: null,
      customBoxes: useInitialEmpty ? [] : (Array.isArray(extraOpts.customBoxes) ? extraOpts.customBoxes : null),
      profile: out.profile, laneOffset: 0,
      peakRoiConfirmed: reqMethod === 'profile_peak' && !!(extraOpts.cropRoi || extraOpts.autoCrop || out.autoCropped || extraOpts.boundaries || extraOpts.equalSplitCount),
      peakDrawMode: reqMethod === 'profile_peak' && !extraOpts.cropRoi && !extraOpts.autoCrop && !out.autoCropped && !extraOpts.boundaries && !extraOpts.equalSplitCount,
      peakFullRedraw: false,
      _peakRestored: false,
    });
    if (strip.firstLaneMarker && (out.profile?.bands || []).length > 0 && !strip.markerBandNumbers.includes(1)) {
      strip.markerBandNumbers = [1, ...(strip.markerBandNumbers || [])];
    }
    if (!strip.proteinName && out.inferredProtein?.proteinName) strip.proteinName = out.inferredProtein.proteinName;
    if (!strip.proteinName) strip.proteinName = strip.role === 'internal' ? 'GAPDH' : (out.imageFile || '目的蛋白').replace(/\.[^.]+$/, '');
    nbEnsureLanesForCount(blot, out.profile?.peakCount || 0);
    if (!ensureNotebook().mergeBlotIds.includes(blot.id)) ensureNotebook().mergeBlotIds.push(blot.id);
    nbScheduleSave();
    if (!nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook);
    else nbPatchResults();
  }
  function nbUpdateStrip(slotId, patch) {
    const task=applyStripUpdate(slotId,patch);
    wbEdits.add(task);
    const done=()=>wbEdits.delete(task);
    task.then(done,done);
    return task;
  }
  async function applyStripUpdate(slotId, patch) {
    const hit = nbFindStrip(slotId);
    if (!hit || !hit.strip.path) return;
    const { blot, strip } = hit;
    const seq = (nbSlotReqSeq.get(slotId) || 0) + 1;
    nbSlotReqSeq.set(slotId, seq);
    const project = state.project?.projectId;
    const current = () => project === state.project?.projectId && nbFindStrip(slotId)?.strip === strip && nbSlotReqSeq.get(slotId) === seq;
    let out;
    try {
      out = await call('wb_slot.update', { slotId, previewVersion: strip.previewVersion || null, ...patch });
      if (out.previewUnchanged && out.previewVersion !== strip.previewVersion) throw Error('预览版本已变化');
    } catch (error) {
      if (!current()) return;
      const prior = nbRollback.get(strip);
      if (prior) Object.assign(strip, prior);
      nbRollback.delete(strip);
      nbPreviewRotate(slotId, strip.rotationDeg);
      if (!nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook);
      else nbPatchResults();
      toast('条带更新失败，已恢复上次结果，请重试');
      return false;
    }
    // Drop stale out-of-order responses so rapid deletes/edits never resurrect old boxes.
    if (!current()) return;
    const prevUrl = strip.previewDataURL;
    const nextUrl = out.previewDataURL;
    const keepPreview = out.previewUnchanged === true && !!prevUrl;
    if (!keepPreview && nextUrl && nextUrl !== prevUrl && typeof Image === 'function') {
      let decodeFailed = false;
      try {
        const pre = new Image();
        pre.src = nextUrl;
        if (typeof pre.decode === 'function') await pre.decode();
      } catch (_) {
        decodeFailed = true;
      }
      if (!current()) return;
      if (decodeFailed) {
        const prior = nbRollback.get(strip);
        if (prior) Object.assign(strip, prior);
        nbRollback.delete(strip);
        nbPreviewRotate(slotId, strip.rotationDeg);
        if (!nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook);
        else nbPatchResults();
        toast('条带预览解码失败，已保留上次结果，请重试');
        return false;
      }
    }
    const commitSwap = () => {
      if (!current()) return;
      nbRollback.delete(strip);
      strip.previewVersion = out.previewVersion;
      Object.assign(strip, {
        channel: out.channel, rotationDeg: out.rotationDeg, padColor: out.padColor,
        previewDataURL: keepPreview ? strip.previewDataURL : (out.previewDataURL || strip.previewDataURL),
        previewWidth: keepPreview ? (strip.previewWidth || out.previewWidth) : out.previewWidth,
        previewHeight: keepPreview ? (strip.previewHeight || out.previewHeight) : out.previewHeight,
        fullPreviewDataURL: keepPreview ? strip.fullPreviewDataURL : (out.fullPreviewDataURL || strip.fullPreviewDataURL || out.previewDataURL),
        sourceWidth: out.sourceWidth || strip.sourceWidth || out.previewWidth,
        sourceHeight: out.sourceHeight || strip.sourceHeight || out.previewHeight,
        cropRoi: 'cropRoi' in out ? (out.cropRoi || null) : strip.cropRoi,
        autoCropped: 'autoCropped' in out ? !!out.autoCropped : strip.autoCropped,
        boxKind: out.boxKind || strip.boxKind || 'already_cropped',
        quantMethod: out.quantMethod || out.profile?.quantMethod || strip.quantMethod || 'uniform_box',
        bitDepth: out.bitDepth || out.profile?.bitDepth || strip.bitDepth || 8,
        maxVal: out.maxVal || out.profile?.maxVal || strip.maxVal || 255,
        profile: out.profile,
        polarity: out.profile?.polarity || strip.polarity,
        baseline: out.profile?.baseline || strip.baseline,
        smoothing: out.profile?.smoothing || strip.smoothing,
        sensitivity: out.profile?.sensitivity ?? strip.sensitivity,
      });
      if ('cropRoi' in patch || patch.peakRedrawDone || patch.equalSplitCount || 'boundaries' in patch) {
        strip.peakDrawMode = false;
        strip.peakFullRedraw = false;
        if (strip.quantMethod === 'profile_peak' || patch.quantMethod === 'profile_peak') strip.peakRoiConfirmed = true;
      }
      if ('boxW' in patch) strip.boxW = patch.boxW;
      if ('boxH' in patch) strip.boxH = patch.boxH;
      if ('bgBandPx' in patch) strip.bgBandPx = patch.bgBandPx;
      if ('bgMethod' in patch) strip.bgMethod = patch.bgMethod;
      if ('rollingBallRadius' in patch) strip.rollingBallRadius = Math.max(0, Math.min(500, Number(patch.rollingBallRadius || 0)));
      else if (out.profile?.rollingBallRadius != null) strip.rollingBallRadius = Number(out.profile.rollingBallRadius);
      if ('customBoxes' in patch) strip.customBoxes = out.profile?.bands?.map(b => ({cx:b.cx,cy:b.cy})) || patch.customBoxes;
      if ('firstLaneMarker' in patch) strip.firstLaneMarker = !!patch.firstLaneMarker;
      if (patch.resetBoxes || patch.autoDetectBoxes) { strip.customBoxes = null; strip.boxW = null; strip.boxH = null; strip.selectedBoxNum = null; }
      if (Array.isArray(patch.customBoxes) && patch.customBoxes.length === 0) {
        strip.boxW = null; strip.boxH = null; strip.selectedBoxNum = null; strip.markerBandNumbers = [];
      } else if ((patch.rotationDeg != null || patch.autoStraighten || patch.autoDetectBoxes) && out.profile?.quantMethod === 'uniform_box' && Array.isArray(out.profile.bands)) {
        if (out.profile.bands.length === 0) { strip.customBoxes = []; strip.boxW = null; strip.boxH = null; }
        else { strip.customBoxes = out.profile.bands.map(b => ({ cx: b.cx, cy: b.cy })); }
      }
      if (out.profile?.quantMethod === 'uniform_box' && Array.isArray(out.profile.bands) && out.profile.bands.length > 0) {
        strip.boxW = out.profile.boxW || strip.boxW;
        strip.boxH = out.profile.boxH || strip.boxH;
      }
      if (patch.autoStraighten || patch.autoDetectBoxes) {
        const info = out.profile?.alignment?.parameters;
        if (info?.reason === 'inconsistent_redetection') toast('旋转后条带不一致，已保留原角度，请手动核对');
        else if (info?.reason) toast('未找到可信的倾角，已保留当前角度');
        else if (!info?.correctionDeg) toast('条带接近水平，已保留当前角度');
      }
      if (patch.quantMethod === 'profile_peak' && !('cropRoi' in patch) && !patch.peakRedrawDone && !patch.equalSplitCount && !('boundaries' in patch)) {
        if (!strip.peakRoiConfirmed && !strip._peakRestored) {
          strip.peakDrawMode = true;
          strip.peakFullRedraw = false;
        }
        strip.drawerTab = 'splits';
      }
      if (patch.equalSplitCount) strip._keepEmptySegments = true;
      if (patch.resetSplits) { strip.selectedSplit = null; strip._keepEmptySegments = false; strip._savedBoundaries = null; strip._savedManualSplits = false; }
      if (!blot.lanes.length && (out.profile?.peakCount || 0) > 0) nbEnsureLanesForCount(blot, out.profile.peakCount);
      nbScheduleSave();
      const pendingRot = nbRotPending.get(slotId);
      if (!keepPreview && nextUrl && nextUrl !== prevUrl && !pendingRot?.timer) {
        for (const imgId of [`nb-img-${slotId}`, `nb-drawer-img-${slotId}`]) {
          const imgEl = $(imgId);
          if (imgEl && imgEl.getAttribute?.('src') !== nextUrl) {
            imgEl.setAttribute?.('src', nextUrl);
            if (imgEl.style) imgEl.style.transform = '';
          }
        }
      }
      if (!nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook);
      else nbPatchResults();
      if (pendingRot) nbPreviewRotate(slotId, pendingRot.targetDeg);
    };
    if (!keepPreview && nextUrl && nextUrl !== prevUrl && typeof requestAnimationFrame === 'function') {
      await new Promise(resolve => requestAnimationFrame(() => { commitSwap(); resolve(); }));
    } else {
      commitSwap();
    }
  }
  function nbDataDigest(res) {
    const nb = ensureNotebook();
    if (!res?.ok) return '';
    const blot = nbActiveBlot();
    const selectedBlots = nb.blots.length > 1 ? nb.blots.filter(b => nb.mergeBlotIds.includes(b.id)) : [blot];
    const normNum = v => (v == null || !Number.isFinite(Number(v))) ? null : Number(v);
    const parts = {
      norm: nb.normMode || 'fold_change_per_blot',
      ctrl: res.controlGroup || nb.controlGroup || '',
      hasDenom: !!res.hasDenom,
      blots: selectedBlots.map(b => ({
        id: b.id || '',
        name: b.name || '',
        lanes: (b.lanes || []).map(l => [Number(l.laneIndex), String(l.group || ''), l.included !== false]),
        strips: (b.strips || []).filter(s => s.path && s.profile).map(s => ({
          slotId: s.slotId || '',
          role: s.role || '',
          proteinName: s.proteinName || '',
          denominatorSlotId: s.denominatorSlotId || '',
          path: s.path || '',
          sourceSha256: s.originalSha256 || s.sourceSha256 || s.profile?.originalSha256 || s.profile?.sourceSha256 || '',
          channel: s.channel || s.profile?.channel || '',
          quantMethod: s.profile?.quantMethod || s.quantMethod || 'uniform_box',
          bgMethod: s.profile?.bgMethod, bgBandPx: s.profile?.bgBandPx,
          rollingBallRadius: normNum(s.rollingBallRadius ?? s.profile?.rollingBallRadius),
          invertLut: !!(s.invertLut ?? s.profile?.invertLut),
          rotationDeg: normNum(s.rotationDeg ?? s.profile?.rotationDeg),
          laneOffset: Number(s.laneOffset || 0),
          markerBandNumbers: (s.markerBandNumbers || []).map(Number),
          boxGeometry: s.profile?.boxSize || s.boxSize || null,
          bands: (nbStripBands(s) || []).map(bd => ({
            number: Number(bd.number),
            laneIndex: bd.laneIndex != null ? Number(bd.laneIndex) : null,
            netArea: normNum(bd.netArea),
            netIntDen: normNum(bd.netIntDen),
            peakAUC: normNum(bd.peakAUC),
            signedNetIntDen: normNum(bd.signedNetIntDen),
            left: normNum(bd.left),
            right: normNum(bd.right),
            box: bd.box ? [normNum(bd.box.x), normNum(bd.box.y), normNum(bd.box.w ?? bd.box.width), normNum(bd.box.h ?? bd.box.height)] : null,
          })),
        })),
      })),
    };
    return JSON.stringify(parts);
  }
  const nbBuildSendDigest = nbDataDigest;
  function nbNextActionState(res, nb) {
    if (!res?.ok) {
      return { kind: 'empty', footerLabel: '直接进入数据与作图 →', topLabel: '送到 Prism 精修与出图 →', disabled: true };
    }
    const digest = nbDataDigest(res);
    const sent = nb?.sentState;
    const hasSent = !!(sent && (sent.firstTableId || sent.firstGraphId));
    if (!hasSent) {
      return { kind: 'create', footerLabel: '生成表和图并进入作图 →', topLabel: '生成表和图并进入 →', disabled: false };
    }
    if (sent.digest && sent.digest === digest) {
      return { kind: 'navigate', footerLabel: '进入数据与作图 →', topLabel: '进入已有表图 →', disabled: false };
    }
    return { kind: 'update', footerLabel: '更新已有表图并进入 →', topLabel: '更新已有表图 →', disabled: false };
  }
  async function nbSendToPrism(opts = {}) {
    const saveAsNew = !!opts.saveAsNew;
    const nb = ensureNotebook();
    const res = await nbReadyResults();
    if (!res.ok) return toast(res.error || '请先放入至少一张目的蛋白条带图并确保泳道对齐');
    const actState = nbNextActionState(res, nb);
    if (!saveAsNew && actState.kind === 'navigate' && nb.sentState) {
      state.scene = 'data';
      state.project = await call('project.summary').catch(() => state.project);
      await prism.load().catch(() => {});
      const tgtId = nb.sentState.firstGraphId || nb.sentState.firstTableId;
      const tgtGrp = nb.sentState.firstGraphId ? 'graph' : 'table';
      if (tgtId) {
        try { await prism.openTarget(tgtGrp, tgtId); } catch (_) {}
      }
      render();
      return;
    }
    if (nbSaveTimer) { clearTimeout(nbSaveTimer); nbSaveTimer = null; }
    nb.sendingToPrism = true;
    render();
    try {
      await request('wb_notebook.save', { wbNotebook: nbSerialize() }).catch(() => {});
      const selectedBlots = nb.blots.length > 1 ? nb.blots.filter(b => nb.mergeBlotIds.includes(b.id)) : [nbActiveBlot()];
      const syncBlots = selectedBlots.map(b => nbSyncPayload(b)).filter(p => p.strips.length);
      const targetSpecs = [];
      const specByGroupKey = new Map();
      for (const blot of selectedBlots) {
        for (const s of blot.strips) {
          if (s.role !== 'target' || !s.path || !s.profile) continue;
          if (nbStripBands(s).length === 0) continue;
          const tName = (s.proteinName || s.imageFile || '目的蛋白').trim();
          const dStrip = nbResolveDenom(blot, s);
          const iName = dStrip ? (dStrip.proteinName || dStrip.imageFile || '内参').trim() : '';
          const tChannel = String(s.channel || s.profile?.channel || '').trim();
          const iChannel = dStrip ? String(dStrip.channel || dStrip.profile?.channel || '').trim() : '';
          const pairChannel = (tChannel && iChannel && tChannel !== iChannel) ? `${tChannel}/${iChannel}` : (tChannel || iChannel);
          const tQuantMethod = String(s.profile?.quantMethod || s.quantMethod || '').trim();
          const iQuantMethod = dStrip ? String(dStrip.profile?.quantMethod || dStrip.quantMethod || '').trim() : '';
          const pairQuantMethod = (tQuantMethod && iQuantMethod && tQuantMethod !== iQuantMethod) ? `${tQuantMethod}/${iQuantMethod}` : (tQuantMethod || iQuantMethod);
          const groupKey = `${tName}::${iName}::${pairChannel}::${pairQuantMethod}`;
          let spec = specByGroupKey.get(groupKey);
          if (!spec) {
            spec = {
              targetProtein: tName,
              internalProtein: iName,
              blotIds: [],
              ...(tChannel ? { channel: tChannel } : {}),
              ...(tQuantMethod ? { quantMethod: tQuantMethod } : {}),
              _pairChannel: pairChannel,
              _pairQuantMethod: pairQuantMethod,
            };
            specByGroupKey.set(groupKey, spec);
            targetSpecs.push(spec);
          }
          if (!spec.blotIds.includes(blot.name)) spec.blotIds.push(blot.name);
        }
      }
      for (const spec of targetSpecs) {
        spec.blotIds.sort();
        const fullKey = `${spec.targetProtein}::${spec.internalProtein}::${spec.blotIds.join(',')}::${spec._pairChannel || spec.channel || ''}::${spec._pairQuantMethod || spec.quantMethod || ''}`;
        delete spec._pairChannel;
        delete spec._pairQuantMethod;
        const prevMapped = (!saveAsNew && nb.sentState?.targetsMap?.[fullKey]) || null;
        if (prevMapped?.tableId) spec.targetTableId = prevMapped.tableId;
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
        targets: targetSpecs, saveAsNew,
      });
      if (!out.ok) return toast('未能生成 Prism 图表，请检查条带对齐情况');
      if (!saveAsNew) nb.sentState = {
        digest: nbDataDigest(res),
        firstTableId: out.firstTableId || null,
        firstGraphId: out.firstGraphId || null,
        firstAnalysisId: out.firstAnalysisId || null,
        tableIds: (out.created || []).map(x => x.tableId).filter(Boolean),
        analysisIds: (out.created || []).map(x => x.analysisId).filter(Boolean),
        graphIds: (out.created || []).map(x => x.graphId).filter(Boolean),
        targetsMap: { ...(nb.sentState?.targetsMap || {}), ...(out.targetsMap || {}) },
        sentAt: new Date().toISOString(),
      };
      await request('wb_notebook.save', { wbNotebook: nbSerialize() }).catch(() => {});
      state.scene = 'data';
      state.project = await call('project.summary');
      await prism.openTarget(out.firstGraphId ? 'graph' : 'table', out.firstGraphId || out.firstTableId, out.workspace);
      render();
      if (out.reusedCount && !out.createdCount) toast(`已就地更新 ${out.reusedCount} 组已有表图（未生成重复副本）`);
      else if (out.reusedCount && out.createdCount) toast(`已更新 ${out.reusedCount} 组、新建 ${out.createdCount} 组表图`);
      else toast(`已送达 Prism：生成 ${out.created.length} 组数据表与发表级柱状图`);
    } finally {
      nb.sendingToPrism = false;
    }
  }
  function nbSvgRatioFromClient(svg, clientX) {
    const W = 680, H = 152, L = 40, R = 16, plotW = W - L - R;
    let vx = null;
    if (svg?.getScreenCTM && svg?.createSVGPoint) {
      try {
        const ctm = svg.getScreenCTM();
        const inv = ctm?.inverse?.();
        if (inv) {
          const pt = svg.createSVGPoint();
          pt.x = clientX; pt.y = 0;
          const mapped = pt.matrixTransform(inv);
          if (Number.isFinite(mapped?.x)) vx = mapped.x;
        }
      } catch (_) {}
    }
    if (vx == null) {
      const box = svg?.getBoundingClientRect?.();
      if (!box || !(box.width > 0)) return 0;
      const scale = box.height > 0 ? Math.min(box.width / W, box.height / H) : (box.width / W);
      const drawW = W * scale, drawLeft = box.left + (box.width - drawW) / 2;
      vx = (clientX - drawLeft) / Math.max(1e-6, scale);
    }
    return Math.max(0, Math.min(1, (vx - L) / plotW));
  }
  function nbClientToSplitPos(host, mode, minX, maxX, clientX) {
    let ratio = 0;
    if (mode === 'svg') {
      ratio = nbSvgRatioFromClient(host, clientX);
    } else {
      const box = host?.getBoundingClientRect?.();
      if (box?.width > 0) ratio = Math.max(0, Math.min(1, (clientX - box.left) / box.width));
    }
    const span = Math.max(1, maxX - minX);
    return { ratio, pos: Math.round(minX + ratio * span) };
  }
  function nbRoiNormFromRect(rect, clientX, clientY) {
    if (!rect || !(rect.width > 0) || !(rect.height > 0)) return { nx: 0, ny: 0 };
    return {
      nx: Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)),
      ny: Math.max(0, Math.min(1, (clientY - rect.top) / rect.height)),
    };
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
    const bx = (roi.x / srcW * 100).toFixed(3), by = (roi.y / srcH * 100).toFixed(3);
    const bw = Math.max(1, roi.width / srcW * 100).toFixed(3), bh = Math.max(1, roi.height / srcH * 100).toFixed(3);
    const boxLabel = strip.cropRoi ? (strip.autoCropped ? (NB_BOX_LABELS[strip.boxKind] || '自动聚焦') : '已手动框选') : '当前全图';
    const zoom = Math.max(1, Math.min(6, Number(strip.roiZoom || 1)));
    const zW = Math.max(1, Math.round(baseW * zoom)), zH = Math.max(1, Math.round(baseH * zoom));
    return `<div class="wb-nb-roi-wrap">
      <div class="wb-nb-roi-bar">
        <strong>原图放大框选</strong>
        <span class="wb-nb-crop-badge">${esc(boxLabel)}</span>
        <span class="work-muted">${srcW}×${srcH} px</span>
        <button type="button" class="btn btn-xs" data-roi-zoom="${sid}|out">−</button>
        <button type="button" class="btn btn-xs wb-nb-zoom-reset" data-roi-zoom="${sid}|reset" data-roi-zoom-label="${sid}" title="点击复位为 100% 适应">${Math.round(zoom * 100)}%</button>
        <button type="button" class="btn btn-xs" data-roi-zoom="${sid}|in">+</button>
        <button type="button" class="btn btn-xs" data-nb-auto-crop="${sid}">一键自动定位</button>
        <button type="button" class="btn btn-xs" data-nb-reset-crop="${sid}">重置全图</button>
      </div>
      <div class="wb-nb-roi-viewport ${spaceHeld ? 'is-space-pan' : ''}" data-roi-viewport="${sid}" data-base-w="${baseW}" data-base-h="${baseH}" data-src-w="${srcW}" data-src-h="${srcH}">
        <div class="wb-nb-roi-world" data-roi-world="${sid}" data-base-w="${baseW}" data-base-h="${baseH}" style="width:${zW}px;height:${zH}px">
          <div class="wb-nb-roi-stage" data-roi-stage="${sid}">
            <img draggable="false" src="${strip.fullPreviewDataURL || strip.previewDataURL}" alt="原图框选预览">
            <div class="wb-nb-roi-box" data-roi-box="${sid}" style="left:${bx}%;top:${by}%;width:${bw}%;height:${bh}%">
              <span class="wb-nb-roi-handle" data-roi-handle="nw" data-roi-slot="${sid}"></span>
              <span class="wb-nb-roi-handle" data-roi-handle="ne" data-roi-slot="${sid}"></span>
              <span class="wb-nb-roi-handle" data-roi-handle="sw" data-roi-slot="${sid}"></span>
              <span class="wb-nb-roi-handle" data-roi-handle="se" data-roi-slot="${sid}"></span>
            </div>
          </div>
        </div>
      </div>
      <div class="wb-nb-split-hint">双指滑动原生平移 · ⌘/双指捏合缩放（100%–600%）· 按住 Space/中键拖动平移 · 任意方向拉框或拖四角微调（松手才刷新）</div>
    </div>`;
  }
  function nbStripOverlayHtml(strip) {
    const profile = strip.profile;
    if (!profile) return '';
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
  function nbPeakShowsFull(strip) {
    return strip?.profile?.quantMethod === 'profile_peak' && !!strip.peakDrawMode && !!strip.peakFullRedraw && !!strip.fullPreviewDataURL;
  }
  function nbCardImgSrc(strip) {
    return nbFullBox(strip) || nbPeakShowsFull(strip) ? strip.fullPreviewDataURL : strip.previewDataURL;
  }
  function nbCardDisplayRoi(strip) {
    if (nbPeakShowsFull(strip)) {
      return {
        x: 0, y: 0,
        width: Math.max(1, Number(strip.sourceWidth || strip.profile?.width || strip.previewWidth || 1)),
        height: Math.max(1, Number(strip.sourceHeight || strip.profile?.height || strip.previewHeight || 1)),
      };
    }
    return nbGetRoi(strip);
  }
  function nbPeakRoiBoxHtml(strip) {
    if (!strip?.profile || strip.profile?.quantMethod !== 'profile_peak') return '';
    const sid = esc(strip.slotId);
    if (strip.peakDrawMode) {
      return `<div class="wb-nb-peak-roi-box is-draw-mode" data-nb-peak-draw="${sid}"><div class="wb-nb-peak-roi-draft" data-nb-peak-draft="${sid}" hidden></div><span class="wb-nb-peak-pill" data-nb-peak-pill="${sid}" hidden></span></div>`;
    }
    const handles = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'].map(d =>
      `<span class="wb-nb-peak-handle" data-nb-peak-handle="${d}" data-nb-slot="${sid}" title="拖拉调整波峰测区大方框"></span>`
    ).join('');
    return `<div class="wb-nb-peak-roi-box" data-nb-peak-roi="${sid}">${handles}<span class="wb-nb-peak-pill" data-nb-peak-pill="${sid}" hidden></span></div>`;
  }
  // Auto focus changes only the viewport. Manual crop still defines the analysis extent.
  function nbFullBox(s) {
    return s?.profile?.quantMethod === 'uniform_box' && s.autoCropped && s.cropRoi && s.fullPreviewDataURL;
  }
  function nbGetRoi(strip) {
    if (nbFullBox(strip)) return {x:0, y:0, width:strip.sourceWidth, height:strip.sourceHeight};
    const p = strip?.profile || {};
    const r = p.roi || strip?.cropRoi;
    if (r && r.width > 0 && r.height > 0) return { x: Number(r.x || 0), y: Number(r.y || 0), width: Number(r.width), height: Number(r.height) };
    return {
      x: 0, y: 0,
      width: Math.max(1, Number(strip?.sourceWidth || p.width || strip?.previewWidth || 1)),
      height: Math.max(1, Number(strip?.sourceHeight || p.height || strip?.previewHeight || 1)),
    };
  }
  function nbBoxStagePoint(stageEl, strip, clientX, clientY) {
    const roi = nbGetRoi(strip);
    const rect = stageEl?.getBoundingClientRect?.();
    if (!rect || !(rect.width > 0) || !(rect.height > 0)) {
      return { x: roi.x, y: roi.y, nx: 0, ny: 0, rx: roi.x, ry: roi.y, rw: roi.width, rh: roi.height };
    }
    const nx = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (clientY - rect.top) / rect.height));
    return { x: roi.x + nx * roi.width, y: roi.y + ny * roi.height, nx, ny, rx: roi.x, ry: roi.y, rw: roi.width, rh: roi.height };
  }
  function computeUniformResize(origBox, handle, pt, roi, allBoxes) {
    const rx = Number(roi.x || 0), ry = Number(roi.y || 0);
    const rw = Math.max(8, Number(roi.width || 1)), rh = Math.max(8, Number(roi.height || 1));
    const minS = 8;
    let x0 = Number(origBox.x), y0 = Number(origBox.y);
    let x1 = x0 + Number(origBox.width), y1 = y0 + Number(origBox.height);
    if (handle.includes('w')) x0 = Math.max(rx, Math.min(x1 - minS, pt.x));
    if (handle.includes('e')) x1 = Math.min(rx + rw, Math.max(x0 + minS, pt.x));
    if (handle.includes('n')) y0 = Math.max(ry, Math.min(y1 - minS, pt.y));
    if (handle.includes('s')) y1 = Math.min(ry + rh, Math.max(y0 + minS, pt.y));
    const newW = Math.max(minS, Math.min(rw, Math.round(x1 - x0)));
    const newH = Math.max(minS, Math.min(rh, Math.round(y1 - y0)));
    // Keep dragged box anchored by its opposite edge/corner.
    const dragX0 = handle.includes('w') ? (x1 - newW) : x0;
    const dragY0 = handle.includes('n') ? (y1 - newH) : y0;
    const dragCx = dragX0 + newW / 2, dragCy = dragY0 + newH / 2;
    const boxes = (allBoxes || []).map(b => {
      if (Number(b.number) === Number(origBox.number)) {
        return { number: b.number, cx: dragCx, cy: dragCy, x: dragX0, y: dragY0, width: newW, height: newH };
      }
      const nx = Math.max(rx, Math.min(rx + rw - newW, Math.round(Number(b.cx) - newW / 2)));
      const ny = Math.max(ry, Math.min(ry + rh - newH, Math.round(Number(b.cy) - newH / 2)));
      return { number: b.number, cx: nx + newW / 2, cy: ny + newH / 2, x: nx, y: ny, width: newW, height: newH };
    });
    return { boxW: newW, boxH: newH, boxes };
  }
  function nbGetRefStripForCopy(blot, strip) {
    const cands = (blot?.strips || []).filter(s =>
      s.slotId !== strip.slotId && s.path && s.profile?.quantMethod === 'uniform_box' && (s.profile?.bands || []).length > 0
    );
    return cands.find(s => s.role === 'internal') || cands[0] || null;
  }
  function nbSetCardZoom(slotId, nextZoom, anchorX = null, anchorY = null) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const s = hit.strip;
    const z1 = Math.max(1, Math.min(6, Math.round(Number(nextZoom || 1) * 100) / 100));
    let anchor = null;
    if (nbFullBox(s) && anchorX == null) {
      const viewport = document.querySelector?.(`[data-nb-card-viewport="${slotId}"]`);
      if (viewport) { anchorX = viewport.clientWidth/2; anchorY = viewport.clientHeight/2; }
    }
    if (anchorX != null && anchorY != null && typeof document !== 'undefined') {
      const vp = document.querySelector?.(`[data-nb-card-viewport="${slotId}"]`);
      const world = document.querySelector?.(`[data-nb-card-world="${slotId}"]`);
      const vr = vp?.getBoundingClientRect?.();
      const wr = world?.getBoundingClientRect?.();
      if (vr && wr && wr.width > 0 && wr.height > 0) {
        const cx = vr.left + anchorX, cy = vr.top + anchorY;
        anchor = {
          relX: Math.max(0, Math.min(1, (cx - wr.left) / wr.width)),
          relY: Math.max(0, Math.min(1, (cy - wr.top) / wr.height)),
          vx: anchorX, vy: anchorY,
        };
      }
    }
    if (z1 <= 1.001) { s.cardZoom = 1; s.cardPanX = 0; s.cardPanY = 0; }
    else { s.cardZoom = z1; }
    nbApplyCardTransform(slotId, anchor);
  }
  function nbApplyCardTransform(slotId, anchor = null) {
    const hit = nbFindStrip(slotId);
    if (!hit || typeof document === 'undefined') return;
    const vp = document.querySelector?.(`[data-nb-card-viewport="${slotId}"]`);
    const world = document.querySelector?.(`[data-nb-card-world="${slotId}"]`);
    const label = document.querySelector?.(`[data-nb-card-zoom-label="${slotId}"]`);
    const z = Math.max(1, Math.min(6, Number(hit.strip.cardZoom || 1)));
    const baseW = Math.max(1, Number(vp?.dataset?.baseW || world?.dataset?.baseW || 0));
    const baseH = Math.max(1, Number(vp?.dataset?.baseH || world?.dataset?.baseH || 0));
    if (world?.style && baseW > 0 && baseH > 0) {
      const nextW = Math.max(1, Math.round(baseW * z));
      const nextH = Math.max(1, Math.round(baseH * z));
      world.style.width = `${nextW}px`;
      world.style.height = `${nextH}px`;
      world.style.transform = '';
      if (vp) {
        if (z <= 1.001 && vp.dataset?.focusX) nbCenterFocus(vp);
        else if (z <= 1.001) { vp.scrollLeft = 0; vp.scrollTop = 0; }
        else if (anchor && vp.dataset?.focusX) {
          const r = world.getBoundingClientRect(), v = vp.getBoundingClientRect();
          vp.scrollLeft += r.left + r.width*anchor.relX - v.left - anchor.vx;
          vp.scrollTop += r.top + r.height*anchor.relY - v.top - anchor.vy;
        }
        else if (anchor && vp.clientWidth > 0 && vp.clientHeight > 0) {
          const padL = nextW < vp.clientWidth ? (vp.clientWidth - nextW) / 2 : 0;
          const padT = nextH < vp.clientHeight ? (vp.clientHeight - nextH) / 2 : 0;
          vp.scrollLeft = Math.max(0, Math.round(padL + anchor.relX * nextW - anchor.vx));
          vp.scrollTop = Math.max(0, Math.round(padT + anchor.relY * nextH - anchor.vy));
        }
      }
    }
    if (label) label.textContent = `${Math.round(z * 100)}%`;
  }
  function nbSetCardTool(slotId, tool) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    hit.strip.cardTool = tool === 'pan' ? 'pan' : 'box';
    const vp = document.querySelector?.(`[data-nb-card-viewport="${slotId}"]`);
    if (vp?.classList) vp.classList.toggle('is-pan-tool', hit.strip.cardTool === 'pan');
    const btns = document.querySelectorAll?.(`[data-nb-card-tool^="${slotId}|"]`) || [];
    for (const b of btns) {
      const active = b.dataset.nbCardTool === `${slotId}|${hit.strip.cardTool}`;
      b.classList?.toggle('is-active', active);
    }
  }
  function nbPreviewRotate(slotId, targetDeg) {
    const hit = nbFindStrip(slotId);
    if (!hit || typeof document === 'undefined') return;
    const deg = Number(targetDeg);
    if (!Number.isFinite(deg)) return;
    const delta = deg - Number(hit.strip.rotationDeg || 0);
    const rotCss = Math.abs(delta) > 0.01 ? `rotate(${delta.toFixed(2)}deg)` : '';
    for (const imgId of [`nb-img-${slotId}`, `nb-drawer-img-${slotId}`]) {
      const img = $(imgId);
      if (img?.style) {
        img.style.transformOrigin = 'center center';
        img.style.transform = rotCss;
      }
    }
    const inp = document.querySelector?.(`[data-nb-rot-input="${slotId}"]`);
    if (inp && document.activeElement !== inp) inp.value = String(deg);
  }
  function nbScheduleRotate(slotId, targetDeg, delayMs = 180) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    const deg = Math.round(Number(targetDeg) * 1e4) / 1e4;
    if (!Number.isFinite(deg) || Math.abs(deg) > 360) return;
    nbSlotReqSeq.set(slotId, (nbSlotReqSeq.get(slotId) || 0) + 1);
    nbPreviewRotate(slotId, deg);
    const prev = nbRotPending.get(slotId);
    if (prev?.timer) clearTimeout(prev.timer);
    const projectId = state.project?.projectId;
    const timer = setTimeout(() => {
      const cur = nbRotPending.get(slotId);
      nbRotPending.delete(slotId);
      if (!cur || !state.project || state.project.projectId !== projectId) return;
      void nbUpdateStrip(slotId, { rotationDeg: cur.targetDeg });
    }, delayMs);
    nbRotPending.set(slotId, { timer, targetDeg: deg });
  }
  function nbRememberBoxes(s) {
    if (!nbRollback.has(s)) nbRollback.set(s, { profile: s.profile, customBoxes: s.customBoxes,
      boxW: s.boxW, boxH: s.boxH, firstLaneMarker: s.firstLaneMarker, selectedBoxNum: s.selectedBoxNum, markerBandNumbers: s.markerBandNumbers });
  }
  function nbApplyOptimisticBoxes(slotId, nextCenters, boxW, boxH) {
    const hit = nbFindStrip(slotId);
    if (!hit?.strip?.profile) return;
    const s = hit.strip;
    nbRememberBoxes(s);
    const p = s.profile;
    const roi = nbGetRoi(s);
    const rx = roi.x, ry = roi.y, rw = Math.max(1, roi.width), rh = Math.max(1, roi.height);
    const srcW = Math.max(1, Number(s.sourceWidth || p.width || s.previewWidth || rw));
    const srcH = Math.max(1, Number(s.sourceHeight || p.height || s.previewHeight || rh));
    const oldBands = p.bands || [];
    const sorted = (nextCenters || []).map(c => ({ cx: Number(c.cx), cy: Number(c.cy) }))
      .filter(c => Number.isFinite(c.cx) && Number.isFinite(c.cy))
      .sort((a, b) => a.cx - b.cx);
    if (sorted.length === 0) {
      s.customBoxes = []; s.boxW = null; s.boxH = null; s.selectedBoxNum = null;
      s.profile = { ...p, bands: [], boxes: [], boxW: null, boxH: null, peakCount: 0, boundaries: [], totalNetArea: 0, saturatedBandCount: 0 };
    } else {
      const uw = Math.max(6, Math.min(srcW, Math.round(Number(boxW || p.boxW || s.boxW || 40))));
      const uh = Math.max(6, Math.min(srcH, Math.round(Number(boxH || p.boxH || s.boxH || 26))));
      const bgPx = Math.max(1, Number(p.bgBandPx || s.bgBandPx || 8));
      const sameSize = p.boxW === uw && p.boxH === uh;
      const usedOld = new Set();
      const nextBands = sorted.map((c, idx) => {
        const bx = Math.max(0, Math.min(srcW - uw, Math.round(c.cx - uw / 2)));
        const by = Math.max(0, Math.min(srcH - uh, Math.round(c.cy - uh / 2)));
        let prev = null;
        if (sameSize) {
          let bestDist = 28;
          for (let oi = 0; oi < oldBands.length; oi++) {
            if (usedOld.has(oi)) continue;
            const ob = oldBands[oi];
            const dist = Math.hypot(Number(ob.cx) - c.cx, Number(ob.cy) - c.cy);
            if (dist < bestDist) { bestDist = dist; prev = ob; usedOld.add(oi); }
          }
        }
        const uy = Math.max(0, by - bgPx), uH = by - uy;
        const lH = Math.max(0, Math.min(srcH, by + uh + bgPx) - (by + uh));
        return {
          ...(prev || {
            boxArea: uw * uh, rawIntDen: 0, totalArea: 0, netArea: 0, netIntDen: 0,
            signedNetIntDen: 0, bgMean: 0, bgRawMean: 0, baselineStart: 0, baselineEnd: 0,
            peakHeight: 0, saturatedCount: 0, saturatedPct: 0, saturatedWarning: false,
            edgeClamped: false, relativeRatio: null, areaPct: 0,
          }),
          number: idx + 1, left: bx, right: bx + uw - 1,
          cx: Math.round(c.cx * 10) / 10, cy: Math.round(c.cy * 10) / 10,
          normCx: Math.round(((c.cx - rx) / rw) * 10000) / 10000,
          box: { x: bx, y: by, width: uw, height: uh },
          upperRing: { x: bx, y: uy, width: uw, height: uH },
          lowerRing: { x: bx, y: by + uh, width: uw, height: lH },
        };
      });
      s.customBoxes = sorted; s.boxW = uw; s.boxH = uh;
      s.profile = {
        ...p, bands: nextBands, boxes: nextBands.map(b => b.box),
        boxW: uw, boxH: uh, peakCount: nextBands.length,
      };
    }
    if (!nbPatchStripCard(slotId)) nbPreserveScroll(renderWbNotebook);
    else nbPatchResults();
  }
  function nbBakePreviewSvgText(svgEl) {
    const vb = String(svgEl?.getAttribute?.('viewBox') || '0 0 420 230').trim().split(/[\s,]+/).map(Number);
    const vw = vb.length === 4 && vb[2] > 0 ? vb[2] : 420;
    const vh = vb.length === 4 && vb[3] > 0 ? vb[3] : 230;
    // Always bake publication-grade dark ink onto white paper backing (never inherit dark-mode UI text color).
    const fg = '#172033';
    const mutedInk = '#475569';
    let svgText = String(svgEl?.outerHTML || '');
    if (!/\bxmlns=/.test(svgText)) svgText = svgText.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
    svgText = svgText
      .replace(/currentColor/g, fg)
      .replace(/var\(--panel\s*,\s*#ffffff\)/gi, '#ffffff')
      .replace(/var\(--panel\)/gi, '#ffffff')
      .replace(/var\(--ink-3\s*,\s*#64748b\)/gi, mutedInk)
      .replace(/var\(--ink-3\)/gi, mutedInk);
    // Add crisp white backing rect so Adobe Illustrator & PPT never render transparent black.
    svgText = svgText.replace(/(<svg[^>]*>)/, `$1<rect x="0" y="0" width="${vw}" height="${vh}" fill="#ffffff"/>`);
    return { svgText, vw, vh };
  }
  async function nbCopyPreviewSvg(mode) {
    const svgEl = $('stage')?.querySelector?.('.wb-nb-preview-svg');
    if (!svgEl) return toast('当前没有可复制的 WB 预览图');
    const { svgText, vw, vh } = nbBakePreviewSvgText(svgEl);
    const aspect = vh / vw;
    const widthMm = 110;
    const dpi = 300;
    let pngDataUrl = '';
    try {
      if (document.createElement && typeof Image !== 'undefined' && typeof Blob !== 'undefined' && typeof URL !== 'undefined' && URL.createObjectURL) {
        const pxW = Math.max(64, Math.round(widthMm / 25.4 * dpi));
        const pxH = Math.max(64, Math.round(pxW * aspect));
        const canvas = document.createElement('canvas');
        canvas.width = pxW; canvas.height = pxH;
        const ctx = canvas.getContext?.('2d');
        if (ctx) {
          ctx.fillStyle = '#ffffff';
          ctx.fillRect(0, 0, pxW, pxH);
          const url = URL.createObjectURL(new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' }));
          try {
            const img = new Image();
            await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
            ctx.drawImage(img, 0, 0, pxW, pxH);
            pngDataUrl = canvas.toDataURL('image/png') || '';
          } finally { URL.revokeObjectURL(url); }
        }
      }
    } catch (_) { pngDataUrl = ''; }
    if (mode === 'bitmap' && !pngDataUrl) return toast('当前环境不支持离屏位图复制');
    const res = await call('host.copyToClipboard', { mode: mode === 'vector' ? 'vector' : 'bitmap', svgText, pngBase64: pngDataUrl, dpi, width: vw, height: vh, widthMm, aspect });
    if (res?.copied) {
      toast(mode === 'vector'
        ? '已复制矢量图到剪贴板，可直接 ⌘V 粘贴到 Adobe Illustrator（可编辑）或 PPT'
        : `已复制 ${dpi} DPI 高清位图到剪贴板，可直接 ⌘V 粘贴到 PPT / Word`);
    }
  }
  function nbOpenSvgCtxMenu(clientX, clientY) {
    if (typeof document === 'undefined' || !document.createElement) return false;
    nbCloseCtxMenu();
    nbCtxState = { slotId: '__preview_svg__', bandNumber: null, x: clientX, y: clientY };
    const menu = document.createElement('div');
    menu.id = 'wb-nb-ctx-menu';
    menu.className = 'wb-nb-ctx-menu';
    menu.setAttribute?.('role', 'menu');
    menu.innerHTML = `<button type="button" class="wb-nb-ctx-item" data-nb-svg-copy="vector">复制矢量图到剪贴板（贴 AI / PPT）</button>
      <button type="button" class="wb-nb-ctx-item" data-nb-svg-copy="bitmap">复制高清位图到剪贴板（贴 PPT / Word）</button>`;
    document.body?.appendChild?.(menu);
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const mw = menu.offsetWidth || 260, mh = menu.offsetHeight || 76;
    menu.style.left = `${Math.round(Math.max(8, Math.min(vw - mw - 8, Number(clientX || 0))))}px`;
    menu.style.top = `${Math.round(Math.max(8, Math.min(vh - mh - 8, Number(clientY || 0))))}px`;
    return true;
  }
  function nbCloseImgPicker() {
    if (nbPickerState?.timer) clearTimeout(nbPickerState.timer);
    nbPickerState = null;
    nbPickerReqSeq++;
    if (typeof document === 'undefined') return;
    document.getElementById?.('wb-nb-thumb-preview')?.remove?.();
    document.getElementById?.('wb-nb-img-picker')?.remove?.();
  }
  function nbShowThumbCard(pickerEl, relPath, thumb, label) {
    if (typeof document === 'undefined' || !document.createElement || !pickerEl || !nbPickerState) return;
    document.getElementById?.('wb-nb-thumb-preview')?.remove?.();
    const card = document.createElement('div');
    card.id = 'wb-nb-thumb-preview';
    card.className = 'wb-nb-thumb-preview';
    card.setAttribute?.('data-thumb-path', relPath);
    const dim = thumb.origWidth && thumb.origHeight ? `${thumb.origWidth} × ${thumb.origHeight} px` : `${thumb.width} × ${thumb.height} px`;
    card.innerHTML = `<div class="wb-nb-thumb-imgwrap"><img src="${thumb.dataURL}" alt="${esc(label)}"></div>
      <div class="wb-nb-thumb-meta"><strong class="truncate">${esc(label)}</strong><span>${esc(dim)}</span></div>`;
    document.body?.appendChild?.(card);
    const pr = pickerEl.getBoundingClientRect?.() || { left: 20, right: 260, top: 80, bottom: 240 };
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const cw = card.offsetWidth || 236, ch = card.offsetHeight || 168;
    const left = (pr.right + 8 + cw <= vw - 8)
      ? pr.right + 8
      : Math.max(8, Math.min(vw - cw - 8, pr.left - cw - 8));
    const top = Math.max(8, Math.min(vh - ch - 8, pr.top));
    card.style.left = `${Math.round(left)}px`;
    card.style.top = `${Math.round(top)}px`;
  }
  async function nbPreviewPickerItem(pickerEl, relPath, label) {
    if (!nbPickerState || !relPath) return;
    if (nbPickerState.activePath === relPath && document.getElementById?.('wb-nb-thumb-preview')?.getAttribute?.('data-thumb-path') === relPath) return;
    nbPickerState.activePath = relPath;
    if (nbPickerState.timer) { clearTimeout(nbPickerState.timer); nbPickerState.timer = null; }
    const projectId = state.project?.projectId || '';
    const cacheKey = `${projectId}::${relPath}`;
    const cached = nbThumbCache.get(cacheKey);
    if (cached) {
      nbShowThumbCard(pickerEl, relPath, cached, label);
      return;
    }
    const seq = ++nbPickerReqSeq;
    const activeState = nbPickerState;
    activeState.timer = setTimeout(async () => {
      activeState.timer = null;
      if (nbPickerState !== activeState || seq !== nbPickerReqSeq) return;
      try {
        const out = await request('image.thumbnail', { path: relPath, maxW: 240, maxH: 160 });
        if (nbPickerState !== activeState || seq !== nbPickerReqSeq) return;
        if (out?.dataURL) {
          nbThumbCache.set(cacheKey, out);
          if (nbThumbCache.size > 128) nbThumbCache.delete(nbThumbCache.keys().next().value);
          nbShowThumbCard(pickerEl, relPath, out, label);
        }
      } catch (_) {}
    }, 50);
  }
  function openModeImgPicker(anchorEl) {
    if (typeof document === 'undefined' || !document.createElement) return false;
    if (nbPickerState && nbPickerState.modePick && document.getElementById?.('wb-nb-img-picker')) {
      nbCloseImgPicker();
      return false;
    }
    nbCloseCtxMenu();
    nbCloseImgPicker();
    const curPath = state.image?.path || '';
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const menu = document.createElement('div');
    menu.id = 'wb-nb-img-picker';
    menu.className = 'wb-nb-img-picker';
    menu.setAttribute?.('role', 'menu');
    const itemsHtml = images.length
      ? images.map(f => {
          const base = f.path.split('/').pop();
          const checked = f.path === curPath;
          return `<button type="button" class="wb-nb-picker-item ${checked ? 'is-checked' : ''}" role="menuitem" data-mode-pick-item="${esc(f.path)}" data-nb-pick-label="${esc(base)}"><span class="truncate">${checked ? '✓ ' : ''}${esc(base)}</span></button>`;
        }).join('')
      : '<div class="wb-nb-picker-empty">当前项目暂无图片</div>';
    menu.innerHTML = `<div class="wb-nb-picker-list">${itemsHtml}</div>
      <div class="wb-nb-ctx-sep"></div>
      <button type="button" class="wb-nb-picker-item is-import" role="menuitem" data-mode-pick-import="1">从访达导入新图…</button>`;
    document.body?.appendChild?.(menu);
    const ar = anchorEl?.getBoundingClientRect?.() || { left: 120, top: 120, bottom: 152, width: 140 };
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const mw = menu.offsetWidth || 240, mh = menu.offsetHeight || 220;
    const left = Math.max(8, Math.min(vw - mw - 8, Number(ar.left || 0)));
    const top = (ar.bottom + 4 + mh <= vh - 8) ? ar.bottom + 4 : Math.max(8, Number(ar.top || 0) - mh - 4);
    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;
    nbPickerState = { slotId: null, modePick: true, anchorEl, timer: null, activePath: '' };
    const listBtns = menu.querySelectorAll?.('[data-mode-pick-item]') || [];
    for (const btn of listBtns) {
      const p = btn.dataset.modePickItem, lbl = btn.dataset.nbPickLabel || p.split('/').pop();
      btn.addEventListener?.('mouseenter', () => { void nbPreviewPickerItem(menu, p, lbl); });
      btn.addEventListener?.('focus', () => { void nbPreviewPickerItem(menu, p, lbl); });
    }
    menu.addEventListener?.('mouseleave', () => {
      if (nbPickerState?.timer) { clearTimeout(nbPickerState.timer); nbPickerState.timer = null; }
      if (nbPickerState) nbPickerState.activePath = '';
      nbPickerReqSeq++;
      document.getElementById?.('wb-nb-thumb-preview')?.remove?.();
    });
    return true;
  }
  function snapshotModeImage(mode = state.quant.mode) {
    if (!state.modeImageMap) state.modeImageMap = { wb: null, wound: null, transwell: null, if_ihc: null };
    state.modeImageMap[mode] = state.image ? {
      path: state.image.path || '',
      image: state.image,
      roi: state.roi ? { ...state.roi } : null,
      points: (state.quant.points || []).map(p => ({ ...p })),
      polygonClosed: !!state.quant.polygonClosed,
      transwellMarkers: (state.transwellMarkers || []).map(m => ({ ...m })),
      rotationDeg: Number(state.quant.rotationDeg || 0),
      channel: state.quant.channel || 'gray',
      roiUndoStack: [...(state.quant.roiUndoStack || [])],
      roiRedoStack: [...(state.quant.roiRedoStack || [])],
    } : null;
  }
  function restoreModeImage(mode) {
    state.quant.pointUndo=state.quant.pointRedo=state.quant.hasCount=false;
    const saved = state.modeImageMap?.[mode] || null;
    if (saved && saved.image && state.files.some(f => f.path === saved.path)) {
      state.image = saved.image;
      state.roi = saved.roi ? { ...saved.roi } : null;
      state.quant.points = (saved.points || []).map(p => ({ ...p }));
      state.quant.polygonClosed = !!saved.polygonClosed;
      state.transwellMarkers = (saved.transwellMarkers || []).map(m => ({ ...m }));
      state.quant.rotationDeg = Number(saved.rotationDeg || 0);
      state.quant.channel = saved.channel || 'gray';
      state.quant.roiUndoStack = [...(saved.roiUndoStack || [])];
      state.quant.roiRedoStack = [...(saved.roiRedoStack || [])];
    } else {
      state.image = null;
      state.roi = null;
      state.quant.points = [];
      state.quant.polygonClosed = false;
      state.transwellMarkers = [];
      state.quant.rotationDeg = 0;
      state.quant.roiUndoStack = [];state.quant.roiRedoStack = [];
    }
  }
  function roiSnapshot(){
    const q=state.quant;
    return {woundMethod:q.woundMethod,roi:state.roi?{...state.roi}:null,
      points:(q.points||[]).map(p=>({...p})),polygonClosed:!!q.polygonClosed};
  }
  function pushRoiUndo(){
    const q=state.quant;
    q.roiUndoStack=[...(q.roiUndoStack||[]),roiSnapshot()].slice(-20);
    q.roiRedoStack=[];
  }
  async function editPoint(action,params={}){
    const version=maskKey(),q=state.quant;
    const out=await call('measurement.point',{action,...params,roi:state.roi});
    if(version!==maskKey()||rotationJob||q.mode!=='transwell')return;
    state.transwellMarkers=out.markers;
    q.pointUndo=out.canUndo;q.pointRedo=out.canRedo;
    q.transwellMeta={...q.transwellMeta,...out};
    state.lastMeasurement=null;
    snapshotModeImage();renderWB(false,true);
  }
  async function refreshRegion(){
    const q=state.quant;
    state.lastMeasurement=null;
    snapshotModeImage();renderWB(false,true);
    if(q.mode==='transwell'&&q.transwellSubMode!=='stain_area'){
      if(q.hasCount)await action('quant-auto-count');
      else if(q.transwellMeta)await editPoint('refresh');
    }else if(needsMask()){
      if(q.mode==='transwell')scheduleTranswellStainRefresh(40);
      else scheduleThresholdMaskRefresh(40);
    }
  }
  async function applyRegion(next,history){
    const q=state.quant,version=maskKey();
    let polygon=null;
    if(next.roi)await call('image.roi',next.roi);
    else if(next.polygonClosed)polygon=await call('image.roi',{kind:'polygon',points:next.points.map(p=>[p.x,p.y])});
    if(version!==maskKey()||rotationJob||openingImage)return;
    if(history){
      const src=history==='undo'?'roiUndoStack':'roiRedoStack',dst=history==='undo'?'roiRedoStack':'roiUndoStack';
      q[dst]=[...(q[dst]||[]),roiSnapshot()].slice(-20);
      q[src].pop();
    }else pushRoiUndo();
    const changedTool=q.mode==='wound'&&q.woundMethod!==next.woundMethod;
    if(changedTool){q.woundMethod=next.woundMethod;q.tool=q.woundMethod==='polygon'?'polygon':'rect';}
    state.roi=next.roi;q.points=next.points;q.polygonClosed=next.polygonClosed;
    q.polygonRoiId=polygon?.roi.roiId||null;
    if(changedTool){++maskReqSeq;q.thresholdMask=null;render();}
    await refreshRegion();
  }
  let spatialQueue=Promise.resolve();
  function spatialEdit(fn){
    const epoch=imageEpoch,mode=state.quant.mode;
    const work=spatialQueue.then(()=>{
      if(epoch===imageEpoch&&state.image&&state.scene==='wb'&&state.quant.mode===mode&&mode!=='wb'&&!rotationJob&&!openingImage)return fn();
    });
    spatialQueue=work.catch(showError);
    return work;
  }
  function moveRegion(dx,dy){
    const q=state.quant,{width,height}=imagePreviewGeometry();
    const step=(x,d,limit)=>Math.max(0,Math.min(limit,x+d));
    if(q.mode==='transwell'&&['add-point','del-point'].includes(q.tool)){
      const m=state.transwellMarkers.filter(p=>p.kind==='manual-add').at(-1);
      if(m)return editPoint('move',{pointId:m.id,x:step(m.x,dx,width-1),y:step(m.y,dy,height-1)});
      return;
    }
    const next=roiSnapshot(),r=next.roi,pts=next.points;
    if(r){r.x=step(r.x,dx,width-r.width);r.y=step(r.y,dy,height-r.height);}
    else if(pts.length){
      for(const p of pts){
        dx=Math.max(-p.x,Math.min(dx,width-1-p.x));
        dy=Math.max(-p.y,Math.min(dy,height-1-p.y));
      }
      for(const p of pts){p.x+=dx;p.y+=dy;}
    }
    if(JSON.stringify(next)!==JSON.stringify(roiSnapshot()))return applyRegion(next);
  }
  function nbOpenImgPicker(slotId, anchorEl) {
    if (typeof document === 'undefined' || !document.createElement) return false;
    if (nbPickerState && nbPickerState.slotId === slotId && document.getElementById?.('wb-nb-img-picker')) {
      nbCloseImgPicker();
      return false;
    }
    nbCloseCtxMenu();
    nbCloseImgPicker();
    const hit = nbFindStrip(slotId);
    if (!hit) return false;
    const curPath = hit.strip.path || '';
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const menu = document.createElement('div');
    menu.id = 'wb-nb-img-picker';
    menu.className = 'wb-nb-img-picker';
    menu.setAttribute?.('role', 'menu');
    const itemsHtml = images.length
      ? images.map(f => {
          const base = f.path.split('/').pop();
          const checked = f.path === curPath;
          return `<button type="button" class="wb-nb-picker-item ${checked ? 'is-checked' : ''}" role="menuitem" data-nb-pick-item="${esc(f.path)}" data-nb-pick-slot="${esc(slotId)}" data-nb-pick-label="${esc(base)}"><span class="truncate">${checked ? '✓ ' : ''}${esc(base)}</span></button>`;
        }).join('')
      : '<div class="wb-nb-picker-empty">当前项目暂无图片</div>';
    menu.innerHTML = `<div class="wb-nb-picker-list">${itemsHtml}</div>
      <div class="wb-nb-ctx-sep"></div>
      <button type="button" class="wb-nb-picker-item is-import" role="menuitem" data-nb-pick-import="${esc(slotId)}">从访达导入新图…</button>`;
    document.body?.appendChild?.(menu);
    const ar = anchorEl?.getBoundingClientRect?.() || { left: 100, top: 100, bottom: 130, width: 120 };
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const mw = menu.offsetWidth || 240, mh = menu.offsetHeight || 220;
    const left = Math.max(8, Math.min(vw - mw - 8, Number(ar.left || 0)));
    const top = (ar.bottom + 4 + mh <= vh - 8) ? ar.bottom + 4 : Math.max(8, Number(ar.top || 0) - mh - 4);
    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;
    nbPickerState = { slotId, anchorEl, timer: null, activePath: '' };
    const listBtns = menu.querySelectorAll?.('[data-nb-pick-item]') || [];
    for (const btn of listBtns) {
      const p = btn.dataset.nbPickItem, lbl = btn.dataset.nbPickLabel || p.split('/').pop();
      btn.addEventListener?.('mouseenter', () => { void nbPreviewPickerItem(menu, p, lbl); });
      btn.addEventListener?.('focus', () => { void nbPreviewPickerItem(menu, p, lbl); });
    }
    menu.addEventListener?.('mouseleave', () => {
      if (nbPickerState?.timer) { clearTimeout(nbPickerState.timer); nbPickerState.timer = null; }
      if (nbPickerState) nbPickerState.activePath = '';
      nbPickerReqSeq++;
      document.getElementById?.('wb-nb-thumb-preview')?.remove?.();
    });
    return true;
  }
  function nbCloseCtxMenu() {
    nbCtxState = null;
    if (typeof document === 'undefined') return;
    document.getElementById?.('wb-nb-ctx-menu')?.remove?.();
    document.getElementById?.('wb-nb-ctx-sub')?.remove?.();
  }
  function nbOpenGroupCtxMenu(groupName, clientX, clientY) {
    if (typeof document === 'undefined' || !document.createElement) return false;
    nbCloseCtxMenu();
    const meta = savedWbGroups().find(g => g.name.toLowerCase() === String(groupName || '').trim().toLowerCase());
    const canDel = !!(meta && !meta.builtin);
    nbCtxState = { slotId: '__group__', groupName: String(groupName || ''), x: clientX, y: clientY };
    const menu = document.createElement('div');
    menu.id = 'wb-nb-ctx-menu';
    menu.className = 'wb-nb-ctx-menu';
    menu.setAttribute?.('role', 'menu');
    menu.innerHTML = `<button type="button" class="wb-nb-ctx-item" data-nb-grp-ctx="rename">重命名分组</button>
      <button type="button" class="wb-nb-ctx-item is-danger" data-nb-grp-ctx="delete" ${canDel ? '' : 'disabled'}>删除分组</button>`;
    document.body?.appendChild?.(menu);
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const mw = menu.offsetWidth || 168, mh = menu.offsetHeight || 76;
    menu.style.left = `${Math.round(Math.max(8, Math.min(vw - mw - 8, Number(clientX || 0))))}px`;
    menu.style.top = `${Math.round(Math.max(8, Math.min(vh - mh - 8, Number(clientY || 0))))}px`;
    return true;
  }
  async function nbRenameGroup(oldName, newName) {
    const oldClean = String(oldName || '').trim();
    const newClean = String(newName || '').trim();
    const nb = ensureNotebook();
    nb.renamingGroup = null;
    if (!oldClean || !newClean || newClean === oldClean) { render(); return false; }
    if (newClean.length > 40) { toast('分组名称需为 1–40 个字符'); render(); return false; }
    const dup = groupChoices().some(g => g.toLowerCase() !== oldClean.toLowerCase() && g.toLowerCase() === newClean.toLowerCase());
    if (dup) { toast(`分组「${newClean}」已存在`); render(); return false; }
    const oldLow = oldClean.toLowerCase();
    const saved = savedWbGroups().find(g => g.name.toLowerCase() === oldLow);
    const isBuiltinCtrl = (saved?.builtinKey || (saved?.builtin ? saved.name : '')) === '对照组';
    const prevLaneGroups = [];
    for (const blot of nb.blots) {
      for (const lane of blot.lanes || []) {
        prevLaneGroups.push({ lane, group: lane.group });
      }
    }
    const prevBrush = nb.activeBrushGroup;
    const prevCtrl = nb.controlGroup;
    const prevQuantGroup = state.quant.group;
    const prevGroupList = state.quant.groupList;
    const prevBandGroups = bands().map(b => ({ b, group: b.group }));
    const prevPresets = state.userPresets;
    for (const blot of nb.blots) {
      for (const lane of blot.lanes || []) {
        if (String(lane.group || '').trim().toLowerCase() === oldLow) lane.group = newClean;
      }
    }
    if (String(nb.activeBrushGroup || '').trim().toLowerCase() === oldLow) nb.activeBrushGroup = newClean;
    const curCtrlLow = String(nb.controlGroup || '').trim().toLowerCase();
    if (curCtrlLow === oldLow || (!curCtrlLow && isBuiltinCtrl)) nb.controlGroup = newClean;
    if (String(state.quant.group || '').trim().toLowerCase() === oldLow) state.quant.group = newClean;
    const parts = groupNames();
    if (parts.some(p => p.toLowerCase() === oldLow)) {
      state.quant.groupList = parts.map(p => p.toLowerCase() === oldLow ? newClean : p).join(', ');
    }
    for (const b of bands()) {
      if (String(b.group || '').trim().toLowerCase() === oldLow) b.group = newClean;
    }
    try {
      const out = saved
        ? await request('presets.wb_group', { action: 'rename', oldName: saved.name, newName: newClean })
        : await request('presets.wb_group', { action: 'upsert', name: newClean });
      if (out && Array.isArray(out.wbGroups)) state.userPresets = out;
    } catch (err) {
      for (const item of prevLaneGroups) item.lane.group = item.group;
      nb.activeBrushGroup = prevBrush;
      nb.controlGroup = prevCtrl;
      state.quant.group = prevQuantGroup;
      state.quant.groupList = prevGroupList;
      for (const item of prevBandGroups) item.b.group = item.group;
      state.userPresets = prevPresets;
      toast(err?.message || '重命名分组失败，已恢复原名称');
      render();
      return false;
    }
    nbScheduleSave();
    render();
    return true;
  }
  function nbRenderCtxSubmenu(anchorEl) {
    if (typeof document === 'undefined' || !nbCtxState || !document.createElement) return;
    document.getElementById?.('wb-nb-ctx-sub')?.remove?.();
    const hit = nbFindStrip(nbCtxState.slotId);
    if (!hit?.strip) return;
    const curQm = hit.strip.profile?.quantMethod === 'profile_peak' ? 'profile_peak' : 'uniform_box';
    const sub = document.createElement('div');
    sub.id = 'wb-nb-ctx-sub';
    sub.className = 'wb-nb-ctx-sub';
    sub.setAttribute?.('role', 'menu');
    sub.innerHTML = `<button type="button" class="wb-nb-ctx-item ${curQm === 'uniform_box' ? 'is-checked' : ''}" data-nb-ctx="qmethod|uniform_box">${curQm === 'uniform_box' ? '✓ ' : ''}等宽框逐道（推荐）</button>
      <button type="button" class="wb-nb-ctx-item ${curQm === 'profile_peak' ? 'is-checked' : ''}" data-nb-ctx="qmethod|profile_peak">${curQm === 'profile_peak' ? '✓ ' : ''}波峰切分（旧版）</button>`;
    document.body?.appendChild?.(sub);
    const ar = anchorEl?.getBoundingClientRect?.() || { right: nbCtxState.x + 176, left: nbCtxState.x, top: nbCtxState.y };
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const sw = sub.offsetWidth || 188, sh = sub.offsetHeight || 72;
    const left = (ar.right + sw + 6 <= vw) ? ar.right + 2 : Math.max(8, ar.left - sw - 2);
    const top = Math.max(8, Math.min(vh - sh - 8, ar.top));
    sub.style.left = `${Math.round(left)}px`;
    sub.style.top = `${Math.round(top)}px`;
    anchorEl?.classList?.add('is-open');
  }
  function nbOpenCtxMenu(slotId, bandNumber, clientX, clientY) {
    if (typeof document === 'undefined' || !document.createElement) return false;
    const hit = nbFindStrip(slotId);
    if (!hit?.strip?.profile) return false;
    nbCloseCtxMenu();
    const s = hit.strip;
    const curQm = s.profile.quantMethod === 'profile_peak' ? 'profile_peak' : 'uniform_box';
    const allBands = s.profile.bands || [];
    const hasBoxes = allBands.length > 0;
    const bNum = bandNumber != null ? Number(bandNumber) : null;
    const isMarker = bNum != null && (s.markerBandNumbers || []).map(Number).includes(bNum);
    nbCtxState = { slotId, bandNumber: bNum, x: clientX, y: clientY };
    const menu = document.createElement('div');
    menu.id = 'wb-nb-ctx-menu';
    menu.className = 'wb-nb-ctx-menu';
    menu.setAttribute?.('role', 'menu');
    if (curQm === 'profile_peak') {
      menu.innerHTML = `<button type="button" class="wb-nb-ctx-item" data-nb-ctx="peak-redraw">重画波峰大方框</button>
        ${s.cropRoi ? '<button type="button" class="wb-nb-ctx-item" data-nb-ctx="peak-redraw-full">切到完整原图重框</button>' : ''}
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx="peak-reset-roi" ${s.cropRoi ? '' : 'disabled'}>复位波峰测区为全图</button>
        <div class="wb-nb-ctx-sep"></div>
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx-sub="qmethod"><span>切换测量方式</span><span class="wb-nb-ctx-arrow">▸</span></button>
        <div class="wb-nb-ctx-sep"></div>
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx="reset-zoom">复位缩放 100%</button>`;
    } else {
      const boxItems = bNum != null
        ? `<button type="button" class="wb-nb-ctx-item is-danger" data-nb-ctx="delete-box">删除此框</button>
           <button type="button" class="wb-nb-ctx-item" data-nb-ctx="toggle-marker">${isMarker ? '取消 Marker' : '标为 Marker（忽略）'}</button>
           <div class="wb-nb-ctx-sep"></div>` : '';
      menu.innerHTML = `${boxItems}
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx="clear-boxes" ${hasBoxes ? '' : 'disabled'}>清空全部框</button>
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx="auto-detect">自动找条带</button>
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx-sub="qmethod"><span>切换测量方式</span><span class="wb-nb-ctx-arrow">▸</span></button>
        <div class="wb-nb-ctx-sep"></div>
        <button type="button" class="wb-nb-ctx-item" data-nb-ctx="reset-zoom">复位缩放 100%</button>`;
    }
    document.body?.appendChild?.(menu);
    const vw = (typeof window !== 'undefined' && window.innerWidth) || 1280;
    const vh = (typeof window !== 'undefined' && window.innerHeight) || 800;
    const mw = menu.offsetWidth || 184, mh = menu.offsetHeight || (bNum != null ? 220 : 145);
    const left = Math.max(8, Math.min(vw - mw - 8, Number(clientX || 0)));
    const top = Math.max(8, Math.min(vh - mh - 8, Number(clientY || 0)));
    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;
    return true;
  }
  async function nbDeleteBox(slotId, bandNumber) {
    const hit = nbFindStrip(slotId);
    if (!hit?.strip?.profile?.bands) return;
    nbPushUndo('delete-box');
    nbRememberBoxes(hit.strip);
    const delNum = Number(bandNumber);
    const next = hit.strip.profile.bands.filter(b => Number(b.number) !== delNum).map(b => ({ cx: b.cx, cy: b.cy }));
    hit.strip.markerBandNumbers = (hit.strip.markerBandNumbers || []).map(Number)
      .filter(n => n !== delNum).map(n => (n > delNum ? n - 1 : n));
    if (Number(hit.strip.selectedBoxNum) === delNum) hit.strip.selectedBoxNum = null;
    else if (hit.strip.selectedBoxNum != null && Number(hit.strip.selectedBoxNum) > delNum) {
      hit.strip.selectedBoxNum = Number(hit.strip.selectedBoxNum) - 1;
    }
    const bw = hit.strip.profile.boxW || hit.strip.boxW;
    const bh = hit.strip.profile.boxH || hit.strip.boxH;
    // 0ms optimistic local removal + instant DOM patch BEFORE async RPC.
    nbApplyOptimisticBoxes(slotId, next, bw, bh);
    const patch = next.length === 0
      ? { quantMethod: 'uniform_box', customBoxes: [], boxW: null, boxH: null }
      : { quantMethod: 'uniform_box', boxW: bw, boxH: bh, customBoxes: next };
    await nbUpdateStrip(slotId, patch);
  }
  async function nbClearBoxes(slotId) {
    const hit = nbFindStrip(slotId);
    if (!hit) return;
    nbPushUndo('clear-boxes');
    nbRememberBoxes(hit.strip);
    hit.strip.markerBandNumbers = [];
    hit.strip.firstLaneMarker = false;
    hit.strip.selectedBoxNum = null;
    // 0ms optimistic clear + instant DOM patch BEFORE async RPC.
    nbApplyOptimisticBoxes(slotId, [], null, null);
    await nbUpdateStrip(slotId, { quantMethod: 'uniform_box', customBoxes: [], boxW: null, boxH: null });
  }
  async function nbApplyBoxLayout(dstId, srcId) {
    const dst = nbFindStrip(dstId), src = nbFindStrip(srcId);
    if (!dst?.strip || !src?.strip?.profile?.bands?.length) return false;
    const sp = src.strip.profile;
    const sRoi = nbGetRoi(src.strip), dRoi = nbGetRoi(dst.strip);
    const mapped = sp.bands.map(b => ({
      cx: dRoi.x + ((b.cx - sRoi.x) / Math.max(1, sRoi.width)) * dRoi.width,
      cy: dRoi.y + ((b.cy - sRoi.y) / Math.max(1, sRoi.height)) * dRoi.height,
    }));
    await nbUpdateStrip(dstId, {
      quantMethod: 'uniform_box', boxW: sp.boxW, boxH: sp.boxH,
      bgBandPx: sp.bgBandPx || 8, customBoxes: mapped,
    });
    toast(`已套用「${src.strip.proteinName || src.strip.imageFile}」的 ${mapped.length} 个框`);
    return true;
  }
  function nbUniformBoxOverlayHtml(strip, blot, interactive = true) {
    const p = strip?.profile;
    if (!p || p.quantMethod !== 'uniform_box') return '';
    const roi = nbGetRoi(strip);
    const rx = roi.x, ry = roi.y, rw = Math.max(1, roi.width), rh = Math.max(1, roi.height);
    const sid = esc(strip.slotId);
    const allBands = nbAllStripBands(strip);
    const selNum = strip.selectedBoxNum != null ? Number(strip.selectedBoxNum) : null;
    const handles = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
    const items = allBands.map(b => {
      if (!b.box) return '';
      const bx = Number(b.box.x), by = Number(b.box.y), bw = Number(b.box.width), bh = Number(b.box.height);
      const l = ((bx - rx) / rw * 100).toFixed(2), t = ((by - ry) / rh * 100).toFixed(2);
      const ww = (bw / rw * 100).toFixed(2), hh = (bh / rh * 100).toFixed(2);
      const tag = b.isMarker ? 'M' : `L${b.laneIndex}`;
      const isSel = interactive && selNum === Number(b.number);
      const tip = `${tag} · 净灰度 ${Math.round(b.netIntDen ?? b.netArea ?? 0).toLocaleString('en-US')} · 背景均值 ${Number(b.bgMean ?? 0).toFixed(1)} · 框 ${bw}×${bh} px · 饱和 ${((b.saturatedPct || 0) * 100).toFixed(1)}%`;
      const ur = b.upperRing && b.upperRing.height > 0
        ? `<span class="wb-nb-ubox-ring" data-nb-ring-u="${b.number}" style="left:${((b.upperRing.x - rx) / rw * 100).toFixed(2)}%;top:${((b.upperRing.y - ry) / rh * 100).toFixed(2)}%;width:${(b.upperRing.width / rw * 100).toFixed(2)}%;height:${(b.upperRing.height / rh * 100).toFixed(2)}%"></span>` : '';
      const lr = b.lowerRing && b.lowerRing.height > 0
        ? `<span class="wb-nb-ubox-ring" data-nb-ring-l="${b.number}" style="left:${((b.lowerRing.x - rx) / rw * 100).toFixed(2)}%;top:${((b.lowerRing.y - ry) / rh * 100).toFixed(2)}%;width:${(b.lowerRing.width / rw * 100).toFixed(2)}%;height:${(b.lowerRing.height / rh * 100).toFixed(2)}%"></span>` : '';
      const delBtn = interactive ? `<button type="button" class="wb-nb-ubox-del" data-nb-box-del="${b.number}" data-nb-slot="${sid}" aria-label="删除测量框">×</button>` : '';
      const hHtml = interactive ? handles.map(h => `<span class="wb-nb-ubox-handle" data-nb-box-handle="${h}" data-nb-box-num="${b.number}" data-nb-slot="${sid}"></span>`).join('') : '';
      const dragAttr = interactive ? `data-nb-box-drag="${b.number}" data-nb-slot="${sid}"` : '';
      return `${ur}${lr}<div class="wb-nb-ubox ${b.isMarker ? 'is-marker' : ''} ${b.saturatedWarning ? 'is-saturated' : ''} ${isSel ? 'is-selected' : ''}" ${dragAttr} style="left:${l}%;top:${t}%;width:${ww}%;height:${hh}%" title="${esc(tip)}"><span class="wb-nb-ubox-tag">${tag}</span>${delBtn}${hHtml}</div>`;
    }).join('');
    const ghost = interactive ? `<span class="wb-nb-stamp-ghost-ring" data-nb-ghost-u="${sid}" hidden></span><span class="wb-nb-stamp-ghost-ring" data-nb-ghost-l="${sid}" hidden></span><div class="wb-nb-stamp-ghost" data-nb-stamp-ghost="${sid}" hidden></div><span class="wb-nb-size-pill" data-nb-size-pill="${sid}" hidden></span>` : '';
    const ovAttr = interactive
      ? `data-nb-box-overlay="${sid}" data-rx="${rx}" data-ry="${ry}" data-rw="${rw}" data-rh="${rh}" data-box-w="${p.boxW || ''}" data-box-h="${p.boxH || ''}" data-bg-px="${p.bgBandPx || strip.bgBandPx || 8}"`
      : `data-nb-box-preview="${sid}"`;
    return `<div class="wb-nb-box-overlay" ${ovAttr}>${items}${ghost}</div>`;
  }
  function nbApplyVisualToSlot(slotId) {
    const hit = nbFindStrip(slotId);
    if (!hit || typeof document.querySelectorAll !== 'function') return;
    const st = nbVisualFilterStyle(hit.strip);
    const filt = st ? st.slice(7) : '';
    document.querySelectorAll(`#nb-img-${slotId}, #nb-drawer-img-${slotId}`).forEach(img => { img.style.filter = filt; });
  }
  function nbResultsInnerHtml(nb, blot, res) {
    const mergeBar = nb.blots.length > 1 ? `<div class="wb-nb-merge-bar"><span>合并重复胶（各胶各自归 1 后汇总）：</span>${nb.blots.map(b =>
      `<label style="display:inline-flex;align-items:center;gap:4px"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-nb-merge="${esc(b.id)}" ${nb.mergeBlotIds.includes(b.id) ? 'checked' : ''}>${esc(b.name)}</label>`).join('')}</div>` : '';
    const targetTabs = res.targetNames.length > 1 ? `<div class="wb-nb-target-tabs">${res.targetNames.map(tn =>
      `<button type="button" class="wb-nb-blot-tab ${tn === res.activeTarget ? 'is-active' : ''}" data-nb-target-tab="${esc(tn)}">${esc(tn)}</button>`).join('')}</div>` : '';
    const resRowsHtml = res.rows.map(r => `<tr class="${r.excluded ? 'is-excluded' : ''}">
      ${nb.blots.length > 1 ? `<td>${esc(r.blotId)}</td>` : ''}<td class="num">L${r.laneIndex}</td><td>${esc(r.group)}</td>
      <td class="num">${Math.round(r.targetValue).toLocaleString('en-US')}${r.saturatedWarning ? ` <span class="wb-nb-sat-badge">过曝</span>` : ''}</td>${res.hasDenom ? `<td class="num">${Math.round(r.internalValue).toLocaleString('en-US')}</td><td class="num">${Number(r.rawRatio).toFixed(3)}</td>` : ''}
      <td class="num"><strong>${res.hasDenom && res.useFold && res.ok ? `${Number(r.normalizedValue).toFixed(2)}×` : (res.hasDenom ? Number(r.rawRatio).toFixed(3) : Math.round(r.targetValue).toLocaleString('en-US'))}</strong></td></tr>`).join('');
    return `<div class="wb-nb-sec-hd"><h3 class="wb-nb-sec-title"><span class="wb-nb-sec-step">3</span>实时结果速览（0 延迟自动重算，无需手动写入）</h3>
      ${res.hasDenom ? `<div class="pux-sync-tabs" style="margin:0"><button type="button" class="pux-sync-tab ${nb.normMode !== 'ratio' ? 'is-active' : ''}" data-nb-norm="fold_change_per_blot">对照组均值归 1（推荐）</button><button type="button" class="pux-sync-tab ${nb.normMode === 'ratio' ? 'is-active' : ''}" data-nb-norm="ratio">纯比值（目的 ÷ 内参）</button></div>` : ''}</div>
      ${mergeBar}${targetTabs}
      ${res.hasDenom && nb.normMode !== 'ratio' && res.controlGroups.length > 1 ? `<div class="wb-nb-merge-bar"><span>归 1 基准对照组：</span><select class="work-select" id="nb-control-group" data-nb-control="1">${options(res.controlGroups, res.controlGroup)}</select></div>` : ''}
      ${res.error ? `<div class="error-line" style="margin-bottom:8px">${esc(res.error)}</div>` : ''}
      ${res.warnings.length ? `<div class="wb-nb-mismatch-banner" style="margin-bottom:8px">${esc(res.warnings[0])}</div>` : ''}
      <div class="wb-nb-results-grid">
        <div class="work-table-wrap"><table class="wb-pair-table"><thead><tr>${nb.blots.length > 1 ? '<th>胶块</th>' : ''}<th class="num">泳道</th><th>分组</th><th class="num">目的净灰度</th>${res.hasDenom ? '<th class="num">分母净灰度</th><th class="num">比值</th>' : ''}<th class="num">${res.hasDenom && res.useFold ? '相对表达量' : (res.hasDenom ? '比值' : '原始净灰度')}</th></tr></thead>
          <tbody>${resRowsHtml || `<tr><td colspan="${nb.blots.length > 1 ? 7 : 6}">尚未载入目的蛋白条带图</td></tr>`}</tbody></table></div>
        <div class="wb-nb-preview-box">${nbPreviewSvg(res)}</div>
      </div>
      <div class="wb-nb-cta-bar">
        <span class="work-muted" style="font-size:11.5px">${res.ok ? `共 ${res.rows.filter(r => !r.excluded).length} 个有效泳道 · ${esc(res.unit)} · NumPy ${esc(res.engineProvenance?.versions.numpy)}` : '放入条带图后即可一键导出或送进 Prism'}</span>
        <div class="wb-nb-cta-actions">
          <button type="button" class="btn" id="nb-copy-tsv" data-action="nb-copy-tsv" ${res.ok ? '' : 'disabled'}>复制完整数据（贴进 Excel）</button>
          ${(() => { const na = nbNextActionState(res, nb); return `${(na.kind === 'update' || na.kind === 'navigate') ? '<button type="button" class="btn ps5-save-new-btn" id="nb-send-prism-new" data-action="nb-send-prism-new">另存为新表</button>' : ''}<button type="button" class="btn" id="nb-send-prism" data-action="nb-send-prism" ${na.disabled || nb.sendingToPrism ? 'disabled' : ''}>${nb.sendingToPrism ? '正在送达 Prism…' : na.topLabel}</button>`; })()}
        </div>
      </div>`;
  }
  function nbPatchResults() {
    if (state.scene !== 'wb' || state.quant.mode !== 'wb' || state.quant.wbLayout === 'legacy') return false;
    const sec = $('nb-results-section');
    if (!sec || !('innerHTML' in sec)) return false;
    const nb = ensureNotebook(), blot = nbActiveBlot(), res = nbComputeResults();
    sec.innerHTML = nbResultsInnerHtml(nb, blot, res);
    const st = $('nb-status');
    if (st) { st.textContent = nbFormatTopStatus(res, nb); st.className = `wb-nb-status is-${res.statusTone}`; }
    const na = nbNextActionState(res, nb);
    const topBtn = $('nb-send-prism-top');
    if (topBtn) {
      topBtn.disabled = na.disabled || !!nb.sendingToPrism;
      topBtn.textContent = nb.sendingToPrism ? '正在送达 Prism…' : na.topLabel;
    }
    const footNext = $('btn-step-next');
    if (footNext && state.project && state.scene === 'wb') {
      footNext.textContent = na.footerLabel;
    }
    updateShell();
    return true;
  }
  function nbPatchStripCard(slotId) {
    if (state.scene !== 'wb' || state.quant.mode !== 'wb' || state.quant.wbLayout === 'legacy') return false;
    if (nbBoxDrag?.slotId === slotId || nbRightPan?.vp?.dataset?.nbCardViewport === slotId) return true;
    const oldEl = $('stage')?.querySelector?.(`[data-nb-strip="${slotId}"]`);
    if (!oldEl || typeof oldEl.replaceWith !== 'function' || typeof document.createElement !== 'function') return false;
    const nb = ensureNotebook(), blot = nbActiveBlot();
    const strip = blot.strips.find(s => s.slotId === slotId);
    if (!strip) return false;
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const res = nbComputeResults();
    const loadedStrips = blot.strips.filter(s => s.path && s.profile);
    const oldCardImg = oldEl.querySelector?.(`#nb-img-${slotId}`);
    const oldDrawerImg = oldEl.querySelector?.(`#nb-drawer-img-${slotId}`);
    const tmp = document.createElement('div');
    tmp.innerHTML = nbStripCardHtml(blot, strip, images, res, loadedStrips);
    const nextEl = tmp.firstElementChild || tmp.firstChild;
    if (!nextEl) return false;
    // Reuse unchanged <img> DOM elements to eliminate async decode flicker & scroll collapse.
    const expectedCardSrc = nbCardImgSrc(strip);
    const nextCardImg = nextEl.querySelector?.(`#nb-img-${slotId}`);
    const nextCardSrc = nextCardImg?.getAttribute?.('src') || expectedCardSrc;
    if (oldCardImg && nextCardImg && nextCardSrc && oldCardImg.getAttribute?.('src') === nextCardSrc) {
      oldCardImg.style.cssText = nextCardImg.style.cssText;
      nextCardImg.replaceWith(oldCardImg);
    }
    const nextDrawerImg = nextEl.querySelector?.(`#nb-drawer-img-${slotId}`);
    const nextDrawerSrc = nextDrawerImg?.getAttribute?.('src') || strip.previewDataURL;
    if (oldDrawerImg && nextDrawerImg && nextDrawerSrc && oldDrawerImg.getAttribute?.('src') === nextDrawerSrc) {
      oldDrawerImg.style.cssText = nextDrawerImg.style.cssText;
      nextDrawerImg.replaceWith(oldDrawerImg);
    }
    const oldCardVp = oldEl.querySelector?.(`[data-nb-card-viewport="${slotId}"]`);
    const savedCardSL = oldCardVp ? Number(oldCardVp.scrollLeft || 0) : 0;
    const savedCardST = oldCardVp ? Number(oldCardVp.scrollTop || 0) : 0;
    const oldRoiVp = oldEl.querySelector?.(`[data-roi-viewport="${slotId}"]`);
    const savedRoiSL = oldRoiVp ? Number(oldRoiVp.scrollLeft || 0) : 0;
    const savedRoiST = oldRoiVp ? Number(oldRoiVp.scrollTop || 0) : 0;
    oldEl.replaceWith(nextEl);
    const toggles = document.querySelectorAll?.('[data-auto-crop-toggle]') || [];
    Array.from(toggles).forEach((el, i) => { el.id = i ? 'nb-auto-crop-toggle-' + i : 'nb-auto-crop-toggle'; });
    const newCardVp = nextEl.querySelector?.(`[data-nb-card-viewport="${slotId}"]`);
    if (newCardVp && oldCardVp && oldCardVp.dataset.focusX === newCardVp.dataset.focusX &&
        oldCardVp.dataset.focusY === newCardVp.dataset.focusY && oldCardVp.dataset.baseW === newCardVp.dataset.baseW) {
      newCardVp.scrollLeft = savedCardSL;
      newCardVp.scrollTop = savedCardST;
      newCardVp.dataset.positioned = '1';
    }
    const newRoiVp = nextEl.querySelector?.(`[data-roi-viewport="${slotId}"]`);
    if (newRoiVp && (savedRoiSL || savedRoiST)) { newRoiVp.scrollLeft = savedRoiSL; newRoiVp.scrollTop = savedRoiST; }
    nbAlignBubblesToImage();
    return true;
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
    const renameInput = `<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input wb-nb-rename-input" id="nb-rename-input" data-nb-rename="${slotId}" value="${esc(strip.proteinName)}">`;
    const fileOpts = `<option value="">从项目选择条带图…</option>${images.map(f => `<option value="${esc(f.path)}">${esc(f.path.split('/').pop())}</option>`).join('')}`;
    if (!loaded) {
      return `<div class="wb-nb-strip ${isInternal ? 'is-internal' : 'is-target'}" data-nb-strip="${slotId}">
        <div class="wb-nb-strip-hd"><div class="wb-nb-strip-meta"><span class="wb-nb-role-tag">${roleTag}</span></div></div>
        <div class="wb-nb-dropzone" data-nb-dropzone="${slotId}">
          <div>拖入、点击导入或从项目选择【${isInternal ? '内参' : '目的蛋白'}】条带图${isInternal ? '（如 GAPDH / β-Actin，可选）' : '（如 CD146）'}</div>
          <div class="wb-nb-dropzone-row">
            <button type="button" class="btn btn-sm wb-nb-pick-trigger" data-nb-open-picker="${slotId}" aria-label="选择${isInternal ? '内参' : '目的蛋白'}条带图">从项目选择条带图 ▾</button>
            <button type="button" class="btn btn-sm" data-nb-import="${slotId}">从本机导入图片…</button>
          </div>
        </div></div>`;
    }
    const qMethod = strip.profile?.quantMethod === 'profile_peak' ? 'profile_peak' : 'uniform_box';
    const allBands = nbAllStripBands(strip);
    const { x0: roiX, w: roiW } = nbStripImgXSpan(strip);
    const bubbles = allBands.map(b => {
      const rel = qMethod === 'uniform_box' && b.box
        ? (b.box.x + b.box.width / 2 - roiX) / (roiW + 1)
        : ((b.left + b.right) / 2 - roiX) / roiW;
      const pct = Math.max(0, Math.min(100, rel * 100));
      if (b.isMarker) {
        return `<span class="wb-nb-bubble is-marker" data-nb-bubble-marker="${b.number}" data-nb-rel="${rel.toFixed(4)}" style="left:${pct.toFixed(2)}%" title="Marker（已忽略，不编号不参与计算）">M</span>`;
      }
      const excl = laneMap.get(Number(b.laneIndex))?.included === false;
      return `<span class="wb-nb-bubble ${excl ? 'is-excluded' : ''}" data-nb-bubble-lane="${b.laneIndex}" data-nb-rel="${rel.toFixed(4)}" style="left:${pct.toFixed(2)}%">${b.laneIndex}</span>`;
    }).join('');
    const valsHtml = allBands.map(b => {
      if (b.isMarker) {
        return `<div class="wb-nb-val-chip is-marker" data-nb-band-chip="${b.number}"><button type="button" class="wb-nb-marker-pill-inline" data-nb-marker="${slotId}|${b.number}" title="点击或右键取消 Marker 标记，重新纳入编号与计算">Marker ×</button></div>`;
      }
      const excl = laneMap.get(Number(b.laneIndex))?.included === false;
      const pr = rowByLane.get(Number(b.laneIndex));
      const rawNet = Math.round(Number(b.netIntDen ?? b.netArea ?? 0)).toLocaleString('en-US');
      const ratioPill = (!isInternal && pr && dStrip && res.ok)
        ? `<span class="wb-nb-val-ratio">÷ 内参 ${Number(pr.rawRatio).toFixed(2)}${res.useFold ? ` · 归1 ${Number(pr.normalizedValue).toFixed(2)}×` : ''}</span>` : '';
      const satBadge = b.saturatedWarning
        ? `<span class="wb-nb-sat-badge">⚠️ 过曝 ${(Number(b.saturatedPct || 0) * 100).toFixed(1)}%</span>` : '';
      return `<div class="wb-nb-val-chip ${excl ? 'is-excluded' : ''} ${ratioPill ? 'is-fc' : ''}" data-nb-band-chip="${b.number}" title="右键条带或在「更多精修」中可标为 Marker">
        <span>L${b.laneIndex}</span><span class="wb-nb-val-k">净灰度</span><strong>${esc(rawNet)}</strong>${ratioPill}${satBadge}</div>`;
    }).join('');
    const denomSelect = !isInternal ? `<select class="work-select" data-nb-denom="${slotId}" aria-label="选择分母条带" style="height:26px;font-size:11.5px">
      <option value="auto" ${strip.denominatorSlotId === 'auto' ? 'selected' : ''}>分母：默认内参</option>
      ${denomCandidates.filter(c => c.slotId !== strip.slotId).map(c => `<option value="${esc(c.slotId)}" ${strip.denominatorSlotId === c.slotId ? 'selected' : ''}>分母：${esc(c.proteinName || c.imageFile)}</option>`).join('')}
      <option value="none" ${strip.denominatorSlotId === 'none' ? 'selected' : ''}>不归一化（仅看灰度）</option></select>` : '';
    const quickChips = isInternal ? `<button type="button" class="btn btn-xs wb-nb-prot-pop-btn" id="nb-prot-pop-${slotId}" data-nb-prot-pop="${slotId}" aria-haspopup="menu" aria-expanded="false" title="快捷填入常用内参蛋白名">常用蛋白 ▾</button>` : '';
    const cropBadge = strip.cropRoi ? `<span class="wb-nb-crop-badge">${esc(strip.autoCropped ? (NB_BOX_LABELS[strip.boxKind] || '自动聚焦') : '已框选')}</span>` : '';
    const bitBadge = (strip.profile?.bitDepth || strip.bitDepth) === 16 ? '<span class="pill p-info">16-bit</span>' : '';
    const markerCnt = allBands.length - tBands.length;
    const markerBadge = markerCnt > 0 ? `<span class="pill p-neutral">忽略 ${markerCnt} Marker</span>` : '';
    const satCnt = Number(strip.profile?.saturatedBandCount || 0);
    const satStripBadge = satCnt > 0 ? `<span class="wb-nb-sat-badge" title="${esc(allBands.filter(b=>b.saturatedWarning).map(b=>`#${b.number} 饱和 ${(b.saturatedPct*100).toFixed(1)}%`).join(' · '))}">⚠ ${satCnt} 道过曝</span>` : '';
    const laneGoal = Math.max(1, blot.lanes.length || tBands.length || 6);
    const activeDrawerTab = ['geom', 'bg', 'visual', 'crop'].includes(strip.drawerTab) ? strip.drawerTab : 'geom';
    const markerPills = allBands.map(b =>
      `<button type="button" class="wb-nb-marker-pill ${b.isMarker ? 'is-active' : ''}" data-nb-marker="${slotId}|${b.number}">${b.isMarker ? `M (#${b.number})` : `L${b.laneIndex}`}</button>`
    ).join('');
    const rotationTools = `<span class="wb-inline-angle" role="group" aria-label="旋转角度">
      <button type="button" data-nb-rot="${slotId}|-0.5" title="逆时针 0.5°">−</button>
      <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" step="0.1" min="-360" max="360" data-nb-rot-input="${slotId}" aria-label="旋转角度（度）" value="${Number(strip.rotationDeg || 0)}"><span>°</span>
      <button type="button" data-nb-rot="${slotId}|0.5" title="顺时针 0.5°">+</button>
      <button type="button" data-nb-auto-straighten="${slotId}" title="一键自动拉直，低置信度保留原角度">自动摆正</button>
      <button type="button" data-nb-rot="${slotId}|0" title="角度归零">归零</button>
    </span>`;
    const visB = Number(strip.visualBrightness ?? 1.0), visC = Number(strip.visualContrast ?? 1.0), visInv = !!strip.visualInvert;
    const visFilter = nbVisualFilterStyle(strip);
    const rbRadius = Math.max(0, Math.min(500, Number(strip.profile?.rollingBallRadius ?? strip.rollingBallRadius ?? 0)));
    const rbOn = rbRadius > 0;
    const rbBadge = rbOn ? `<span class="wb-nb-rb-badge">Rolling Ball ${Math.round(rbRadius)}px</span>` : '';
    const modeSeg = `<span class="wb-nb-qmethod-seg" role="group" aria-label="定量方法">
      <button type="button" class="${qMethod === 'uniform_box' ? 'is-active' : ''}" data-nb-qmethod="${slotId}|uniform_box">等宽框（推荐）</button>
      <button type="button" class="${qMethod === 'profile_peak' ? 'is-active' : ''}" data-nb-qmethod="${slotId}|profile_peak">波峰切分</button>
    </span>`;
    const visualBar = `<div class="wb-nb-visual-bar">
      <label>亮度 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="range" min="0.5" max="2.5" step="0.05" data-nb-visual="${slotId}|brightness" value="${visB.toFixed(2)}"><span id="nb-vb-${slotId}">${visB.toFixed(2)}</span></label>
      <label>对比度 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="range" min="0.5" max="3.0" step="0.05" data-nb-visual="${slotId}|contrast" value="${visC.toFixed(2)}"><span id="nb-vc-${slotId}">${visC.toFixed(2)}</span></label>
      <label class="wb-nb-invert-toggle"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-nb-visual-invert="${slotId}" ${visInv ? 'checked' : ''}><span>反相显示 (Invert LUT)</span></label>
      <button type="button" class="btn btn-xs" data-nb-reset-visual="${slotId}">重置视图</button>
      <span class="wb-nb-visual-hint">仅视觉增强，定量始终读取原始像素</span>
    </div>`;
    const drawerBody = activeDrawerTab === 'crop'
      ? `${visualBar}${nbRoiEditorHtml(strip)}<div class="wb-nb-drawer-bar" style="justify-content:flex-end"><button type="button" class="btn btn-primary btn-xs" data-nb-drawer-tab="${slotId}|geom">完成框选，返回几何与泳道 →</button></div>`
      : activeDrawerTab === 'bg'
      ? `<div class="wb-nb-drawer-bar wb-nb-rb-bar" data-nb-rb-bar="${slotId}">
          <label class="work-muted" style="font-size:11.5px">扣背景 <select class="work-select" data-nb-rb-mode="${slotId}">
            <option value="ring" ${!rbOn ? 'selected' : ''}>上下环带（默认）</option>
            <option value="rolling" ${rbOn ? 'selected' : ''}>滚动球 Rolling Ball (ImageJ)</option>
          </select></label>
          ${rbOn
            ? `<label class="work-muted" style="font-size:11.5px">半径 px <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" min="1" max="500" step="5" style="width:60px;height:24px" data-nb-rb-radius="${slotId}" value="${esc(Math.round(rbRadius))}"></label>
               <span class="wb-nb-rb-presets">${[20, 50, 100].map(r => `<button type="button" class="btn btn-xs ${Math.round(rbRadius) === r ? 'is-active' : ''}" data-nb-rb-preset="${slotId}|${r}">${r}px</button>`).join('')}</span>`
            : (qMethod === 'uniform_box'
              ? `<label class="work-muted" style="font-size:11.5px">背景环 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" min="1" max="64" style="width:48px;height:24px" data-nb-box-opt="${slotId}|bgBandPx" value="${esc(strip.profile?.bgBandPx || strip.bgBandPx || 8)}"></label>
                 <label class="work-muted" style="font-size:11.5px">背景法 <select class="work-select" data-nb-box-opt="${slotId}|bgMethod"><option value="ring_mean" ${(strip.profile?.bgMethod || strip.bgMethod) !== 'ring_median' ? 'selected' : ''}>环带均值（ImageJ）</option><option value="ring_median" ${(strip.profile?.bgMethod || strip.bgMethod) === 'ring_median' ? 'selected' : ''}>环带中位数</option></select></label>`
              : `<label class="work-muted" style="font-size:11.5px">基线 <select class="work-select" data-nb-opt="${slotId}|baseline"><option value="local" ${strip.baseline === 'local' ? 'selected' : ''}>局部基线</option><option value="global_min" ${strip.baseline === 'global_min' ? 'selected' : ''}>全局最低</option><option value="none" ${strip.baseline === 'none' ? 'selected' : ''}>不扣基线</option></select></label>`)}
        </div>
        <div class="wb-nb-drawer-bar">
          <label class="work-muted" style="font-size:11.5px">条带极性 <select class="work-select" data-nb-opt="${slotId}|polarity"><option value="dark_bands" ${strip.polarity === 'dark_bands' ? 'selected' : ''}>深色条带（白底）</option><option value="bright_bands" ${strip.polarity === 'bright_bands' ? 'selected' : ''}>浅色条带（黑底）</option></select></label>
          <label class="work-muted" style="font-size:11.5px">灵敏度 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" min="0" max="1" step="0.05" style="width:62px;height:24px" data-nb-opt="${slotId}|sensitivity" value="${esc(strip.sensitivity)}"></label>
          <span class="work-muted" style="font-size:11px;margin-left:auto">${rbOn ? 'ImageJ1 BackgroundSubtracter 实时扣底' : '背景不均/梯度条带可切 Rolling Ball'}</span>
        </div>`
      : activeDrawerTab === 'visual'
      ? `${visualBar}
        <div class="wb-nb-marker-bar"><span>点此忽略蛋白 Marker（其余自动从 L1 顺排）：</span>${markerPills}</div>`
      : `<div class="wb-nb-drawer-bar">
          ${cropBadge}${bitBadge}${rbBadge}${markerBadge}${quickChips}
          <button type="button" class="btn btn-xs" data-nb-edit-name="${slotId}">改名</button>
          ${modeSeg}
          <button type="button" class="btn btn-xs" data-nb-auto-crop="${slotId}">自动定位</button>
        </div>
        <div class="wb-nb-drawer-bar">
          ${qMethod === 'uniform_box'
            ? `<label class="work-muted" style="font-size:11.5px">框宽 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" min="6" max="400" style="width:52px;height:24px" data-nb-box-opt="${slotId}|boxW" value="${esc(strip.profile?.boxW || strip.boxW || '')}"></label>
               <label class="work-muted" style="font-size:11.5px">框高 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" type="number" min="6" max="300" style="width:52px;height:24px" data-nb-box-opt="${slotId}|boxH" value="${esc(strip.profile?.boxH || strip.boxH || '')}"></label>
               <label style="display:inline-flex;align-items:center;gap:4px;font-size:11.5px;cursor:pointer"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-nb-first-marker="${slotId}" ${strip.firstLaneMarker ? 'checked' : ''}>首道=Marker</label>`
            : `<label class="work-muted" style="font-size:11.5px">基线 <select class="work-select" data-nb-opt="${slotId}|baseline"><option value="local" ${strip.baseline === 'local' ? 'selected' : ''}>局部基线</option><option value="global_min" ${strip.baseline === 'global_min' ? 'selected' : ''}>全局最低</option><option value="none" ${strip.baseline === 'none' ? 'selected' : ''}>不扣基线</option></select></label>`}
          <span class="wb-lane-tools">
            <button type="button" class="btn btn-xs" data-nb-lane-shift="${slotId}|-1">泳道 −1</button>
            <button type="button" class="btn btn-xs" data-nb-lane-shift="${slotId}|1">泳道 +1</button>
          </span>
          <button type="button" class="btn btn-xs wb-nb-pick-trigger" data-nb-open-picker="${slotId}" style="margin-left:auto">更换图片 ▾</button>
          <button type="button" class="btn btn-xs" data-nb-toggle-drawer="${slotId}">收起</button>
        </div>`;
    const autoCropOn = state.userPresets?.wbAutoCrop !== false;
    const firstDrawer = blot.strips.find(s => s.expanded && s.path);
    const drawer = strip.expanded ? `<div class="wb-nb-drawer is-compact-tabs" id="nb-drawer-${slotId}">
      <div class="wb-nb-drawer-toprow">
        <div class="wb-nb-drawer-tabs" role="tablist" aria-label="微调工具切换">
          <button type="button" role="tab" aria-selected="${activeDrawerTab === 'geom' ? 'true' : 'false'}" class="wb-nb-drawer-tab ${activeDrawerTab === 'geom' ? 'is-active' : ''}" data-nb-drawer-tab="${slotId}|geom">几何与泳道</button>
          <button type="button" role="tab" aria-selected="${activeDrawerTab === 'bg' ? 'true' : 'false'}" class="wb-nb-drawer-tab ${activeDrawerTab === 'bg' ? 'is-active' : ''}" data-nb-drawer-tab="${slotId}|bg">扣背景与极性${rbOn ? ' •' : ''}</button>
          <button type="button" role="tab" aria-selected="${activeDrawerTab === 'visual' ? 'true' : 'false'}" class="wb-nb-drawer-tab ${activeDrawerTab === 'visual' ? 'is-active' : ''}" data-nb-drawer-tab="${slotId}|visual">预览与Marker${visInv || markerCnt > 0 ? ' •' : ''}</button>
        </div>
        <div class="wb-nb-drawer-top-right">
          <button type="button" class="btn btn-xs ${activeDrawerTab === 'crop' ? 'is-active' : ''}" data-nb-drawer-tab="${slotId}|crop">重框原图</button>
          <label class="wb-nb-autocrop-toggle" title="开启后导入 4:3 大图会自动聚焦膜区；关闭则保留完整原图由你手动框选"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-auto-crop-toggle id="nb-auto-crop-toggle${firstDrawer === strip ? '' : '-' + slotId}" ${autoCropOn ? 'checked' : ''}><span>自动框选</span></label>
        </div>
      </div>
      ${drawerBody}
    </div>` : '';
    const cardBoxOverlay = qMethod === 'uniform_box' ? nbUniformBoxOverlayHtml(strip, blot, true) : '';
    const cZoom = Math.max(1, Math.min(6, Number(strip.cardZoom || 1)));
    const isPeakDrawing = qMethod === 'profile_peak' && !!strip.peakDrawMode;
    const cardHintText = qMethod === 'uniform_box'
      ? (allBands.length === 0 ? '左键拉第 1 框定大小 · 右键拖画布 · 右键菜单可自动找条带/切换测量方式' : `单击加框 · Option 拖整排 · 拖角改大小 · 右键拖画布/右键菜单`)
      : (isPeakDrawing
          ? '按住左键在条带上直接拉出一个大方框（框住要测的一排条带），松手即生成波峰曲线与分割线'
          : '拖绿色框边角调测区 · 点空白加分割线 · 拖线微调 · 右键拖画布/重画大方框');
    const hdrZoomGroup = `<span class="wb-nb-hd-zoom" role="group" aria-label="条带缩放">
      <button type="button" class="btn btn-xs" data-nb-card-zoom="${slotId}|out" title="缩小条带">−</button>
      <button type="button" class="btn btn-xs wb-nb-zoom-reset" data-nb-card-zoom="${slotId}|reset" data-nb-card-zoom-label="${slotId}" title="点击复位为 100% 适应">${Math.round(cZoom * 100)}%</button>
      <button type="button" class="btn btn-xs" data-nb-card-zoom="${slotId}|in" title="放大条带">+</button>
    </span><span class="wb-nb-help-tip" tabindex="0" title="${esc(cardHintText)}" aria-label="${esc(cardHintText)}">?</span>`;
    const cardTools = isPeakDrawing ? `<div class="wb-nb-card-tools is-peak-draw">
      <span class="wb-nb-card-hint" data-nb-card-hint="${slotId}">${cardHintText}</span>
    </div>` : '';
    const zeroBoxNote = qMethod === 'uniform_box' && allBands.length === 0
      ? `<div class="wb-nb-empty-box-note"><span>当前 0 框 · 在上方图片第 1 条带上按住左键拉出第 1 个框（或右键选择「自动找条带」/「切换测量方式」）。</span></div>`
      : (isPeakDrawing ? `<div class="wb-nb-empty-box-note"><span>请先在上方条带上拉出波峰测区大方框（松手后立即更新本条带的波峰数值与曲线）。</span></div>` : '');
    const roiInfo = nbCardDisplayRoi(strip);
    const focus = nbFullBox(strip) ? strip.cropRoi : null;
    const fit = focus || roiInfo;
    const roiAspect = fit.width / Math.max(1, fit.height);
    const maxCardH = strip.expanded
      ? (qMethod === 'profile_peak' ? 240 : 196)
      : (qMethod === 'profile_peak' ? 160 : (roiAspect >= 4.5 ? 88 : 138));
    const minCardH = qMethod === 'profile_peak' ? 84 : 56;
    const cardScale = Math.min(820 / Math.max(1, fit.width), maxCardH / Math.max(1, fit.height));
    const cardDispW = Math.max(160, Math.round(roiInfo.width * cardScale));
    const cardDispH = Math.max(minCardH, Math.round(roiInfo.height * cardScale));
    const cardWorldW = Math.max(1, Math.round(cardDispW * cZoom));
    const cardWorldH = Math.max(1, Math.round(cardDispH * cZoom));
    const bandStrip = `<div class="wb-nb-band-strip"><div class="wb-nb-bubble-layer">${bubbles}</div></div>`;
    const cardInnerHtml = qMethod === 'uniform_box'
      ? `<div class="wb-nb-strip-img-stage" data-nb-img-stage="${slotId}">
          <img id="nb-img-${slotId}" draggable="false" src="${nbCardImgSrc(strip)}" style="${visFilter}" alt="${esc(strip.proteinName || strip.imageFile)}">${cardBoxOverlay}
        </div>${bubbles ? bandStrip : ''}`
      : `<div class="wb-nb-strip-stage is-in-viewport ${strip.cropRoi && !isPeakDrawing ? '' : 'is-tight'}" data-nb-img-stage="${slotId}" style="position:relative">
          <img id="nb-img-${slotId}" draggable="false" src="${nbCardImgSrc(strip)}" style="${visFilter}" alt="${esc(strip.proteinName || strip.imageFile)}">${isPeakDrawing ? '' : nbStripOverlayHtml(strip)}${nbPeakRoiBoxHtml(strip)}
        </div>${isPeakDrawing ? '' : bandStrip}`;
    const detail = [strip.imageFile, `${tBands.length} 道`, strip.cropRoi ? (NB_BOX_LABELS[strip.boxKind] || '已框选') : '全图',
      qMethod === 'uniform_box' ? (allBands.length ? `等宽框 ${strip.profile.boxW}×${strip.profile.boxH} px` : '0 框') : '波峰切分',
      `${strip.bitDepth || 8}-bit`, '点名称换图，更多精修可改名', '按住 Option 拖动整排框'].join(' · ');
    const cardCanvasHtml = `<div class="wb-nb-card-viewport ${qMethod === 'profile_peak' ? 'is-peak-viewport' : ''} ${spaceHeld ? 'is-space-pan' : ''}" ${focus ? `data-focus-x="${(focus.x+focus.width/2)/roiInfo.width}" data-focus-y="${(focus.y+focus.height/2)/roiInfo.height}"` : ''} data-nb-card-viewport="${slotId}" data-nb-canvas="${slotId}" data-base-w="${cardDispW}" data-base-h="${cardDispH}">
        <div class="wb-nb-card-world" data-nb-card-world="${slotId}" data-base-w="${cardDispW}" data-base-h="${cardDispH}" style="width:${cardWorldW}px;height:${cardWorldH}px">${cardInnerHtml}</div>
      </div>${(qMethod === 'profile_peak' && !isPeakDrawing) ? `<div class="wb-nb-peak-inline-curve"><div class="wb-nb-split-toolbar"><span class="wb-nb-split-hint">点主图或曲线空白处加线 · 拖线微调 · 顶部×/右键/双击/Delete 删线 · 右键主图重画大方框</span><div class="wb-nb-split-actions"><button type="button" class="btn btn-xs" data-nb-equal-split="${slotId}|${laneGoal}">一键按当前 ${laneGoal} 孔均分</button><button type="button" class="btn btn-xs" data-nb-reset-splits="${slotId}">恢复自动分割</button></div></div>${nbStripProfileSvg(strip)}</div>` : ''}`;
    return `<div class="wb-nb-strip ${isInternal ? 'is-internal' : 'is-target'} ${mismatch ? 'is-mismatch' : ''} ${strip.expanded ? 'is-expanded' : ''}" data-nb-strip="${slotId}">
      <div class="wb-nb-strip-hd wb-slim">
        <div class="wb-nb-strip-meta"><span class="wb-nb-role-tag" title="${roleTag}">${isInternal ? '内参' : '目的'}</span>
          ${isRenaming ? renameInput : `<button class="wb-nb-prot-name wb-nb-file-trigger" type="button" data-nb-open-picker="${slotId}" title="${esc(detail)}">${esc(strip.proteinName || (isInternal ? '内参蛋白' : '目的蛋白'))} ▾</button>`}
          ${satStripBadge}</div>
        <div class="wb-nb-strip-actions">${rotationTools}${denomSelect}${hdrZoomGroup}
          <button type="button" class="btn btn-sm" data-nb-toggle-drawer="${slotId}">${strip.expanded ? '收起精修' : '更多精修 ▾'}</button>
          ${canRemove ? `<button type="button" class="btn btn-xs" data-nb-remove-strip="${slotId}" title="移除此条带">×</button>` : ''}</div>
      </div>
      ${mismatch && !isPeakDrawing ? `<div class="wb-nb-mismatch-banner">⚠️ 当前检出 ${tBands.length} 道，分母「${esc(dStrip.proteinName || dStrip.imageFile)}」有 ${dBands.length} 道（差 ${Math.abs(tBands.length - dBands.length)} 道）；可直接删/加测量框或右键选「自动找条带」。</div>` : ''}
      ${cardTools}
      ${cardCanvasHtml}
      ${zeroBoxNote}
      ${allBands.length && !isPeakDrawing ? `<div class="wb-nb-lane-values">${valsHtml}</div>` : ''}
      ${drawer}
    </div>`;
  }
  function renderWbNotebook() {
    const prevScroll = $('stage')?.querySelector?.('.work-content')?.scrollTop ?? null;
    const nb = ensureNotebook();
    const blot = nbActiveBlot();
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const choices = groupChoices();
    const res = nbComputeResults();
    const modeTabLabels = { wb: 'WB', wound: '划痕', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    const modeTabs = Object.keys(modeTabLabels).map(mode => `<button class="mode-btn ${state.quant.mode === mode ? 'is-active' : ''}" data-quant-mode="${mode}">${modeTabLabels[mode]}</button>`).join('');
    const blotTabs = nb.blots.map(b => `<button type="button" class="wb-nb-blot-tab ${b.id === blot.id ? 'is-active' : ''}" data-nb-blot="${esc(b.id)}">${esc(b.name)}</button>`).join('');
    const loadedStrips = blot.strips.filter(s => s.path && s.profile);
    const brushChips = choices.slice(0, 5).map(name =>
      nb.renamingGroup === name
        ? `<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="wb-nb-brush-rename" id="nb-group-rename-input" data-nb-group-rename="${esc(name)}" value="${esc(name)}" aria-label="重命名分组">`
        : `<button type="button" class="wb-nb-brush ${nb.activeBrushGroup === name ? 'is-active' : ''}" data-nb-brush="${esc(name)}" style="--group-color:${colorFor(name, choices)}" title="单击选画笔 · 双击或右键改名"><i></i>${esc(name)}</button>`
    ).join('');
    const lanesHtml = blot.lanes.length ? `<div class="wb-nb-lane-rail">${blot.lanes.map(l => {
      const excl = l.included === false;
      return `<div class="wb-nb-lane-card ${excl ? 'is-excluded' : ''}" data-nb-lane="${l.laneIndex}" style="--group-color:${colorFor(l.group, choices)}" title="点击涂色为当前分组 · 右侧按钮排除/恢复本孔">
        <span class="wb-nb-lane-id">L${l.laneIndex}</span>
        <span class="wb-nb-lane-grp"><i></i>${esc(l.group)}</span>
        <button type="button" class="wb-nb-lane-toggle" data-nb-lane-toggle="${l.laneIndex}" title="${excl ? '恢复本孔参与定量' : '排除本孔（或右键菜单）'}" aria-label="${excl ? '恢复本孔' : '排除本孔'}">${excl ? '↺' : '×'}</button>
      </div>`;
    }).join('')}</div>` : '<div class="work-muted" style="font-size:12px">放入第一张条带图后，自动按检出条带数生成 L1…LN 上样孔位。</div>';
    const legacyRows = quantImageRows();
    const topStatus = nbFormatTopStatus(res, nb);

    $('stage').innerHTML = `<div class="work-content"><div class="wb-nb" id="wb-notebook">
        <div class="quant-head wb-nb-topbar wb-nb-unified-top">
          <div class="wb-nb-blots"><div class="mode-seg">${modeTabs}</div><span class="wb-nb-top-sep" aria-hidden="true"></span>${blotTabs}<button type="button" class="btn btn-xs" id="nb-add-blot" data-action="nb-add-blot" title="添加一块重复胶">＋ 重复胶</button></div>
          <div class="wb-nb-top-right">
            <span class="wb-nb-status is-${res.statusTone}" id="nb-status">${esc(topStatus)}</span>
            ${(() => { const na = nbNextActionState(res, nb); return `${(na.kind === 'update' || na.kind === 'navigate') ? '<button type="button" class="btn btn-sm ps5-save-new-btn" data-action="nb-send-prism-new">另存为新表</button>' : ''}<button type="button" class="btn btn-primary btn-sm" id="nb-send-prism-top" data-action="nb-send-prism" ${na.disabled || nb.sendingToPrism ? 'disabled' : ''}>${nb.sendingToPrism ? '正在送达 Prism…' : na.topLabel}</button>`; })()}
          </div>
        </div>
        <section class="wb-nb-card wb-nb-order-card">
          <div class="wb-nb-order-hd" title="先选组别画笔，再点击或拖过下方孔位分组">
            <div class="wb-nb-order-left">
              <h3 class="wb-nb-sec-title"><span class="wb-nb-sec-step">1</span>上样顺序</h3>
              <span class="wb-nb-brush-inline" id="group-chips">${brushChips}</span>
              <button type="button" class="btn btn-xs" id="btn-add-group" data-action="toggle-add-group">＋ 分组</button>
              ${state.quant.addingGroup ? `<span class="wb-inline-pop"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="new-group-input" placeholder="输入新组名…" style="width:104px;height:22px"><button type="button" class="btn btn-primary btn-xs" data-action="nb-confirm-add-group">添加</button><button type="button" class="btn btn-xs" data-action="cancel-add-group">取消</button></span>` : ''}
              ${overflowGroupsHtml(choices)}
            </div>
            <div class="wb-nb-order-right"><button type="button" class="btn btn-xs" data-action="nb-lane-dec">−1</button><span class="work-muted" style="font-size:11px">${blot.lanes.length} 孔</span><button type="button" class="btn btn-xs" data-action="nb-lane-inc">+1</button></div>
          </div>
          ${lanesHtml}
        </section>
        <section class="wb-nb-card">
          <div class="wb-nb-sec-hd"><h3 class="wb-nb-sec-title"><span class="wb-nb-sec-step">2</span>条带贴纸区</h3>
            <span class="work-muted" style="font-size:11px">ImageJ1 1.54p · 等宽框定量</span></div>
          <div class="wb-nb-strips">${blot.strips.map(s => nbStripCardHtml(blot, s, images, res, loadedStrips)).join('')}</div>
          <div style="margin-top:6px"><button type="button" class="btn btn-xs" id="nb-add-target" data-action="nb-add-target">＋ 再贴一条同胶目的蛋白</button></div>
        </section>
        <section class="wb-nb-card" id="nb-results-section">${nbResultsInnerHtml(nb, blot, res)}</section>
        <details class="wb-nb-advanced" id="wb-nb-advanced" ${nb.advancedOpen ? 'open' : ''}>
          <summary>高级与兼容工具（单框精测 / 历史原始记录 · ${legacyRows.length} 条）</summary>
          <div class="wb-nb-advanced-body">
            <div class="work-actions"><button type="button" class="btn btn-sm" id="nb-open-legacy" data-action="nb-open-legacy">打开旧版单图精测台（兼容）</button></div>
            ${legacyRows.length ? quantRowsHtml(legacyRows) : '<p class="work-muted">暂无历史原始测量记录。</p>'}
          </div>
        </details>
      </div></div>`;
    if (prevScroll != null) {
      const sc2 = $('stage')?.querySelector?.('.work-content');
      if (sc2) sc2.scrollTop = prevScroll;
      if (prevScroll > 0 && typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(() => {
          const sc3 = $('stage')?.querySelector?.('.work-content');
          if (sc3 && sc3.scrollTop === 0) sc3.scrollTop = prevScroll;
        });
      }
    }
    nbAlignBubblesToImage();
    if (nb.renamingSlotId) {
      const inp = $('nb-rename-input');
      if (inp) { inp.focus(); inp.select?.(); }
    }
    if (nb.renamingGroup) {
      const ginp = $('nb-group-rename-input');
      if (ginp) { ginp.focus(); ginp.select?.(); }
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
  function geometry() {return geometryFor(state.image);}
  function geometryFor(i) {
    return i?.imageVersion ? {version:i.imageVersion,sha:i.originalSha256,channel:i.channel,angle:i.previewRotation} : undefined;
  }
  function maskKey() {
    const p=quantParams();
    return JSON.stringify([imageEpoch,geometry(),currentRoiPayload(),p.mode,p.woundMethod,p.transwellMethod,
      p.thresholdLow,p.thresholdHigh,p.hueMin,p.hueMax,p.satMin,p.satMax,p.briMin,p.briMax,p.medianRadius,p.minArea,
      p.darkObjects,p.watershed,p.minSize,p.maxSize,p.minCircularity,p.maxCircularity]);
  }
  function needsMask() {
    const q=state.quant;
    return q.mode==='if_ihc'||q.mode==='wound'&&q.woundMethod==='threshold'||q.mode==='transwell'&&q.transwellSubMode==='stain_area';
  }
  function maskStatus(status) {
    const q=state.quant;
    q.maskStatus=status;
    if (status!=='ready') {
      q.maskKey=null;
      q.thresholdMask=q.transwellStainResult=null;
    } else q.maskKey=maskKey();
    const btn=document.querySelector?.('[data-action="quant-measure"]');
    if(btn)btn.disabled=!!rotationJob||!!openingImage||needsMask()&&status!=='ready';
    patchLiveMaskDom();
  }
  async function closePolygon() {
    const q=state.quant, points=q.points, version=maskKey();
    if(points.length<3)return;
    try {
      const response=await call('image.roi',{kind:'polygon',points:points.map(p=>[p.x,p.y])});
      if(q.points!==points||maskKey()!==version||rotationJob)return;
      q.points=response.roi.points.map(([x,y])=>({x,y}));
      q.polygonRoiId=response.roi.roiId;
      q.polygonClosed=true;
      snapshotModeImage();
    }catch(_){if(q.points===points)q.polygonClosed=false;}
  }
  function changeWoundTool(method) {
    const q=state.quant;
    if (q.woundMethod!==method) {
      pushRoiUndo();
      state.roi=state.dragging=null;
      q.points=[];q.polygonClosed=false;
      ++maskReqSeq;clearTimeout(maskDebounceTimer);
      q.thresholdMask=null;q.maskKey=null;q.maskStatus=null;
    }
    q.woundMethod=method;q.tool=method==='polygon'?'polygon':'rect';
    snapshotModeImage();
  }
  let maskReqSeq = 0;
  let maskDebounceTimer = null;
  function currentRoiPayload() {
    const q = state.quant;
    if (state.roi) return { roi: { kind: 'rectangle', ...state.roi } };
    if (q.mode === 'wound' && q.woundMethod === 'polygon' && (q.points || []).length >= 3) {
      return { roi: { kind: 'polygon', points: q.points.map(p => [p.x, p.y]) } };
    }
    return { fullImage: true };
  }
  function modeMaskEnabled() {
    const q = state.quant;
    if (!state.image?.previewDataURL) return false;
    if (q.mode === 'transwell') return q.transwellSubMode === 'stain_area';
    if (!q.showThresholdMask) return false;
    if (q.mode === 'wound') return q.woundMethod === 'threshold';
    if (q.mode === 'if_ihc') return q.ifViewMode === 'channel_mask';
    return false;
  }
  function activeMaskColor() {
    const q = state.quant;
    if (q.mode === 'if_ihc') return q.channel === 'r' ? '#F43F5E' : (q.channel === 'b' ? '#38BDF8' : '#10B981');
    if (q.mode === 'transwell') return q.transwellSubMode === 'stain_area' ? '#8B5CF6' : '#06B6D4';
    return '#F59E0B';
  }
  function activeMaskDataUrl() {
    const q = state.quant;
    if (q.mode === 'transwell' && q.transwellSubMode === 'stain_area') {
      return q.transwellStainResult?.maskDataURL || '';
    }
    return q.thresholdMask?.maskDataURL || '';
  }
  function patchLiveMaskDom() {
    const q = state.quant;
    const frame = $('image-frame');
    if (frame) {
      const img = $('wb-image');
      if (img && q.mode === 'if_ihc') {
        const wantRgb = q.ifViewMode === 'original_rgb' && q.thresholdMask?.originalRgbDataURL;
        const targetSrc = wantRgb ? q.thresholdMask.originalRgbDataURL : state.image?.previewDataURL;
        if (targetSrc && img.getAttribute?.('src') !== targetSrc) img.setAttribute?.('src', targetSrc);
      } else if (img && q.mode === 'transwell') {
        const wantRgb = q.transwellSubMode === 'stain_area' && q.transwellStainResult?.originalRgbDataURL;
        const targetSrc = wantRgb ? q.transwellStainResult.originalRgbDataURL : state.image?.previewDataURL;
        if (targetSrc && img.getAttribute?.('src') !== targetSrc) img.setAttribute?.('src', targetSrc);
      }
      const existing = $('threshold-mask-img');
      const maskUrl = activeMaskDataUrl();
      const showMask = modeMaskEnabled() && maskUrl;
      if (showMask) {
        if (existing) {
          existing.setAttribute?.('src', maskUrl);
          existing.style.display = 'block';
        } else if (typeof document.createElement === 'function') {
          const m = document.createElement('img');
          m.id = 'threshold-mask-img';
          m.className = 'threshold-mask';
          m.draggable = false;
          m.alt = '阈值掩膜预览';
          m.src = maskUrl;
          const refEl = $('wb-image')?.nextSibling || null;
          if (refEl) frame.insertBefore(m, refEl);
          else frame.appendChild(m);
        }
      } else if (existing) {
        existing.style.display = 'none';
      }
    }
    const liveCard = $('w1-live-card');
    if (liveCard && 'innerHTML' in liveCard) {
      liveCard.innerHTML = nonWbLiveCardInnerHtml();
    }
  }
  async function refreshTranswellStainArea(opts = {}) {
    const q = state.quant;
    if (!state.project || !state.image?.previewDataURL) return null;
    if (q.mode !== 'transwell' || (q.transwellSubMode !== 'stain_area' && !opts.force)) return null;
    const seq = ++maskReqSeq, version=maskKey();
    maskStatus('pending');
    const imgPathAtCall = state.image.path;
    const payload = {
      hueMin: Number($('tw-hsb-hmin')?.value ?? q.hsbHueMin ?? 170),
      hueMax: Number($('tw-hsb-hmax')?.value ?? q.hsbHueMax ?? 225),
      satMin: Number($('tw-hsb-smin')?.value ?? q.hsbSatMin ?? 100),
      satMax: Number($('tw-hsb-smax')?.value ?? q.hsbSatMax ?? 255),
      briMin: Number($('tw-hsb-bmin')?.value ?? q.hsbBriMin ?? 0),
      briMax: Number($('tw-hsb-bmax')?.value ?? q.hsbBriMax ?? 200),
      medianRadius: Number($('tw-hsb-med')?.value ?? q.hsbMedianRadius ?? 8),
      minArea: Number($('tw-hsb-minarea')?.value ?? q.hsbMinArea ?? 1800),
      includeMask: true,
      includeOriginalRgb: true,
      color: '#8B5CF6',
      alpha: 116,
      ...currentRoiPayload(),
    };
    try {
      const res = await request('image.transwell_stain_area', {...payload,imageGeometry:geometry()});
      if (seq !== maskReqSeq || version!==maskKey() || state.quant.mode !== 'transwell' || state.image?.path !== imgPathAtCall) return null;
      if (!res?.maskDataURL) throw Error('无染色掩膜');
      const prevRgb = q.transwellStainResult?.originalRgbDataURL || null;
      q.transwellStainResult = { ...res, originalRgbDataURL: res.originalRgbDataURL || prevRgb };
      maskStatus('ready');
      return q.transwellStainResult;
    } catch (_) {
      if(seq===maskReqSeq && version===maskKey())maskStatus('failed');
      return null;
    }
  }
  function scheduleTranswellStainRefresh(delayMs = 180) {
    ++maskReqSeq;
    maskStatus('pending');
    if (maskDebounceTimer) { clearTimeout(maskDebounceTimer); maskDebounceTimer = null; }
    if (typeof setTimeout !== 'function') return;
    maskDebounceTimer = setTimeout(() => {
      maskDebounceTimer = null;
      refreshTranswellStainArea().catch(() => {});
    }, delayMs);
  }
  async function refreshThresholdMask(opts = {}) {
    const q = state.quant;
    if (!state.project || !state.image?.previewDataURL) return null;
    if (!['wound', 'if_ihc', 'transwell'].includes(q.mode)) return null;
    if (q.mode === 'wound' && q.woundMethod !== 'threshold' && !opts.force) return null;
    const seq = ++maskReqSeq, version=maskKey();
    maskStatus('pending');
    const modeAtCall = q.mode;
    const imgPathAtCall = state.image.path;
    const maxVal = state.image?.summary?.bitDepth === 16 ? 65535 : 255;
    const low = Number($('quant-low')?.value ?? q.thresholdLow);
    const high = Number($('quant-high')?.value ?? q.thresholdHigh);
    const autoOtsu = !!opts.autoOtsu;
    const includeOriginalRgb = !!(opts.includeOriginalRgb || (q.mode === 'if_ihc' && q.ifViewMode === 'original_rgb'));
    const payload = {
      mode: q.mode,
      autoOtsu,
      darkObjects: q.mode === 'transwell' ? !q.transwellBrightCells : false,
      color: activeMaskColor(),
      alpha: q.mode === 'if_ihc' ? 120 : 112,
      includeOriginalRgb,
      ...currentRoiPayload(),
    };
    if (!autoOtsu) {
      payload.low = Number.isFinite(low) ? low : 0;
      payload.high = Number.isFinite(high) ? high : maxVal;
    }
    try {
      const res = await request('image.threshold_mask', {...payload,imageGeometry:geometry()});
      if (seq !== maskReqSeq || version!==maskKey() || state.quant.mode !== modeAtCall || state.image?.path !== imgPathAtCall) return null;
      if (!res?.maskDataURL) throw Error('无掩膜');
      const prevRgb = q.thresholdMask?.originalRgbDataURL || null;
      q.thresholdMask = { ...res, originalRgbDataURL: res.originalRgbDataURL || prevRgb };
      if (autoOtsu) {
        q.thresholdLow = Math.round(Number(res.low));
        q.thresholdHigh = Math.round(Number(res.high));
        if ($('quant-low')) $('quant-low').value = String(q.thresholdLow);
        if ($('quant-high')) $('quant-high').value = String(q.thresholdHigh);
      }
      maskStatus('ready');
      return q.thresholdMask;
    } catch (_) {
      if(seq===maskReqSeq && version===maskKey())maskStatus('failed');
      return null;
    }
  }
  function scheduleThresholdMaskRefresh(delayMs = 180) {
    ++maskReqSeq;
    maskStatus('pending');
    if (maskDebounceTimer) { clearTimeout(maskDebounceTimer); maskDebounceTimer = null; }
    if (typeof setTimeout !== 'function') return;
    maskDebounceTimer = setTimeout(() => {
      maskDebounceTimer = null;
      refreshThresholdMask().catch(() => {});
    }, delayMs);
  }
  function nonWbModeRows(mode = state.quant.mode) {
    return quantImageRows().filter(r => r.cells?.F?.value === mode);
  }
  function findWoundBaselineArea(group, sample, allowGroupFallback = false) {
    const rows = nonWbModeRows('wound');
    const matchGs = [];
    const matchG = [];
    const gKey = String(group || '').trim();
    const sKey = String(sample || '').trim();
    for (const r of rows) {
      const inc = String(r.cells?.U?.value ?? 'true').trim().toLowerCase();
      if (['false', '0', 'no', '否', 'excluded'].includes(inc)) continue;
      if (String(r.cells?.I?.value || '').trim() !== '0h') continue;
      const area = Number(r.cells?.L?.value);
      if (!Number.isFinite(area)) continue;
      const g = String(r.cells?.G?.value || '').trim();
      const s = String(r.cells?.H?.value || '').trim();
      if (g === gKey) {
        matchG.push(area);
        if (s === sKey) matchGs.push(area);
      }
    }
    const chosen = matchGs.length ? matchGs : (allowGroupFallback ? matchG : []);
    return chosen.length ? chosen.reduce((a, b) => a + b, 0) / chosen.length : null;
  }
  function fmtInt(value) {
    return value == null || !Number.isFinite(Number(value)) ? '—' : String(Math.round(Number(value)));
  }
  function fmtShort(value, digits = 2) {
    return value == null || !Number.isFinite(Number(value)) ? '—' : Number(value).toFixed(digits);
  }
  function transwellSummarySnapshot() {
    const markers = state.transwellMarkers || [];
    const autoCnt = markers.filter(m => m.kind === 'auto').length;
    const delCnt = markers.filter(m => m.kind === 'auto' && m.excluded).length;
    const addCnt = markers.filter(m => m.kind === 'manual-add').length;
    const last = state.lastMeasurement?.mode === 'transwell' ? state.lastMeasurement : null;
    const meta = state.quant.transwellMeta || {};
    const netCount = markers.length
      ? Math.max(0, autoCnt - delCnt + addCnt)
      : (last?.cellCount ?? meta.netCount ?? null);
    const automatic = markers.length ? autoCnt : (last?.automaticCount ?? meta.automaticCount ?? null);
    const manualAdd = markers.length ? addCnt : (last?.manualAddCount ?? 0);
    const manualDel = markers.length ? delCnt : (last?.manualDeleteCount ?? 0);
    const detectedAreaPx = meta.detectedAreaPx ?? last?.detectedAreaPx ?? last?.areaPx ?? null;
    const detectedAreaUm2 = meta.detectedAreaUm2 ?? last?.detectedAreaUm2 ?? last?.areaUm2
      ?? (state.quant.calibrated && detectedAreaPx != null ? Number(detectedAreaPx) * Number(state.quant.pixelWidth || 1) * Number(state.quant.pixelHeight || state.quant.pixelWidth || 1) : null);
    const densityMm2 = meta.densityPerMm2 ?? last?.densityPerMm2 ?? null;
    const density10k = meta.densityPer10kPx ?? last?.densityPer10kPx ?? null;
    const densityText = state.quant.calibrated && densityMm2 != null && Number.isFinite(Number(densityMm2))
      ? `${Number(densityMm2).toFixed(1)} cells/mm²`
      : (density10k != null && Number.isFinite(Number(density10k)) ? `${Number(density10k).toFixed(1)} /10⁴px²` : '—');
    return { netCount, automatic, manualAdd, manualDel, detectedAreaPx, detectedAreaUm2, densityMm2, densityText };
  }
  function nonWbLiveCardInnerHtml() {
    const q = state.quant;
    const rows = nonWbModeRows(q.mode);
    const groups = [...new Set(rows.map(r => String(r.cells?.G?.value || '').trim()).filter(Boolean))];
    const last = state.lastMeasurement?.mode === q.mode ? state.lastMeasurement : null;
    const mask = q.thresholdMask;
    const badge = `已测 ${rows.length} 条${groups.length ? ` · ${groups.length} 组` : ''}`;
    let itemsHtml = '';
    if (q.mode === 'wound') {
      const grp = String($('quant-group')?.value || q.group || '').trim();
      const smp = String($('quant-sample')?.value || q.sample || '').trim();
      const tp = String($('quant-timepoint')?.value || q.timepoint || '').trim();
      const lastMatchesActive = Boolean(
        last && String(last.group || '').trim() === grp && String(last.sample || '').trim() === smp
      );
      const liveArea = (q.woundMethod === 'threshold' && mask) ? mask.insideCount : (lastMatchesActive ? last?.areaPx : null);
      const baseArea = (lastMatchesActive ? last?.baselineAreaPx : null) ?? findWoundBaselineArea(grp, smp, false);
      let liveRate = lastMatchesActive ? (last?.healingRatePct ?? null) : null;
      if (liveRate == null && tp !== '0h' && baseArea != null && baseArea > 0 && Number.isFinite(Number(liveArea))) {
        liveRate = (baseArea - Number(liveArea)) / baseArea * 100;
      }
      // Check latest non-0h row STRICTLY matching active (group, sample) — NEVER show another sample's healing rate!
      if (liveRate == null && baseArea != null) {
        const healedRow = [...rows].reverse().find(r =>
          String(r.cells?.G?.value || '').trim() === grp &&
          String(r.cells?.H?.value || '').trim() === smp &&
          r.cells?.Z?.value != null && Number.isFinite(Number(r.cells.Z.value))
        );
        if (healedRow) liveRate = Number(healedRow.cells.Z.value);
      }
      const pw2 = Number(q.pixelWidth || 1) * Number(q.pixelHeight || q.pixelWidth || 1);
      const liveUm2 = q.calibrated && liveArea != null ? Number(liveArea) * pw2 : last?.areaUm2;
      const baseUm2 = q.calibrated && baseArea != null ? Number(baseArea) * pw2 : null;
      const liveAreaFmt = fmtPhysicalArea(liveUm2, liveArea, q.calibrated);
      const baseAreaFmt = fmtPhysicalArea(baseUm2, baseArea, q.calibrated);
      itemsHtml = `<div class="w1-live-item"><div class="w1-live-label">划痕空白面积</div><div class="w1-live-val">${esc(liveAreaFmt.primary)}${liveAreaFmt.secondary ? `<span class="p1-sub-px">${esc(liveAreaFmt.secondary)}</span>` : ''}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">0h 基准面积</div><div class="w1-live-val">${baseArea == null ? '待测 0h' : `${esc(baseAreaFmt.primary)}${baseAreaFmt.secondary ? `<span class="p1-sub-px">${esc(baseAreaFmt.secondary)}</span>` : ''}`}</div></div>
        <div class="w1-live-item is-kpi"><div class="w1-live-label">实时愈合率</div><div class="w1-live-val">${liveRate == null ? '—' : `${fmtShort(liveRate, 2)}%`}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">当前阈值</div><div class="w1-live-val">${q.woundMethod === 'threshold' ? `${q.thresholdLow}–${q.thresholdHigh}` : '多边形'}</div></div>`;
    } else if (q.mode === 'transwell' && q.transwellSubMode === 'stain_area') {
      const sr = q.transwellStainResult || (last?.primaryMetric === 'stain_area_pct' ? last : null);
      const pw2 = Number(q.pixelWidth || 1) * Number(q.pixelHeight || q.pixelWidth || 1);
      const stPx = sr?.stainAreaPx ?? null;
      const stUm2 = sr?.stainAreaUm2 ?? (q.calibrated && stPx != null ? Number(stPx) * pw2 : null);
      const stFmt = fmtPhysicalArea(stUm2, stPx, q.calibrated);
      itemsHtml = `<div class="w1-live-item is-kpi"><div class="w1-live-label">结晶紫阳性面积占比</div><div class="w1-live-val">${sr?.stainAreaPct == null ? '—' : `${fmtShort(sr.stainAreaPct, 2)}%`}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">紫染阳性面积</div><div class="w1-live-val">${esc(stFmt.primary)}${stFmt.secondary ? `<span class="p1-sub-px">${esc(stFmt.secondary)}</span>` : ''}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">过滤后细胞簇</div><div class="w1-live-val">${sr?.regionCount == null ? '—' : `${fmtInt(sr.regionCount)} 簇`}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">HSB / 去孔参数</div><div class="w1-live-val">H ${q.hsbHueMin}–${q.hsbHueMax} · 中值 ${q.hsbMedianRadius}px</div></div>`;
    } else if (q.mode === 'transwell') {
      const tw = transwellSummarySnapshot();
      const twAreaFmt = fmtPhysicalArea(tw.detectedAreaUm2, tw.detectedAreaPx, q.calibrated);
      itemsHtml = `<div class="w1-live-item is-kpi"><div class="w1-live-label">最终细胞数</div><div class="w1-live-val">${fmtInt(tw.netCount)}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">自动 / 手动校正</div><div class="w1-live-val">${tw.automatic == null ? '—' : `${fmtInt(tw.automatic)} (+${tw.manualAdd}/−${tw.manualDel})`}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">检出面积</div><div class="w1-live-val">${esc(twAreaFmt.primary)}${twAreaFmt.secondary ? `<span class="p1-sub-px">${esc(twAreaFmt.secondary)}</span>` : ''}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">计数密度</div><div class="w1-live-val">${esc(tw.densityText)}</div></div>`;
    } else {
      const pct = mask?.positiveAreaPct ?? last?.positiveAreaPct ?? null;
      const mfi = mask?.insideMean ?? last?.positiveInsideMean ?? null;
      const aod = mask?.aod ?? last?.aod ?? null;
      const posPx = mask?.insideCount ?? last?.positiveCount ?? null;
      const pw2 = Number(q.pixelWidth || 1) * Number(q.pixelHeight || q.pixelWidth || 1);
      const posFmt = fmtPhysicalArea(q.calibrated && posPx != null ? Number(posPx) * pw2 : null, posPx, q.calibrated);
      itemsHtml = `<div class="w1-live-item ${q.ifPrimaryMetric === 'positiveAreaPct' ? 'is-kpi' : ''}"><div class="w1-live-label">阳性面积占比</div><div class="w1-live-val">${pct == null ? '—' : `${fmtShort(pct, 2)}%`}</div></div>
        <div class="w1-live-item ${q.ifPrimaryMetric === 'positiveInsideMean' ? 'is-kpi' : ''}"><div class="w1-live-label">阳性平均强度 MFI</div><div class="w1-live-val">${fmtShort(mfi, 2)}</div></div>
        <div class="w1-live-item ${q.ifPrimaryMetric === 'aod' ? 'is-kpi' : ''}" title="阳性区原始像素强度积分 / ROI 总像素面积（非标定光密度）"><div class="w1-live-label">面均强度 (非标定 AOD)</div><div class="w1-live-val">${fmtShort(aod, 3)}</div></div>
        <div class="w1-live-item"><div class="w1-live-label">${q.calibrated ? '阳性面积' : '阳性像素数'}</div><div class="w1-live-val">${esc(posFmt.primary)}${posFmt.secondary ? `<span class="p1-sub-px">${esc(posFmt.secondary)}</span>` : ''}</div></div>`;
    }
    const canSend = rows.length > 0 && !q.sendingNonWb;
    const sendLabel = q.sendingNonWb ? '正在送入 Prism…' : '一键送入 Prism 作图统计 →';
    return `<div class="w1-live-hd"><span>首屏实时结果</span><span class="w1-live-badge">${esc(badge)}</span></div>
      ${needsMask() && q.maskStatus!=='ready' ? '<strong role="status">'+(q.maskStatus==='failed'?'ImageJ 重算失败，请重调阈值，已暂停记录':'ImageJ 正在重算掩膜…')+'</strong>' : ''}
      <div class="w1-live-grid">${itemsHtml}</div>
      ${['transwell','if_ihc'].includes(q.mode)?`<label class="work-muted">默认按样本取均值 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="independent-fields" ${q.independentFields?'checked':''}>确认各视野独立</label>`:''}
      <button type="button" class="btn btn-primary btn-sm w1-send-prism-btn" id="btn-nonwb-send-prism" data-action="quant-send-prism" ${canSend ? '' : 'disabled'} title="${rows.length ? '按当前模式主指标同步生成 Prism 数据表、运行统计检验并出图' : '请先完成至少 1 条测量记录'}">${sendLabel}</button>`;
  }
  async function confirmWoundMigration(req) {
    if(req.mode!=='wound'||req.saveAsNew||req.timepoint||!['auto','grouped',undefined].includes(req.tableKind))return true;
    const lease=state.project.projectSessionId;
    const preview=await call('prism.table.import_image',{...req,previewMigration:true});
    if(lease!==state.project?.projectSessionId)return false;
    const m=preview.migration;
    if(!m)return true;
    const dialog=document.createElement('dialog');
    dialog.id='wound-migration';
    dialog.className='work-card';
    dialog.style.cssText='max-width:470px;padding:22px;line-height:1.65;color:var(--text);background:var(--panel);margin:auto';
    dialog.innerHTML=`<form method="dialog"><h3>将「${esc(preview.tableName)}」扩为多时间分组表？</h3>
      <p>0 h 仅作基准。每组按样本/视野编号对齐，缺测留空。</p>
      <p>原表和 ${m.graphIds.length} 张图保留原编号，${m.figureIds.length} 个拼版继续引用。原有 ${m.analysisIds.length} 项分析暂停，旧 P 值清空。请按独立组或重复测量设计重新选择检验。</p>
      <div class="work-actions"><button class="btn" value="cancel">取消</button>
      <button class="btn" value="snapshot">另存独立快照</button>
      <button class="btn btn-primary" value="extend">原位扩展</button></div></form>`;
    document.body.appendChild(dialog);
    const choice=await new Promise(resolve=>{
      dialog.addEventListener('close',()=>resolve(dialog.returnValue),{once:true});
      dialog.showModal();
    });
    dialog.remove();
    if(lease!==state.project?.projectSessionId||!['extend','snapshot'].includes(choice))return false;
    req.expectedWorkspaceVersion=preview.workspaceVersion;
    if(choice==='snapshot'){req.saveAsNew=true;req.replaceExisting=false;}
    else req.targetTableId=m.tableId;
    return true;
  }
  async function sendNonWbToPrism(opts = {}) {
    const q = state.quant;
    if (!['wound', 'transwell', 'if_ihc'].includes(q.mode)) return;
    const rows = nonWbModeRows(q.mode);
    if (!rows.length) return toast('请先记录至少 1 条测量结果，再送入 Prism');
    const metric = q.mode === 'wound' ? 'healingRatePct'
      : (q.mode === 'transwell'
        ? (q.transwellSubMode === 'stain_area' ? 'stain_area_pct' : 'cellCount')
        : (q.ifPrimaryMetric || 'positiveAreaPct'));
    const req = { mode: q.mode, metric, independentFields:q.independentFields===true, saveAsNew: !!opts.saveAsNew };
    if (q.mode === 'if_ihc' && (state.image?.channel || q.channel)) {
      req.channel = state.image?.channel || q.channel;
    }
    q.sendingNonWb = true;
    patchLiveMaskDom();
    try {
      if(!await confirmWoundMigration(req))return;
      const out = await call('image.send_to_prism', req);
      state.scene = 'data';
      state.project = await call('project.summary').catch(() => state.project);
      await prism.openTarget(out.graphId ? 'graph' : 'table', out.graphId || out.tableId, out.workspace);
      render();
      toast(out.reused ? `已更新 Prism 表图：${out.tableName}` : `已送入 Prism：${out.tableName}（同步 ${out.syncedRowCount || rows.length} 条）`);
    } finally {
      q.sendingNonWb = false;
    }
  }
  function measurementResults() {
    const rows = quantImageRows(), last = state.lastMeasurement || {}, q = state.quant;
    const profile = q.profile, image = state.image;
    let metricCards;
    if (q.mode === 'wound') {
      const tpSet = [...new Set(rows.filter(r => r.cells?.F?.value === 'wound' && r.cells?.I?.value).map(r => String(r.cells.I.value)))];
      const baseArea = last.baselineAreaPx ?? findWoundBaselineArea(last.group || q.group, last.sample || q.sample);
      const pw2 = Number(q.pixelWidth || 1) * Number(q.pixelHeight || q.pixelWidth || 1);
      const aFmt = fmtPhysicalArea(last.areaUm2 ?? (q.calibrated && last.areaPx != null ? Number(last.areaPx) * pw2 : null), last.areaPx, q.calibrated);
      const bFmt = fmtPhysicalArea(q.calibrated && baseArea != null ? Number(baseArea) * pw2 : null, baseArea, q.calibrated);
      metricCards = `<div class="spatial-result-summary"><span>划痕空白面积 <strong>${esc(aFmt.primary)}</strong></span><span>0h 基准 <strong>${esc(bFmt.primary)}</strong></span><span>愈合率 <strong>${last.healingRatePct == null ? '—' : fmtShort(last.healingRatePct, 2) + '%'}</strong></span><span>时间点 <strong>${tpSet.length ? esc(tpSet.join('/')) : esc(q.timepoint || '0h')}</strong></span></div>`;
    } else if (q.mode === 'transwell' && q.transwellSubMode === 'stain_area') {
      const sr = q.transwellStainResult || (last?.primaryMetric === 'stain_area_pct' ? last : null);
      const stFmt = fmtPhysicalArea(sr?.stainAreaUm2, sr?.stainAreaPx, q.calibrated);
      metricCards = `<div class="spatial-result-summary"><span>结晶紫面积占比 <strong>${sr?.stainAreaPct == null ? '—' : fmtShort(sr.stainAreaPct, 2) + '%'}</strong></span><span>紫染面积 <strong>${esc(stFmt.primary)}</strong></span><span>细胞簇 <strong>${sr?.regionCount == null ? '—' : fmtInt(sr.regionCount)}</strong></span><span>组别 <strong>${esc(last.group || q.group)}</strong></span></div>`;
    } else if (q.mode === 'transwell') {
      const tw = transwellSummarySnapshot();
      const twArea = fmtPhysicalArea(tw.detectedAreaUm2, tw.detectedAreaPx, q.calibrated);
      metricCards = `<div class="spatial-result-summary"><span>最终细胞数 <strong>${fmtInt(tw.netCount)}</strong></span><span>检出面积 <strong>${esc(twArea.primary)}</strong></span><span>计数密度 <strong>${esc(tw.densityText)}</strong></span><span>组别 <strong>${esc(last.group || q.group)}</strong></span></div>`;
    } else if (q.mode === 'if_ihc') {
      const mfi = last.positiveInsideMean ?? q.thresholdMask?.insideMean ?? null;
      const aod = last.aod ?? q.thresholdMask?.aod ?? null;
      const pct = last.positiveAreaPct ?? q.thresholdMask?.positiveAreaPct ?? null;
      metricCards = `<div class="spatial-result-summary"><span>阳性面积占比 <strong>${pct == null ? '—' : fmtShort(pct, 2) + '%'}</strong></span><span>MFI <strong>${fmtShort(mfi, 2)}</strong></span><span title="阳性区原始像素强度积分 / ROI 总像素面积（非标定光密度）">面均强度 (非标定 AOD) <strong>${fmtShort(aod, 3)}</strong></span><span>通道 <strong>${esc(image?.channel || q.channel)}</strong></span></div>`;
    } else {
      metricCards = `<div class="metric-grid cols-3"><div class="metric-card"><div class="metric-label">面积 px²</div><div class="metric-value">${fmt(last.areaPx)}</div></div><div class="metric-card"><div class="metric-label">均值 / 峰 AUC</div><div class="metric-value">${fmt(last.primaryValue ?? last.mean)}</div></div><div class="metric-card"><div class="metric-label">峰数 / 净计数</div><div class="metric-value">${fmt(profile?.peakCount ?? last.cellCount)}</div></div><div class="metric-card"><div class="metric-label">峰面积占比</div><div class="metric-value">${fmt(last.peakAreaPct ?? last.healingRatePct ?? last.positiveAreaPct)}%</div></div><div class="metric-card"><div class="metric-label">旋转 / 通道</div><div class="metric-value">${Number(q.rotationDeg).toFixed(1)}° · ${esc(image?.channel || q.channel)}</div></div><div class="metric-card"><div class="metric-label">分组 · 内参比值</div><div class="metric-value">${esc(last.group || q.group)} · ${fmt(last.relativePeakRatio ?? last.ratio)}</div></div></div>`;
    }
    const isSpatial = ['wound', 'transwell', 'if_ihc'].includes(q.mode);
    if (isSpatial) {
      return `<div class="spatial-result-hd"><h3 class="work-title" style="margin:0;font-size:12.5px">测量记录 · 直连第 2 步</h3><div style="display:flex;align-items:center;gap:6px"><span class="work-muted" style="font-size:11px">${esc(state.project.roles?.grayRecords || 'gray_records.xlsx')}</span><button type="button" class="btn btn-ghost btn-xs" data-action="open-excel-import" title="从外部 Excel / CSV 导入补充数据到 Prism">＋ 导入外部 Excel/CSV</button></div></div>${metricCards}${quantRowsHtml(rows)}`;
    }
    return `<h3 class="work-title">实时指标</h3>${metricCards}${wbBlotSummaryHtml()}<h3 class="work-title result-table-title">测量结果表 · 直连第 2 步</h3><p class="work-muted">${esc(state.project.roles?.grayRecords || 'gray_records.xlsx')} · 记录先进入项目草稿；第 2 步按相同主指标计算统计。</p>${quantRowsHtml(rows)}`;
  }
  function spatialView() {
    const viewport=$('canvas-viewport'), frame=$('image-frame');
    if(!viewport?.dataset?.spatialFile || !frame)return null;
    return {file:viewport.dataset.spatialFile,angle:viewport.dataset.angle,
      left:viewport.scrollLeft,top:viewport.scrollTop,
      width:viewport.clientWidth,height:viewport.clientHeight,
      cx:(viewport.scrollLeft+viewport.clientWidth/2-frame.offsetLeft)/frame.offsetWidth,
      cy:(viewport.scrollTop+viewport.clientHeight/2-frame.offsetTop)/frame.offsetHeight};
  }
  function restoreSpatialView(view) {
    const vp=$('canvas-viewport'), frame=$('image-frame');
    if(!vp?.dataset||!frame||state.quant.mode==='wb')return;
    vp.dataset.spatialFile=JSON.stringify([state.project?.projectSessionId,state.image?.path,state.image?.originalSha256]);
    vp.dataset.angle=String(state.image?.previewRotation||0);
    vp.style.overflowAnchor='none';
    if(!view||view.file!==vp.dataset.spatialFile)return;
    const stable=view.angle===vp.dataset.angle && vp.clientWidth===view.width && vp.clientHeight===view.height;
    vp.scrollLeft=stable?view.left:frame.offsetLeft+view.cx*frame.offsetWidth-vp.clientWidth/2;
    vp.scrollTop=stable?view.top:frame.offsetTop+view.cy*frame.offsetHeight-vp.clientHeight/2;
  }
  function renderWB(keepToolbar = false, overlaysOnly = false) {
    if (keepToolbar) cancelDrag();
    if (state.quant.wbLayout !== 'legacy' && state.quant.mode === 'wb') return renderWbNotebook();
    const images = selectFiles(['.png', '.tif', '.tiff', '.jpg', '.jpeg']);
    const image = state.image, geometry = imagePreviewGeometry(), q = state.quant;
    const points = q.points || [], displayPoints = points.map(p => sourcePointToDisplay(p.x, p.y));
    const shownRoi = sourceRectToDisplay(state.roi);
    const polygon = displayPoints.length >= 2 ? `<svg class="quant-overlay-svg" viewBox="0 ${0} ${geometry.width || 1} ${geometry.height || 1}" preserveAspectRatio="none"><polyline class="roi-polyline-draft" points="${displayPoints.map(p => `${p.x},${p.y}`).join(' ')}"/>${q.polygonClosed && displayPoints.length >= 3 ? `<polygon class="roi-polygon" points="${displayPoints.map(p => `${p.x},${p.y}`).join(' ')}"/>` : ''}</svg>` : '';
    const rectOverlay = `<div class="roi-overlay" id="roi-overlay" style="display:${shownRoi ? 'block' : 'none'};left:${geometry.width && shownRoi ? shownRoi.x / geometry.width * 100 : 0}%;top:${geometry.height && shownRoi ? shownRoi.y / geometry.height * 100 : 0}%;width:${geometry.width && shownRoi ? shownRoi.width / geometry.width * 100 : 0}%;height:${geometry.height && shownRoi ? shownRoi.height / geometry.height * 100 : 0}%">${q.mode !== 'wb' && shownRoi ? ['nw','n','ne','e','se','s','sw','w'].map(h => `<span class="roi-handle" data-roi-handle="${h}" aria-label="调整测区大小"></span>`).join('') : ''}</div>`;
    const highlight = '<div class="peak-highlight" id="peak-highlight" style="display:none"></div>';
    const markers = (q.mode === 'transwell' && q.transwellSubMode === 'stain_area') ? '' : state.transwellMarkers.map(marker => { const p = sourcePointToDisplay(marker.x, marker.y); return `<span class="cell-marker ${marker.kind === 'manual-add' ? 'is-manual' : ''} ${marker.excluded ? 'is-deleted' : ''}" style="left:${geometry.width ? p.x / geometry.width * 100 : 0}%;top:${geometry.height ? p.y / geometry.height * 100 : 0}%">${marker.excluded ? '×' : marker.kind === 'manual-add' ? '+' : ''}</span>`; }).join('');
    const curMaskUrl = activeMaskDataUrl();
    const showMaskOverlay = modeMaskEnabled() && curMaskUrl;
    const maskOverlay = showMaskOverlay ? `<img class="threshold-mask" id="threshold-mask-img" draggable="false" src="${curMaskUrl}" alt="阈值掩膜预览">` : '';
    const imgDisplaySrc = (q.mode === 'if_ihc' && q.ifViewMode === 'original_rgb' && q.thresholdMask?.originalRgbDataURL)
      ? q.thresholdMask.originalRgbDataURL
      : ((q.mode === 'transwell' && q.transwellSubMode === 'stain_area' && q.transwellStainResult?.originalRgbDataURL)
        ? q.transwellStainResult.originalRgbDataURL : image?.previewDataURL);
    const modeFullLabels = { wb: 'WB 定量', wound: '划痕愈合', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    const modeEmptyCard = `<div class="ps5-mode-empty" data-mode-empty="${esc(q.mode)}">
      <h3 class="ps5-mode-empty-title">尚未选择【${esc(modeFullLabels[q.mode] || q.mode)}】图片</h3>
      <p class="ps5-mode-empty-desc">当前为【${esc(modeFullLabels[q.mode] || q.mode)}】模式，请先选择对应实验图片（不会自动沿用 WB 图像）。</p>
      <div class="work-actions" style="justify-content:center;flex-wrap:wrap">
        <button type="button" class="btn btn-primary" data-mode-pick-open="1">从项目图片选择 ▾</button>
        <button type="button" class="btn" data-action="import-images">从访达导入新图…</button>
      </div>
    </div>`;
    const scaleLineSvg = (() => {
      const sl = q.scaleLine;
      if (!sl || !(geometry.width > 0 && geometry.height > 0)) return '<svg class="p1-scale-svg" id="scale-line-svg" viewBox="0 0 1 1" preserveAspectRatio="none" style="display:none"></svg>';
      const mx = (sl.x1 + sl.x2) / 2, my = (sl.y1 + sl.y2) / 2;
      const pxLen = Number(sl.pixelLen || 0);
      return `<svg class="p1-scale-svg" id="scale-line-svg" viewBox="0 0 ${geometry.width} ${geometry.height}" preserveAspectRatio="none">
        <line x1="${sl.x1}" y1="${sl.y1}" x2="${sl.x2}" y2="${sl.y2}" class="p1-scale-line-halo"/>
        <line x1="${sl.x1}" y1="${sl.y1}" x2="${sl.x2}" y2="${sl.y2}" class="p1-scale-line"/>
        <circle cx="${sl.x1}" cy="${sl.y1}" r="3.5" class="p1-scale-dot"/>
        <circle cx="${sl.x2}" cy="${sl.y2}" r="3.5" class="p1-scale-dot"/>
      </svg><span class="p1-scale-badge" id="scale-line-badge" style="left:${mx / geometry.width * 100}%;top:${Math.max(6, my / geometry.height * 100 - 4)}%">${pxLen.toFixed(1)} px</span>`;
    })();
    const scalePopoverHtml = (() => {
      const sl = q.scaleLine;
      if (!sl || !sl.popoverOpen) return '';
      const pxLen = Number(sl.pixelLen || 0);
      const knownVal = sl.knownLength ?? 100;
      const unitVal = sl.unit === 'mm' ? 'mm' : 'um';
      const umPerPx = pxLen > 0 ? ((unitVal === 'mm' ? Number(knownVal) * 1000 : Number(knownVal)) / pxLen) : 0;
      return `<div class="p1-scale-popover" id="scale-line-popover" role="dialog" aria-label="标尺物理校准">
        <div class="p1-scale-pop-hd"><strong>📏 标尺校准</strong><span class="mono">${pxLen.toFixed(1)} px</span></div>
        <div class="p1-scale-pop-row">
          <label>已知实际长度 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="scale-known-length" type="number" min="0.0001" step="any" value="${esc(knownVal)}" style="width:82px;height:26px"></label>
          <select class="work-select" id="scale-known-unit" style="height:26px"><option value="um" ${unitVal === 'um' ? 'selected' : ''}>μm</option><option value="mm" ${unitVal === 'mm' ? 'selected' : ''}>mm</option></select>
        </div>
        <div class="p1-scale-pop-calc" id="scale-pop-calc">换算比例：<strong>${umPerPx > 0 && Number.isFinite(umPerPx) ? `${umPerPx.toPrecision(4)} μm/px` : '—'}</strong>（写入 ImageJ1 Calibration）</div>
        <div class="p1-scale-pop-actions">
          <button type="button" class="btn btn-xs" data-action="scale-line-cancel">取消</button>
          <button type="button" class="btn btn-primary btn-xs" id="btn-scale-line-apply" data-action="scale-line-apply">应用标定</button>
        </div>
      </div>`;
    })();
    const view=spatialView();
    if(overlaysOnly && q.mode!=='wb' && view && $('image-frame')?.isConnected) {
      const frame=$('image-frame');
      for(const node of [...frame.children]){
        if(!['wb-image','threshold-mask-img'].includes(node.id))node.remove();
      }
      frame.insertAdjacentHTML('beforeend',rectOverlay+highlight+polygon+markers+scaleLineSvg);
      $('scale-line-popover')?.remove();
      if(scalePopoverHtml)$('canvas-viewport').parentElement.insertAdjacentHTML('beforeend',scalePopoverHtml);
      if($('btn-roi-undo'))$('btn-roi-undo').disabled=!q.roiUndoStack?.length;
      if($('btn-roi-redo'))$('btn-roi-redo').disabled=!q.roiRedoStack?.length;
      if($('btn-point-undo'))$('btn-point-undo').disabled=!q.pointUndo;
      if($('btn-point-redo'))$('btn-point-redo').disabled=!q.pointRedo;
      if($('btn-roi-reset'))$('btn-roi-reset').disabled=!state.roi&&!points.length;
      const results=document.querySelector('.is-spatial-result');
      if(results)results.innerHTML=measurementResults();
      const cue=document.querySelector('.ps5-roi-cue-inline span:last-child');
      if(cue)cue.textContent=(shownRoi?'测区 '+shownRoi.width+'×'+shownRoi.height+' px':'未框选时按整图或多边形测算')+' · '+Number(q.rotationDeg).toFixed(1)+'°';
      patchLiveMaskDom();
      restoreSpatialView(view);
      return;
    }
    const previewFilterStyle = nonWbPreviewFilterStyle();
    const rotOn = Math.abs(Number(q.rotationDeg || 0)) > 1e-6;
    const zoomPctLabel = q.zoomScale && Math.abs(Number(q.zoomScale) - 1) > 0.02 ? `缩放 ${Math.round(Number(q.zoomScale) * 100)}%` : '缩放';
    const preview = image?.previewDataURL ? `<div class="img-canvas-mat" style="position:relative"><div class="canvas-hud"><div class="canvas-tools">
      <button class="tool-btn ${q.tool === 'rect' ? 'is-active' : ''}" data-quant-tool="rect">▭ 选框</button>
      <button class="tool-btn ${q.tool === 'polygon' ? 'is-active' : ''}" data-quant-tool="polygon">⌁ 多边形</button>
      ${q.mode === 'transwell' && q.transwellSubMode !== 'stain_area' ? `<button class="tool-btn ${q.tool === 'add-point' ? 'is-active' : ''}" data-quant-tool="add-point">+ 补点</button><button class="tool-btn ${q.tool === 'del-point' ? 'is-active' : ''}" data-quant-tool="del-point">× 删误判</button>` : ''}
      </div>
      <div class="hud-pop-group">
        <button type="button" class="tool-btn hud-pop-trigger" id="btn-hud-zoom-pop" data-hud-pop="zoom" aria-haspopup="dialog" aria-expanded="false"><span id="hud-zoom-label">${zoomPctLabel}</span> <span class="hud-caret">▾</span></button>
        <div class="ui-popover is-hud-pop" id="hud-pop-zoom" role="dialog" aria-label="画布缩放" hidden>
          <div class="ui-pop-hd"><span>画布缩放</span></div>
          <div class="hud-pop-row">
            <button type="button" class="tool-btn" data-action="zoom-out">− 缩小</button>
            <button type="button" class="tool-btn" data-action="zoom-fit">适配画面</button>
            <button type="button" class="tool-btn" data-action="zoom-in">+ 放大</button>
          </div>
        </div>
        <button type="button" class="tool-btn hud-pop-trigger ${rotOn || q.alignGrid ? 'has-active' : ''}" id="btn-hud-rot-pop" data-hud-pop="rotate" aria-haspopup="dialog" aria-expanded="false"><span>旋转与网格</span><span class="hud-rot-badge" id="hud-rot-badge" ${rotOn || q.alignGrid ? '' : 'hidden'}>${rotOn ? `↻ ${Number(q.rotationDeg).toFixed(1)}°` : '网格'}</span> <span class="hud-caret">▾</span></button>
        <div class="ui-popover is-hud-pop" id="hud-pop-rotate" role="dialog" aria-label="旋转与对齐网格" hidden>
          <div class="ui-pop-hd"><span>旋转与对齐网格</span></div>
          <div class="hud-pop-row">
            <div class="rotation-stepper" role="group" aria-label="精细旋转">
              <button data-rotate-step="-0.5" aria-label="逆时针 0.5 度">−</button>
              <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="rotation-number" type="number" step="any" min="-360" max="360" value="${q.rotationDeg}" aria-label="旋转角度">
              <span>°</span><button data-rotate-step="0.5" aria-label="顺时针 0.5 度">+</button>
            </div>
            <button class="tool-btn" id="rotation-reset" data-rotate-step="0" ${q.rotationDeg ? '' : 'disabled'} title="复位">0°</button>
          </div>
          <div class="hud-pop-row">
            <button class="tool-btn" data-action="rotate-large-left">−90°</button>
            <button class="tool-btn" data-action="rotate-large-right">+90°</button>
            <button class="tool-btn" id="alignment-grid" data-action="grid-toggle" aria-pressed="${q.alignGrid}" title="对齐参考网格线">显示网格</button>
          </div>
        </div>
      </div>
      <span class="canvas-status" id="rotation-status">原图只读 · ${esc(image.channel || q.channel)}</span></div>
      <div class="canvas-viewport" id="canvas-viewport" style="position:relative"><div class="image-frame ${q.alignGrid ? 'show-align-grid' : ''}" id="image-frame" data-tool="${esc(q.tool)}"><img id="wb-image" draggable="false" src="${imgDisplaySrc}" style="${previewFilterStyle}" alt="${esc(image.path || '项目图像')}">${maskOverlay}${rectOverlay}${highlight}${polygon}${markers}${scaleLineSvg}</div></div>${scalePopoverHtml}</div>` : (q.mode !== 'wb' ? modeEmptyCard : `<div class="img-canvas-mat"><div class="canvas-viewport"><div class="error-line">${esc(image?.previewError?.message || '选择项目内 PNG、TIFF 或 JPG 图像；原图只读。')}</div></div></div>`);
    const modeTabLabels = { wb: 'WB', wound: '划痕', transwell: 'Transwell', if_ihc: 'IF-IHC' };
    const modeTabs = Object.keys(modeTabLabels).map(mode => `<button class="mode-btn ${q.mode === mode ? 'is-active' : ''}" data-quant-mode="${mode}">${modeTabLabels[mode]}</button>`).join('');
    const wbMode = `<div class="mode-seg wb-mode-tabs"><button class="mode-btn ${q.wbMode === 'batch' ? 'is-active' : ''}" data-wb-measure-mode="batch">波峰批量测多条带</button><button class="mode-btn ${q.wbMode === 'single' ? 'is-active' : ''}" data-wb-measure-mode="single">单框精测</button><button class="mode-btn" type="button" data-action="nb-back-notebook">← 返回一页式记录本</button></div>`;
    const maxBitVal = image?.summary?.bitDepth === 16 ? 65535 : 255;
    const params = q.mode === 'wb' ? `<label class="param-control">背景均值<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-background" type="number" step="any" value="${esc(q.backgroundMean)}"></label><label class="param-control">内参积分密度<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-reference" type="number" step="any" value="${esc(q.referenceValue)}" placeholder="可留空"></label>` :
      q.mode === 'wound' ? `<label class="param-control is-full">识别方式<select class="work-select" id="quant-wound-method"><option value="polygon" ${q.woundMethod === 'polygon' ? 'selected' : ''}>多边形 ROI</option><option value="threshold" ${q.woundMethod === 'threshold' ? 'selected' : ''}>ImageJ 阈值识别空白区</option></select></label>
        <label class="param-control">阈值下限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-low" type="number" min="0" max="${maxBitVal}" value="${esc(q.thresholdLow)}"></label>
        <label class="param-control">阈值上限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-high" type="number" min="0" max="${maxBitVal}" value="${esc(q.thresholdHigh)}"></label>
        <div class="w1-otsu-row">
          <button type="button" class="btn btn-xs" id="btn-auto-otsu" data-action="quant-auto-otsu" ${image?.previewDataURL ? '' : 'disabled'}>Auto-Otsu 自动阈值</button>
          <label class="w1-check-label"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="quant-show-mask" ${q.showThresholdMask ? 'checked' : ''}>显示阈值掩膜</label>
        </div>` :
      q.mode === 'transwell' && q.transwellSubMode === 'stain_area' ? `<div class="param-control is-full tw-hsb-range-row"><span>色相 H (0–255)</span><div class="tw-hsb-pair"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-hmin" type="number" min="0" max="255" value="${esc(q.hsbHueMin)}"><span>–</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-hmax" type="number" min="0" max="255" value="${esc(q.hsbHueMax)}"></div></div>
        <div class="param-control is-full tw-hsb-range-row"><span>饱和度 S (0–255)</span><div class="tw-hsb-pair"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-smin" type="number" min="0" max="255" value="${esc(q.hsbSatMin)}"><span>–</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-smax" type="number" min="0" max="255" value="${esc(q.hsbSatMax)}"></div></div>
        <div class="param-control is-full tw-hsb-range-row"><span>亮度 B (0–255)</span><div class="tw-hsb-pair"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-bmin" type="number" min="0" max="255" value="${esc(q.hsbBriMin)}"><span>–</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-bmax" type="number" min="0" max="255" value="${esc(q.hsbBriMax)}"></div></div>
        <label class="param-control">去孔中值半径 px<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-med" type="number" min="0" max="32" step="1" value="${esc(q.hsbMedianRadius)}"></label>
        <label class="param-control">最小簇面积 px²<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="tw-hsb-minarea" type="number" min="0" step="100" value="${esc(q.hsbMinArea)}"></label>` :
      q.mode === 'transwell' ? `<label class="param-control">阈值下限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-low" type="number" min="0" max="${maxBitVal}" value="${esc(q.thresholdLow)}"></label>
        <label class="param-control">阈值上限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-high" type="number" min="0" max="${maxBitVal}" value="${esc(q.thresholdHigh)}"></label>
        <div class="w1-otsu-row">
          <button type="button" class="btn btn-xs" id="btn-auto-otsu" data-action="quant-auto-otsu" ${image?.previewDataURL ? '' : 'disabled'}>Auto-Otsu 自动阈值</button>
          <label class="w1-check-label"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="quant-watershed" ${q.watershed ? 'checked' : ''}>分水岭分离粘连</label>
        </div>` :
      `<label class="param-control is-full">主统计指标<select class="work-select" id="quant-if-metric">
          <option value="positiveAreaPct" ${q.ifPrimaryMetric === 'positiveAreaPct' ? 'selected' : ''}>阳性面积占比 (%)</option>
          <option value="positiveInsideMean" ${q.ifPrimaryMetric === 'positiveInsideMean' ? 'selected' : ''}>阳性平均强度 (MFI)</option>
          <option value="aod" ${q.ifPrimaryMetric === 'aod' ? 'selected' : ''}>面均强度 (非标定 AOD)</option>
        </select></label>
        <label class="param-control">阳性阈值下限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-low" type="number" min="0" max="${maxBitVal}" value="${esc(q.thresholdLow)}"></label>
        <label class="param-control">阳性阈值上限<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-high" type="number" min="0" max="${maxBitVal}" value="${esc(q.thresholdHigh)}"></label>
        <div class="param-control is-full" style="justify-content:flex-end"><button type="button" class="btn btn-xs" id="btn-auto-otsu" data-action="quant-auto-otsu" ${image?.previewDataURL ? '' : 'disabled'}>Auto-Otsu 自动阈值</button></div>
        <div class="param-control is-full">画布视图<div class="w1-if-view-seg" role="group" aria-label="IF-IHC 画布视图">
          <button type="button" class="${q.ifViewMode === 'channel_mask' ? 'is-active' : ''}" data-if-view="channel_mask">单通道 + 掩膜</button>
          <button type="button" class="${q.ifViewMode === 'channel_only' ? 'is-active' : ''}" data-if-view="channel_only">仅单通道</button>
          <button type="button" class="${q.ifViewMode === 'original_rgb' ? 'is-active' : ''}" data-if-view="original_rgb">原图 RGB 参照</button>
        </div></div>`;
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
    const nonWb = q.mode !== 'wb';
    const curBaseName = image?.path ? image.path.split('/').pop() : '';
    const modeHeaderBadge = nonWb && image?.path
      ? `<span class="ps5-mode-badge">当前模式：${esc(modeFullLabels[q.mode] || q.mode)} · ${esc(curBaseName)}</span><button type="button" class="btn btn-sm" data-mode-pick-open="1">更换图片 ▾</button>`
      : (nonWb ? `<span class="ps5-mode-badge">当前模式：${esc(modeFullLabels[q.mode] || q.mode)} · 未选图</span>` : '');
    const roiUndoLen = (q.roiUndoStack || []).length;
    const hasRoiOrPts = !!(state.roi || (q.points || []).length);
    const prevChanged = Math.abs(Number(q.previewBrightness ?? 1) - 1) > 1e-3 || Math.abs(Number(q.previewContrast ?? 1) - 1) > 1e-3 || !!q.previewInvert;
    const filterActive = q.mode === 'transwell' && q.transwellSubMode !== 'stain_area' && (!!q.excludeEdges || !!q.transwellBrightCells || Number(q.minCircularity || 0) > 0);
    const advTriggerBar = nonWb ? `<div class="q-adv-bar" id="q-adv-bar" role="group" aria-label="进阶设置二级菜单">
      ${q.mode === 'transwell' && q.transwellSubMode !== 'stain_area' ? `<button type="button" class="q-adv-btn ${filterActive ? 'has-active' : ''}" id="btn-qpop-filter" data-qpop="filter" aria-haspopup="dialog" aria-expanded="false"><span>过滤</span><span class="q-adv-caret">▾</span></button>` : ''}
      <button type="button" class="q-adv-btn ${q.calibrated ? 'has-active' : ''}" id="btn-qpop-scale" data-qpop="scale" aria-haspopup="dialog" aria-expanded="false"><span class="truncate">${q.calibrated ? `${Number(q.pixelWidth).toPrecision(4)} μm/px` : '标尺'}</span><span class="q-adv-caret">▾</span></button>
      <button type="button" class="q-adv-btn ${prevChanged ? 'has-active' : ''}" id="btn-qpop-preview" data-qpop="preview" aria-haspopup="dialog" aria-expanded="false"><span>预览</span><span class="q-adv-caret">▾</span></button>
    </div>` : '';
    const advPopoversHtml = nonWb ? `${q.mode === 'transwell' && q.transwellSubMode !== 'stain_area' ? `<div class="ui-popover q-adv-popover" id="qpop-filter" role="dialog" aria-label="细胞颗粒过滤" hidden>
      <div class="ui-pop-hd"><span>细胞颗粒过滤（ImageJ）</span></div>
      <div class="quant-param-grid q-adv-pop-grid">
        <label class="param-control">最小面积 px²<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-min-size" type="number" min="0" value="${esc(q.minSize)}"></label>
        <label class="param-control">最大面积 px²<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-max-size" type="number" min="0" value="${esc(q.maxSize)}"></label>
        <label class="param-control is-full">最小圆度 (0–1)<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-min-circ" type="number" min="0" max="1" step="0.05" value="${esc(q.minCircularity)}"></label>
      </div>
      <label class="w1-check-label" style="margin-top:6px"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="quant-exclude-edges" ${q.excludeEdges ? 'checked' : ''}>排除裁边细胞（Exclude on edges）</label>
      <label class="w1-check-label" style="margin-top:4px"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="quant-transwell-bright" ${q.transwellBrightCells ? 'checked' : ''}>暗场/亮色细胞（黑底亮细胞）</label>
    </div>` : ''}
    <div class="ui-popover q-adv-popover" id="qpop-scale" role="dialog" aria-label="物理标尺校准" hidden>
      <div class="ui-pop-hd"><span>物理标尺校准</span><span class="p1-cal-pill ${q.calibrated ? 'is-calibrated' : ''}" id="p1-cal-status">${q.calibrated ? `${Number(q.pixelWidth).toPrecision(4)} μm/px` : '仅像素 (px)'}</span></div>
      <button type="button" class="btn btn-sm ${q.tool === 'scale-line' ? 'btn-primary is-active' : 'btn-primary'} q-adv-scale-cta" id="btn-scale-line" data-quant-tool="scale-line" ${image?.previewDataURL ? '' : 'disabled'} title="在左图显微镜标尺上拖出一条直线，输入已知长度即可自动换算 μm/px">📏 在左图画线量标尺</button>
      <div class="ui-pop-sep"></div>
      <div class="p1-cal-controls">
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input p1-cal-input" id="quant-pixel-width" type="number" min="0.000001" step="any" value="${esc(q.pixelWidth)}" aria-label="比例尺 μm/px" title="手动输入 μm/px">
        <span class="work-muted" style="font-size:11px;white-space:nowrap">μm/px</span>
        <button type="button" class="btn btn-xs" id="btn-quant-calibrate" data-action="quant-calibrate" ${image?.previewDataURL ? '' : 'disabled'}>应用</button>
        ${q.calibrated ? `<button type="button" class="btn btn-xs btn-ghost" id="btn-quant-cal-clear" data-action="quant-cal-clear" title="恢复仅像素模式">清除</button>` : ''}
      </div>
    </div>
    <div class="ui-popover q-adv-popover" id="qpop-preview" role="dialog" aria-label="纯预览显示调节" hidden>
      <div class="ui-pop-hd"><span>纯预览调节</span><button type="button" class="btn btn-xs" id="btn-nonwb-preview-reset" data-action="nonwb-preview-reset">重置</button></div>
      <div class="p1-preview-body">
        <label class="p1-preview-row"><span>亮度</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="range" id="nonwb-preview-brightness" min="0.5" max="2.0" step="0.05" value="${Number(q.previewBrightness ?? 1.0).toFixed(2)}"><span class="mono" id="nonwb-pb-val">${Math.round(Number(q.previewBrightness ?? 1.0) * 100)}%</span></label>
        <label class="p1-preview-row"><span>对比度</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="range" id="nonwb-preview-contrast" min="0.5" max="2.0" step="0.05" value="${Number(q.previewContrast ?? 1.0).toFixed(2)}"><span class="mono" id="nonwb-pc-val">${Math.round(Number(q.previewContrast ?? 1.0) * 100)}%</span></label>
        <label class="w1-check-label"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="nonwb-preview-invert" ${q.previewInvert ? 'checked' : ''}>反相显示 (Invert LUT)</label>
        <div class="work-muted" style="font-size:10.5px">仅视觉预览，不改变 ImageJ 原图定量</div>
      </div>
    </div>` : '';
    const twSubmodeSeg = q.mode === 'transwell' ? `<div class="mode-seg tw-submode-seg" role="tablist" aria-label="Transwell 定量方式">
      <button type="button" class="mode-btn ${q.transwellSubMode !== 'stain_area' ? 'is-active' : ''}" id="btn-tw-mode-count" data-tw-submode="count">单细胞计数</button>
      <button type="button" class="mode-btn ${q.transwellSubMode === 'stain_area' ? 'is-active' : ''}" id="btn-tw-mode-stain" data-tw-submode="stain_area">结晶紫面积 %</button>
    </div>` : '';
    const sideParamsPanel = nonWb ? `<aside class="ps5-side-params" id="non-wb-params-panel">
      <div class="ps5-roi-actions-bar">
        <strong style="font-size:13px">${esc(modeFullLabels[q.mode] || q.mode)}参数</strong>
        <div style="display:flex;gap:6px">
          <button type="button" class="btn btn-sm" id="btn-roi-undo" data-action="roi-undo" ${roiUndoLen ? '' : 'disabled'}>撤销选区</button>
          <button type="button" class="btn btn-sm" id="btn-roi-redo" data-action="roi-redo" ${q.roiRedoStack?.length?'':'disabled'}>重做选区</button>
          <button type="button" class="btn btn-sm" id="btn-roi-reset" data-action="roi-reset" ${hasRoiOrPts ? '' : 'disabled'}>重置测区</button>
        </div>
      </div>
      ${q.mode==='transwell'&&q.transwellSubMode!=='stain_area'?`<div class="p62-point-controls">
        <button class="btn btn-sm" id="btn-point-undo" data-action="point-undo" ${q.pointUndo?'':'disabled'}>撤销点位</button>
        <button class="btn btn-sm" id="btn-point-redo" data-action="point-redo" ${q.pointRedo?'':'disabled'}>重做点位</button></div>`:''}
      <p class="p62-hint">方向键微调${q.mode==='transwell'&&['add-point','del-point'].includes(q.tool)?'最后一个手动点':'选区'} 1 px，按住 ⇧ 移动 10 px。⌘Z 撤销项目记录。</p>
      ${twSubmodeSeg}
      <div class="quant-param-grid">${params}</div>
      ${advTriggerBar}
      ${advPopoversHtml}
      <div class="work-actions" style="margin-top:8px;flex-wrap:wrap">
        <button class="btn btn-primary btn-sm" data-action="quant-measure" ${image?.previewDataURL && (!needsMask() || q.maskStatus==='ready') ? '' : 'disabled'}>${q.mode === 'wound' ? '计算划痕面积与愈合率' : q.mode === 'transwell' ? (q.transwellSubMode === 'stain_area' ? '保存结晶紫面积 %' : '保存当前视野计数') : '测量 ROI 并追加记录'}</button>
        ${q.mode === 'transwell' && q.transwellSubMode === 'stain_area' ? '<button class="btn btn-sm" id="btn-tw-hsb-refresh" data-action="tw-hsb-refresh" ' + (image?.previewDataURL ? '' : 'disabled') + '>刷新 HSB 掩膜</button>' : (q.mode === 'transwell' ? '<button class="btn btn-sm" data-action="quant-auto-count" ' + (image?.previewDataURL ? '' : 'disabled') + '>ImageJ 一键数细胞</button>' : '')}
      </div>
      <div class="w1-live-card" id="w1-live-card">${nonWbLiveCardInnerHtml()}</div>
      <p class="status-line">${q.mode === 'wound' ? '支持先测 24h 后补测 0h，系统自动双向回算同组愈合率。' : '提示：调参时左图保持同屏可见；测量记录先入草稿，不修改原图。'}</p>
    </aside>` : '';
    const timepointField = q.mode === 'wound'
      ? `<label class="meta-field">时间点 <select id="quant-timepoint" class="work-select">${options(['0h','12h','24h','48h'], q.timepoint)}</select></label>` : '';
    const imgInfoChip = nonWb ? `<button type="button" class="q-imginfo-chip" id="btn-img-info" data-qpop="imginfo" aria-haspopup="dialog" aria-expanded="false" title="${esc(image?.path || '尚未选择图片')}${image?.originalSha256 ? ' · SHA-256: ' + image.originalSha256 : ''}">原图只读 · 信息 ▾</button>` : '';
    const imgInfoPop = nonWb ? `<div class="ui-popover q-imginfo-popover" id="qpop-imginfo" role="dialog" aria-label="原图只读与指纹信息" hidden>
      <div class="ui-pop-hd"><span>原图只读溯源</span><span class="pill p-info">仅读取不改原件</span></div>
      <div class="q-imginfo-grid">
        <div class="q-imginfo-row"><span class="q-imginfo-k">文件</span><span class="q-imginfo-v">${esc(image?.path || '尚未选择')}</span></div>
        ${image?.width ? `<div class="q-imginfo-row"><span class="q-imginfo-k">尺寸</span><span class="q-imginfo-v mono">${image.width} × ${image.height} px · 旋转 ${Number(q.rotationDeg).toFixed(1)}°</span></div>` : ''}
        <div class="q-imginfo-row"><span class="q-imginfo-k">SHA-256</span><span class="q-imginfo-v mono copy-text">${esc(image?.originalSha256 || '—')}</span></div>
        ${image?.precisionLimit ? `<div class="q-imginfo-row"><span class="q-imginfo-k">精度</span><span class="q-imginfo-v">${esc(image.precisionLimit)}</span></div>` : ''}
      </div>
    </div>` : '';
    const spatialSingleCue = nonWb
      ? `<div class="status-line ps5-roi-cue-inline"><span>拖出测区 / 拖角微调 → 点右侧执行测量</span><span>${image?.previewDataURL ? (state.roi ? `测区 ${state.roi.width}×${state.roi.height} px` : '未框选时按整图或多边形测算') : '请先在上方选择或导入图片'} · ${Number(q.rotationDeg).toFixed(1)}°${image?.precisionLimit ? ' · ' + esc(image.precisionLimit) : ''}</span></div>`
      : '';
    const content = `<div class="work-content"><div class="quant-head"><div class="mode-seg">${modeTabs}</div><div class="quant-head-right">${imgInfoChip}<span class="pill p-info">ImageJ1 1.54p · 离线分析</span></div></div>
      ${imgInfoPop}
      <div class="quant-meta-bar"><label class="meta-field">图像 ${fileSelect('wb-image-select', images, image?.path || '', 'image-select', nonWb ? '— 请选择图片 —' : '')}</label><button class="btn btn-sm" data-action="import-images">导入图片…</button><label class="meta-field">分组 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-group" value="${esc(q.group)}"></label><label class="meta-field">样本/视野 <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="work-input" id="quant-sample" value="${esc(q.sample)}"></label>${timepointField}<label class="meta-field">通道 <select id="quant-channel" class="work-select">${options(['gray','r','g','b'], q.channel, {gray:'灰阶',r:'R',g:'G',b:'B'})}</select></label></div>${wbBlotBar}
      <div class="image-layout${nonWb ? ' is-side-by-side' : ''}"><section class="work-card image-work-card${nonWb ? ' is-spatial-slim' : ''}">${nonWb ? '' : `<div class="work-row"><div><h2 class="work-title">${modeLabels[q.mode]}</h2><p class="work-muted">${esc(image?.path || '尚未选择')} · 原图 SHA-256 ${esc(image?.originalSha256 || '—')}</p></div><div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">${wbMode}</div></div>`}${preview}
        ${spatialSingleCue}
        ${q.mode === 'wb' && q.wbMode === 'single' ? `<div class="quant-param-grid">${params}</div><div class="work-actions"><button class="btn btn-primary" data-action="quant-measure" ${image?.previewDataURL && (!needsMask() || q.maskStatus==='ready') ? '' : 'disabled'}>单框精测并追加记录</button></div>` : ''}
        ${nonWb ? '' : `<div class="status-line">拖动画布创建大选框；当前图像为从原图一次性派生的 ${Number(q.rotationDeg).toFixed(1)}° 预览。${esc(image?.precisionLimit || '')}</div>`}</section>
      ${nonWb ? `<div class="spatial-right-pane" id="spatial-right-pane">${sideParamsPanel}<section class="work-card result-work-card is-spatial-result">${measurementResults()}</section></div>` : `${sideParamsPanel}${profileControls}<section class="work-card result-work-card">${measurementResults()}</section>`}</div>${wbConflictModalHtml()}${wbPairModalHtml()}</div>`;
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
    restoreSpatialView(view);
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
  const prism = window.createPrism({state, beginDrag, call, confirmWoundMigration, esc, $, render, showError, errorText, configureStats, toast, onShellChange: updateShell});
  const cck8 = typeof window.createCck8Controller === 'function' ? window.createCck8Controller({
    call,
    request,
    render,
    toast,
    showError,
    isNative: () => Boolean(typeof window !== 'undefined' && window.webkit?.messageHandlers?.labarchive),
    getProjectKey: () => state.project?.projectSessionId || state.project?.projectPath || state.project?.projectId || '',
    getProjectId: () => state.project?.projectId || '',
    onProjectUpdated: proj => { if (proj?.projectId) { state.project = proj; state.files = proj.files || state.files; } },
    openPrismResult: async out => {
      state.scene = 'data';
      state.project = await call('project.summary').catch(() => state.project);
      await prism.openTarget(out.graphId ? 'graph' : 'table', out.graphId || out.tableId, out.workspace);
      render();
      if (out.partialFailure || out.analysisOk === false || out.graphOk === false) {
        const detail = out.partialError || out.graphError || out.analysisError || '请检查表格数据后重试';
        toast(`已建数据表，但统计/绘图失败：${detail}`);
      } else {
        toast(`${out.skipped?'已跳过重复来源':out.reused?'已原位更新 Prism 表图':'已生成 Prism 数据表与图表'}：${out.tableName || 'CCK-8'}`);
      }
    },
  }) : null;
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
    const inputGrid = imageSource ? quantRowsHtml(quantImageRows(state.grid?.rows || [])) : gridHtml(state.grid, state.gridRole);
    const groups = (stats.groups || []).map(group => `<div class="metric-card"><div class="metric-label">${esc(group.name)} · n=${esc(group.n)}</div><div class="metric-value copy-text">${fmt(group.mean)} ± ${fmt(group.sd)}</div></div>`).join('');
    const anova = result.anova || {};
    const comparisons = result.multipleComparisons?.comparisons || [];
    const comparisonRows = comparisons.map(c => `<tr><td>${esc(c.groupA?.name || c.group1Name || c.group1 || '')} vs ${esc(c.groupB?.name || c.group2Name || c.group2 || '')}</td><td>${fmt(c.meanDifference ?? c.difference)}</td><td>${fmt(c.adjustedPValue ?? c.adjustedP)}</td></tr>`).join('');
    const statHead = result.method?.includes('anova') ? 'Prism 单因素 ANOVA' : '真实双样本 t 检验';
    const statCards = result.method?.includes('anova') ? `<div class="metric-grid cols-3"><div class="metric-card"><div class="metric-label">F (${esc(anova.dfBetween)}，${esc(anova.dfWithin)})</div><div class="metric-value copy-text">${fmt(values.fValue)}</div></div><div class="metric-card"><div class="metric-label">P 值</div><div class="metric-value copy-text">${humanP(values.pValue)}</div></div><div class="metric-card"><div class="metric-label">η²</div><div class="metric-value copy-text">${fmt(values.etaSquared)}</div></div></div>` :
      `<div class="metric-grid cols-3"><div class="metric-card"><div class="metric-label">t / df</div><div class="metric-value copy-text">${fmt(values.t)} / ${fmt(values.df)}</div></div><div class="metric-card"><div class="metric-label">P 值</div><div class="metric-value copy-text">${humanP(values.pValue)}</div></div><div class="metric-card"><div class="metric-label">均值差</div><div class="metric-value copy-text">${fmt(values.difference)}</div></div></div>`;
    return `<div class="work-content"><div class="work-grid"><section class="work-card"><h2 class="work-title">数据与统计</h2>${sourceTabs}${filters}
      <p class="work-muted">数据源：${imageSource ? 'gray_records.xlsx · ImageJ1 测量记录' : esc(state.grid?.path || '实验组/对照组工作簿')} · 仅编辑当前来源；更改后立即重算。</p>${inputGrid}</section>
      <aside class="work-card"><h3 class="work-title">${statHead}</h3>
        ${!imageSource && stats.summary?.groupCount === 2 ? `<label class="work-row work-muted"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="welch-toggle" ${stats.welch ? 'checked' : ''}> Welch 方差校正</label>` : ''}
        <div class="metric-grid cols-3">${groups}</div>${statCards}
        ${stats.error ? `<div class="error-line">${esc(stats.error.message || stats.error.reason)}；当前结果为空，不沿用旧 P 值。</div>` : ''}
        ${stats.svg || ''}
        ${result.method?.includes('anova') ? `<div class="analysis-details"><strong>组间两两比较（Holm 校正）</strong><table><thead><tr><th>组别</th><th>差值</th><th>调整后 P</th></tr></thead><tbody>${comparisonRows || '<tr><td colspan="3">无可报告比较</td></tr>'}</tbody></table></div>` : ''}
        <p class="status-line">${esc(result.methodLabel || result.method || '等待足够且同量纲的样本')}${result.engineProvenance ? ` · SciPy ${esc(result.engineProvenance.versions.scipy)}` : ''} · ${imageSource ? `模式 ${esc(stats.mode || '—')} · 指标 ${esc(stats.metric || '—')} · 时间点 ${esc(stats.timepoint || '—')}` : '数据由 editors/grid 读取；Prism / StatsEngine 重算。'}</p>
      </aside></div></div>`;
  }
  function fmt(value) { return value == null || !Number.isFinite(Number(value)) ? '—' : Number(value).toPrecision(7); }
  function cleanPaperDisplay(text) {
    return String(text == null ? '' : text)
      .replace(/P\s*=\s*P\s*=/g, 'P =')
      .replace(/([\u4e00-\u9fa5])(P\s*=)/g, '$1 $2')
      .replace(/P\s*=\s*(\d+\.\d{5,})/g, (_, num) => {
        const v = Number(num);
        if (!Number.isFinite(v)) return 'P = ' + num;
        return v < 0.0001 ? 'P < 0.0001' : `P = ${v.toFixed(4)}`;
      });
  }
  const drawerFocusState = { activeBackdrop: null, activeDrawer: null, previouslyFocused: null };
  function getDrawerFocusables(container) {
    if (!container?.querySelectorAll) return [];
    const sel = 'button:not([disabled]):not([hidden]), [href], input:not([disabled]):not([hidden]), select:not([disabled]):not([hidden]), textarea:not([disabled]):not([hidden]), [tabindex]:not([tabindex="-1"])';
    return Array.from(container.querySelectorAll(sel)).filter(el => {
      if (el.hidden || el.closest?.('[hidden]')) return false;
      if (typeof el.getBoundingClientRect === 'function' && typeof window !== 'undefined' && window.navigator) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) return false;
      }
      return true;
    });
  }
  function activateDrawerFocus(bgEl, drawerEl, fallbackTrigger = null) {
    const activeEl = typeof document !== 'undefined' ? document.activeElement : null;
    if (!drawerFocusState.activeBackdrop) {
      const candidate = (activeEl && activeEl !== document.body && !drawerEl?.contains?.(activeEl))
        ? activeEl : (fallbackTrigger || null);
      drawerFocusState.previouslyFocused = candidate;
    }
    drawerFocusState.activeBackdrop = bgEl;
    drawerFocusState.activeDrawer = drawerEl;
    const focusables = getDrawerFocusables(drawerEl);
    (focusables[0] || drawerEl)?.focus?.();
  }
  function releaseDrawerFocus(bgEl, restoreFocus = true) {
    if (drawerFocusState.activeBackdrop !== bgEl) return;
    const prev = drawerFocusState.previouslyFocused;
    drawerFocusState.activeBackdrop = null;
    drawerFocusState.activeDrawer = null;
    drawerFocusState.previouslyFocused = null;
    if (restoreFocus && prev && prev.isConnected !== false && typeof prev.focus === 'function') {
      prev.focus();
    }
  }
  function trapDrawerTab(event) {
    const bg = drawerFocusState.activeBackdrop;
    const drawer = drawerFocusState.activeDrawer;
    if (!bg || bg.hidden || !drawer) return false;
    const focusables = getDrawerFocusables(drawer);
    if (!focusables.length) return false;
    const first = focusables[0], last = focusables[focusables.length - 1];
    const cur = typeof document !== 'undefined' ? document.activeElement : null;
    if (event.shiftKey) {
      if (cur === first || !drawer.contains?.(cur)) {
        event.preventDefault();
        last.focus?.();
        return true;
      }
    } else {
      if (cur === last || !drawer.contains?.(cur)) {
        event.preventDefault();
        first.focus?.();
        return true;
      }
    }
    return false;
  }
  function openCloudDrawer() {
    closeUpdaterDrawer({ restoreFocus: false });
    const bg = $('cloud-drawer-bg'), drawer = $('cloud-drawer');
    if (!bg) return;
    bg.hidden = false;
    activateDrawerFocus(bg, drawer, $('cloud-badge'));
    cloudStatus($('cloud-panel'));
  }
  function closeCloudDrawer(opts = {}) {
    const bg = $('cloud-drawer-bg');
    if (!bg || bg.hidden) return;
    bg.hidden = true;
    releaseDrawerFocus(bg, opts.restoreFocus !== false);
  }
  const updaterState = {
    currentVersion: '0.8.6',
    build: '62',
    prefs: { autoCheckOnLaunch: true, skippedVersion: '', lastCheckedAt: null, lastKnownVersion: '' },
    lastCheck: null,
    phase: 'idle', // idle | checking | available | current | downloading | verifying | installing | offline | error
    progress: { phase: 'download', bytesReceived: 0, totalBytes: 0, percent: 0 },
    errorCode: '',
    errorMsg: '',
  };
  function updEl(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function updFmtMB(bytes) {
    const n = Number(bytes || 0);
    if (!(n > 0)) return '0.0';
    return (n / (1024 * 1024)).toFixed(1);
  }
  function updFmtTime(ts) {
    if (!ts) return '尚未检查';
    try {
      const d = new Date(Number(ts) > 1e12 ? Number(ts) : Number(ts) * 1000);
      if (Number.isNaN(d.getTime())) return '尚未检查';
      const pad = x => String(x).padStart(2, '0');
      return `${d.getMonth() + 1}月${d.getDate()}日 ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    } catch (_) {
      return '尚未检查';
    }
  }
  function updHumanError(code, fallback) {
    const map = {
      offline: '暂时无法连接 GitHub（请检查网络或系统代理设置）',
      checksum_mismatch: '更新包指纹校验失败，损坏文件已自动删除，请重试或前往 GitHub 手动下载。',
      checksum_missing: '缺少唯一的 SHA-256 校验文件，已中止自动更新。',
      signature_invalid: '新版应用签名校验未通过，已保留当前版本。',
      invalid_app: '更新包应用结构或版本不匹配，已保留当前版本。',
      unsafe_zip: '更新包包含不安全路径或链接，已拒绝安装。',
      unsafe_path: '缓存或目标路径异常，已拒绝安装。',
      app_dir_not_writable: '当前应用所在目录为只读，无法自动替换；请移至「应用程序」文件夹后重试，或手动下载安装。',
      url_denied: '更新地址不在 GitHub 官方白名单内，已拦截。',
      asset_missing: '未能找到唯一的 macOS 更新包，请前往 GitHub 发布页查看。',
      cancelled: '已取消下载。',
      busy: '正在检查或下载更新，请稍候。',
    };
    return map[code] || (fallback && !/traceback|errno|exception/i.test(String(fallback)) ? String(fallback) : '更新遇到问题，请稍后重试或前往 GitHub 发布页手动安装。');
  }
  function updSyncBadge() {
    const btn = $('btn-update'), dot = $('update-dot'), lbl = $('update-btn-label');
    if (!btn) return;
    const avail = !!(updaterState.lastCheck?.updateAvailable && !updaterState.lastCheck?.skipped);
    const ver = updaterState.lastCheck?.latestVersion || '';
    btn.classList?.toggle?.('has-update', avail);
    if (dot) dot.hidden = !avail;
    if (lbl) lbl.textContent = avail && ver ? `v${ver}` : '更新';
    btn.title = avail && ver ? `发现新版本 v${ver}，点击查看详情` : '检查软件更新';
  }
  function updAppendNotes(container, rawNotes) {
    const txt = String(rawNotes || '').replace(/\r\n/g, '\n').trim();
    if (!txt) {
      container.appendChild(updEl('p', '', '该版本未附带更新说明。'));
      return;
    }
    let listEl = null;
    for (const rawLine of txt.split('\n')) {
      const line = rawLine.trim();
      if (!line) { listEl = null; continue; }
      if (/^#{1,4}\s+/.test(line)) {
        listEl = null;
        container.appendChild(updEl('h4', '', line.replace(/^#{1,4}\s+/, '')));
      } else if (/^[-*•]\s+/.test(line)) {
        if (!listEl) {
          listEl = updEl('ul');
          container.appendChild(listEl);
        }
        listEl.appendChild(updEl('li', '', line.replace(/^[-*•]\s+/, '')));
      } else {
        listEl = null;
        container.appendChild(updEl('p', '', line));
      }
    }
  }
  function updProgressCaptionText() {
    const p = updaterState.progress || {};
    const pct = Math.max(0, Math.min(100, Math.round(Number(p.percent || 0))));
    const rec = Number(p.bytesReceived || 0), tot = Number(p.totalBytes || 0);
    if (updaterState.phase === 'verifying') return '正在核对防篡改指纹（SHA-256）并校验签名完整性…';
    if (updaterState.phase === 'installing') return '已自动备份旧版，正在切换新版并重启…';
    if (tot > 0) return `正在下载 ${pct}% · ${updFmtMB(rec)} / ${updFmtMB(tot)} MB`;
    if (rec > 0) return `正在下载 ${updFmtMB(rec)} MB…`;
    return '正在连接 GitHub 下载服务器…';
  }
  function updRenderPanel() {
    updSyncBadge();
    const panel = $('updater-panel');
    if (!panel || typeof document.createElement !== 'function') return;
    panel.textContent = '';

    // 1. Current version card
    const topCard = updEl('section', 'ps63-upd-card');
    const topRow = updEl('div', 'ps63-upd-row');
    const verBox = updEl('div');
    verBox.appendChild(updEl('div', 'ps63-upd-ver-title', `当前版本：v${updaterState.currentVersion} · 构建 ${updaterState.build}`));
    verBox.appendChild(updEl('div', 'ps63-upd-meta', `上次检查：${updFmtTime(updaterState.prefs?.lastCheckedAt)}`));
    const busy = ['checking', 'downloading', 'verifying', 'installing'].includes(updaterState.phase);
    const checkBtn = updEl('button', 'btn btn-sm', updaterState.phase === 'checking' ? '检查中…' : '立即检查');
    checkBtn.type = 'button';
    checkBtn.id = 'btn-updater-check';
    checkBtn.disabled = busy;
    checkBtn.addEventListener('click', () => { updaterCheckNow({ silent: false }); });
    topRow.appendChild(verBox);
    topRow.appendChild(checkBtn);
    topCard.appendChild(topRow);
    panel.appendChild(topCard);

    // 2. Status card
    const lc = updaterState.lastCheck;
    const ph = updaterState.phase;
    if (ph === 'checking') {
      const c = updEl('section', 'ps63-upd-card');
      c.appendChild(updEl('div', 'ps63-progress-caption', '正在向 GitHub 查询最新版本…'));
      panel.appendChild(c);
    } else if (ph === 'downloading' || ph === 'verifying' || ph === 'installing') {
      const c = updEl('section', 'ps63-upd-card is-available');
      const head = updEl('div', 'ps63-upd-row');
      head.appendChild(updEl('div', 'ps63-upd-ver-title', lc?.latestVersion ? `正在更新至 v${lc.latestVersion}` : '正在更新软件'));
      head.appendChild(updEl('span', 'ps63-upd-badge', ph === 'downloading' ? '下载中' : (ph === 'verifying' ? '安全校验' : '切换重启')));
      c.appendChild(head);

      const steps = updEl('div', 'ps63-steps');
      const sIdx = ph === 'downloading' ? 0 : (ph === 'verifying' ? 1 : 2);
      ['1 下载安装包', '2 指纹与签名', '3 备份并重启'].forEach((label, i) => {
        const cls = i < sIdx ? 'ps63-step is-done' : (i === sIdx ? 'ps63-step is-active' : 'ps63-step');
        steps.appendChild(updEl('div', cls, label));
      });
      c.appendChild(steps);

      const track = updEl('div', 'ps63-progress-track');
      const fill = updEl('div', 'ps63-progress-fill');
      fill.id = 'updater-progress-fill';
      const pct = ph === 'downloading' ? Math.max(0, Math.min(100, Math.round(Number(updaterState.progress?.percent || 0)))) : 100;
      fill.style.width = `${pct}%`;
      track.appendChild(fill);
      c.appendChild(track);

      const cap = updEl('div', 'ps63-progress-caption', updProgressCaptionText());
      cap.id = 'updater-progress-caption';
      c.appendChild(cap);

      if (ph === 'downloading') {
        const acts = updEl('div', 'ps63-upd-actions');
        const cancelBtn = updEl('button', 'btn btn-sm', '取消下载');
        cancelBtn.type = 'button';
        cancelBtn.id = 'btn-updater-cancel';
        cancelBtn.addEventListener('click', () => { updaterCancelDownload(); });
        acts.appendChild(cancelBtn);
        c.appendChild(acts);
      }
      panel.appendChild(c);
    } else if (ph === 'available' && lc?.updateAvailable) {
      const c = updEl('section', 'ps63-upd-card is-available');
      const head = updEl('div', 'ps63-upd-row');
      const left = updEl('div');
      left.style.display = 'flex';
      left.style.alignItems = 'center';
      left.style.gap = '8px';
      left.appendChild(updEl('span', 'ps63-upd-badge', '发现新版本'));
      left.appendChild(updEl('span', 'ps63-upd-ver-title', `v${lc.latestVersion}`));
      head.appendChild(left);
      if (Number(lc.size) > 0) head.appendChild(updEl('span', 'ps63-upd-meta', `${updFmtMB(lc.size)} MB`));
      c.appendChild(head);

      const notes = updEl('div', 'ps63-upd-notes');
      notes.id = 'updater-notes';
      updAppendNotes(notes, lc.notes);
      c.appendChild(notes);

      const acts = updEl('div', 'ps63-upd-actions');
      const dlBtn = updEl('button', 'btn btn-primary btn-sm', '立即下载并更新');
      dlBtn.type = 'button';
      dlBtn.id = 'btn-updater-download';
      dlBtn.addEventListener('click', () => { updaterStartDownload(); });
      const skipBtn = updEl('button', 'btn btn-sm', '跳过此版本');
      skipBtn.type = 'button';
      skipBtn.id = 'btn-updater-skip';
      skipBtn.addEventListener('click', () => { updaterSkipVersion(lc.latestVersion); });
      acts.appendChild(dlBtn);
      acts.appendChild(skipBtn);
      c.appendChild(acts);
      panel.appendChild(c);
    } else if (ph === 'offline') {
      const c = updEl('section', 'ps63-upd-card is-offline');
      const row = updEl('div', 'ps63-upd-row');
      row.appendChild(updEl('span', 'ps63-upd-badge is-warn', '离线 / 网络受限'));
      c.appendChild(row);
      c.appendChild(updEl('div', 'ps63-progress-caption', '暂时无法连接 GitHub（请检查网络或系统代理设置）'));
      const acts = updEl('div', 'ps63-upd-actions');
      const retryBtn = updEl('button', 'btn btn-sm', '重新检查');
      retryBtn.type = 'button';
      retryBtn.addEventListener('click', () => { updaterCheckNow({ silent: false }); });
      acts.appendChild(retryBtn);
      c.appendChild(acts);
      panel.appendChild(c);
    } else if (ph === 'error') {
      const c = updEl('section', 'ps63-upd-card is-error');
      c.appendChild(updEl('div', 'ps63-upd-ver-title', updaterState.errorCode === 'cancelled' ? '已取消下载' : '更新未能完成'));
      c.appendChild(updEl('div', 'ps63-progress-caption', updHumanError(updaterState.errorCode, updaterState.errorMsg)));
      if (lc?.updateAvailable) {
        const acts = updEl('div', 'ps63-upd-actions');
        const backBtn = updEl('button', 'btn btn-sm', '返回新版本详情');
        backBtn.type = 'button';
        backBtn.addEventListener('click', () => { updaterState.phase = 'available'; updRenderPanel(); });
        acts.appendChild(backBtn);
        c.appendChild(acts);
      }
      panel.appendChild(c);
    } else if (ph === 'current') {
      const c = updEl('section', 'ps63-upd-card is-current');
      const row = updEl('div', 'ps63-upd-row');
      const left = updEl('div');
      left.style.display = 'flex';
      left.style.alignItems = 'center';
      left.style.gap = '8px';
      left.appendChild(updEl('span', 'ps63-upd-ok-icon', '✓'));
      left.appendChild(updEl('span', 'ps63-progress-caption', lc?.skipped && lc?.latestVersion ? `已跳过版本 v${lc.latestVersion}` : '当前已是最新版本，无需更新'));
      row.appendChild(left);
      if (lc?.skipped && updaterState.prefs?.skippedVersion) {
        const unskip = updEl('button', 'btn btn-sm', '恢复提示');
        unskip.type = 'button';
        unskip.addEventListener('click', () => { updaterSkipVersion(''); });
        row.appendChild(unskip);
      }
      c.appendChild(row);
      panel.appendChild(c);
    } else {
      const c = updEl('section', 'ps63-upd-card');
      c.appendChild(updEl('div', 'ps63-progress-caption', '点击「立即检查」核对 GitHub 最新正式版本。'));
      if (updaterState.prefs?.skippedVersion) {
        const row = updEl('div', 'ps63-upd-row');
        row.appendChild(updEl('span', 'ps63-upd-meta', `当前已跳过版本：v${updaterState.prefs.skippedVersion}`));
        const unskip = updEl('button', 'btn btn-sm', '清除跳过');
        unskip.type = 'button';
        unskip.addEventListener('click', () => { updaterSkipVersion(''); });
        row.appendChild(unskip);
        c.appendChild(row);
      }
      panel.appendChild(c);
    }

    // 3. Security & rollback trust summary card
    const trustCard = updEl('section', 'ps63-upd-card w3-upd-trust-card');
    trustCard.id = 'updater-trust-card';
    trustCard.appendChild(updEl('div', 'w3-upd-trust-title', '安全校验与回滚保障'));
    const trustList = updEl('ul', 'w3-upd-trust-list');
    [
      ['SHA-256 指纹与签名核验', '安装包仅从官方 GitHub Releases 获取，校验不通过自动清除损坏文件。'],
      ['旧版自动备份与原子回滚', '切换前自动备份当前版本副本，若新版启动异常将自动恢复旧版。'],
      ['离线静默检查不打扰', '无网络或受代理限制时启动检查静默跳过，本地定量与作图全程离线可用。'],
    ].forEach(([headTxt, descTxt]) => {
      const li = updEl('li', 'w3-upd-trust-item');
      li.appendChild(updEl('strong', '', headTxt));
      li.appendChild(updEl('span', '', descTxt));
      trustList.appendChild(li);
    });
    trustCard.appendChild(trustList);
    trustCard.appendChild(updEl('div', 'w3-upd-trust-foot', '发布通道：GitHub Releases（HTTPS 校验 · 代码签名 · 原子交换）'));
    panel.appendChild(trustCard);

    // 4. Sync static preferences footer checkbox
    const autoChk = $('updater-auto-check');
    if (autoChk) autoChk.checked = updaterState.prefs?.autoCheckOnLaunch !== false;
    // Keep keyboard focus inside the updater drawer if a re-render replaced the focused control.
    const updBg = $('updater-drawer-bg'), updDrawer = $('updater-drawer');
    if (updBg && !updBg.hidden && updDrawer) {
      const cur = typeof document !== 'undefined' ? document.activeElement : null;
      if (!cur || cur === document.body || !updDrawer.contains?.(cur)) {
        const focusables = getDrawerFocusables(updDrawer);
        (focusables[0] || updDrawer)?.focus?.();
      }
    }
  }
  let updaterActionEpoch = 0;
  const UPDATER_BUSY_PHASES = new Set(['checking', 'downloading', 'verifying', 'installing']);
  window.__labUpdaterProgress = evt => {
    if (!evt || typeof evt !== 'object') return;
    ++updaterActionEpoch;
    updaterState.progress = {
      phase: evt.phase || 'download',
      bytesReceived: Number(evt.bytesReceived || 0),
      totalBytes: Number(evt.totalBytes || 0),
      percent: Number(evt.percent || 0),
    };
    const nextPhase = evt.phase === 'verify' ? 'verifying' : (evt.phase === 'install' ? 'installing' : 'downloading');
    if (updaterState.phase !== nextPhase) {
      updaterState.phase = nextPhase;
      updRenderPanel();
      return;
    }
    const fill = $('updater-progress-fill'), cap = $('updater-progress-caption');
    if (fill) fill.style.width = `${Math.max(0, Math.min(100, Math.round(updaterState.progress.percent)))}%`;
    if (cap) cap.textContent = updProgressCaptionText();
    if (!fill && !$('updater-drawer-bg')?.hidden) updRenderPanel();
  };
  async function updaterRefreshStatus() {
    const startEpoch = updaterActionEpoch;
    try {
      const st = await request('updater.status');
      if (st?.currentVersion) updaterState.currentVersion = st.currentVersion;
      if (st?.build) updaterState.build = String(st.build);
      if (st?.prefs) updaterState.prefs = { ...updaterState.prefs, ...st.prefs };
      // Never let a stale status poll clobber an active user-initiated check/download/cancel/skip transition.
      if (startEpoch !== updaterActionEpoch || UPDATER_BUSY_PHASES.has(updaterState.phase)) {
        return st;
      }
      if (st?.lastCheck) updaterState.lastCheck = st.lastCheck;
      if (st?.state === 'available' && st?.lastCheck?.updateAvailable) updaterState.phase = 'available';
      else if (st?.state === 'current') updaterState.phase = 'current';
      else if (UPDATER_BUSY_PHASES.has(st?.state)) updaterState.phase = st.state;
      updRenderPanel();
      return st;
    } catch (_) {
      return null;
    }
  }
  async function updaterCheckNow({ silent = false } = {}) {
    if (UPDATER_BUSY_PHASES.has(updaterState.phase)) return null;
    ++updaterActionEpoch;
    if (!silent) {
      updaterState.phase = 'checking';
      updaterState.errorCode = '';
      updaterState.errorMsg = '';
      updRenderPanel();
    }
    let releaseObj = null;
    let hostUnavailable = false;
    try {
      const hostRes = await request('host.updaterCheck');
      if (hostRes && Object.prototype.hasOwnProperty.call(hostRes, 'release')) {
        releaseObj = hostRes.release;
      } else {
        hostUnavailable = true;
      }
    } catch (err) {
      const code = err?.code || err?.reason || '';
      if (silent) return null;
      if (code === 'offline' || /network|offline|timed?\s*out|连接|网络/i.test(String(err?.message || ''))) {
        updaterState.phase = 'offline';
        updaterState.errorCode = 'offline';
        updRenderPanel();
        return null;
      }
      if (code === 'method_not_allowed' || !err?.code) {
        hostUnavailable = true;
      } else {
        updaterState.phase = 'error';
        updaterState.errorCode = code;
        updaterState.errorMsg = err?.message || '';
        updRenderPanel();
        return null;
      }
    }
    if (silent && hostUnavailable) return null;
    try {
      const res = await request('updater.check', releaseObj ? { release: releaseObj } : {});
      updaterState.lastCheck = res;
      updaterState.prefs = { ...updaterState.prefs, lastCheckedAt: Math.floor(Date.now() / 1000) };
      if (res?.updateAvailable && !res?.skipped) updaterState.phase = 'available';
      else updaterState.phase = 'current';
      updRenderPanel();
      return res;
    } catch (err) {
      if (silent) return null;
      const code = err?.code || '';
      updaterState.phase = code === 'offline' ? 'offline' : 'error';
      updaterState.errorCode = code;
      updaterState.errorMsg = err?.message || '';
      updRenderPanel();
      return null;
    }
  }
  async function updaterStartDownload() {
    if (!updaterState.lastCheck?.updateAvailable) return;
    ++updaterActionEpoch;
    updaterState.phase = 'downloading';
    updaterState.progress = { phase: 'download', bytesReceived: 0, totalBytes: Number(updaterState.lastCheck?.size || 0), percent: 0 };
    updaterState.errorCode = '';
    updaterState.errorMsg = '';
    updRenderPanel();
    try {
      const dl = await request('host.updaterDownload');
      if (!dl?.zipPath || !dl?.checksumPath) throw Object.assign(new Error('下载返回缺少校验文件'), { code: 'checksum_missing' });
      updaterState.phase = 'verifying';
      updRenderPanel();
      await request('updater.verify_and_stage', { zipPath: dl.zipPath, checksumPath: dl.checksumPath });
      updaterState.phase = 'installing';
      updRenderPanel();
      const applied = await request('updater.apply', {});
      if (applied?.launched) {
        await request('host.updaterRelaunchAfterStage');
      }
    } catch (err) {
      const code = err?.code || err?.reason || '';
      if (code === 'cancelled') {
        updaterState.phase = updaterState.lastCheck?.updateAvailable ? 'available' : 'idle';
        updaterState.errorCode = 'cancelled';
        updRenderPanel();
        return;
      }
      updaterState.phase = code === 'offline' ? 'offline' : 'error';
      updaterState.errorCode = code;
      updaterState.errorMsg = err?.message || '';
      updRenderPanel();
    }
  }
  async function updaterCancelDownload() {
    ++updaterActionEpoch;
    try { await request('host.updaterCancel'); } catch (_) {}
    updaterState.phase = updaterState.lastCheck?.updateAvailable ? 'available' : 'idle';
    updRenderPanel();
    toast('已取消下载');
  }
  async function updaterSkipVersion(ver) {
    ++updaterActionEpoch;
    try {
      const saved = await request('updater.prefs', { skippedVersion: ver || '' });
      updaterState.prefs = { ...updaterState.prefs, ...saved };
      if (updaterState.lastCheck) {
        if (ver && updaterState.lastCheck.latestVersion === ver) {
          updaterState.lastCheck = { ...updaterState.lastCheck, skipped: true, updateAvailable: false };
          updaterState.phase = 'current';
        } else if (!ver) {
          updaterState.phase = 'idle';
        }
      }
      updRenderPanel();
      toast(ver ? `已跳过版本 v${ver}` : '已恢复版本更新提示');
    } catch (err) {
      toast('设置未保存：' + (err?.message || err), 'err');
    }
  }
  function openUpdaterDrawer() {
    closeCloudDrawer({ restoreFocus: false });
    const bg = $('updater-drawer-bg'), drawer = $('updater-drawer');
    if (!bg) return;
    bg.hidden = false;
    updRenderPanel();
    activateDrawerFocus(bg, drawer, $('btn-update'));
    updaterRefreshStatus();
  }
  function closeUpdaterDrawer(opts = {}) {
    const bg = $('updater-drawer-bg');
    if (!bg || bg.hidden) return;
    bg.hidden = true;
    releaseDrawerFocus(bg, opts.restoreFocus !== false);
  }
  async function updaterSilentLaunchCheck() {
    const st = await updaterRefreshStatus();
    if (!st || st.prefs?.autoCheckOnLaunch !== true) return;
    if (st.state && st.state !== 'idle' && st.state !== 'current') return;
    await updaterCheckNow({ silent: true });
  }
  function sanitizeCloudErrorMessage(err) {
    const raw = typeof err === 'string' ? err : String(err?.message || '');
    if (!raw.trim() || /TypeError|ReferenceError|SyntaxError|Cannot read propert|undefined is not|null is not/i.test(raw)) {
      return '读取云同步状态时遇到数据格式异常，本地项目数据安全无损，请点击重新检测。';
    }
    return raw;
  }
  async function cloudStatus(panel) {
    const badge = $('cloud-badge'), project = state.project?.projectPath;
    if (!badge || !project) return;
    const keepFocusInDrawer = () => {
      const drawer = $('cloud-drawer'), bg = $('cloud-drawer-bg');
      if (!drawer || !bg || bg.hidden) return;
      const cur = typeof document !== 'undefined' ? document.activeElement : null;
      if (!cur || cur === document.body || !drawer.contains?.(cur)) {
        const focusables = getDrawerFocusables(drawer);
        (focusables[0] || drawer)?.focus?.();
      }
    };
    try {
      const raw = await request('cloud.status');
      if (project !== state.project?.projectPath) return;
      if (!raw || typeof raw !== 'object' || (!('provider' in raw) && !('webdav' in raw) && !('conflicts' in raw))) {
        throw new Error('云同步状态返回格式不完整');
      }
      const s = raw;
      const cfg = (s?.webdav && typeof s.webdav === 'object') ? s.webdav : {};
      const conflicts = Array.isArray(s?.conflicts) ? s.conflicts : [];
      const placeholders = Array.isArray(s?.placeholders) ? s.placeholders : [];
      const providers = Array.isArray(s?.providers) ? s.providers : [];
      const warnings = conflicts.length + placeholders.length;
      badge.classList?.toggle('is-warn', warnings > 0);
      badge.textContent = warnings ? `☁️ 云同步 · 冲突(${warnings})` : (s.provider ? `☁️ ${s.provider}` : (cfg.url ? '☁️ WebDAV' : '☁️ 云同步'));
      badge.title = '打开云同步与备份抽屉';
      if (!panel?.isConnected) return;
      const button = (id, label, primary = false) => `<button type="button" class="btn ${primary?'btn-primary':''}" data-cloud="${id}">${label}</button>`;
      panel.innerHTML = `<section class="work-card">
        <div class="work-row"><h3 class="work-title">系统云盘</h3>${button('refresh','重新检测')}</div>
        <p>${esc(s.provider || '项目位于本机')} · ${conflicts.length} 个冲突副本 · ${placeholders.length} 个待下载</p>
        <div class="file-list">${conflicts.map(p=>`<div>${esc(p)}</div>`).join('')}
        ${placeholders.map((p,i)=>`<div>${esc(p)} ${button('hydrate-'+i,'请求下载')}</div>`).join('')}</div>
        <p class="work-muted">由云盘客户端自动同步。复制后会完整保留本机原件作备份，下次请直接打开云盘里的新项目文件夹继续工作。</p>
        ${providers.length ? `<select aria-label="目标云盘">${providers.map(d=>`<option value="${esc(d?.path || '')}">${esc(d?.name || d?.path || '云盘')}</option>`).join('')}</select> ${button('copy','复制到云盘')}` : '未检测到云盘，请先在系统中登录云盘客户端。'}
        </section><section class="work-card"><h3 class="work-title">WebDAV 手动同步</h3>
        <p class="work-muted">使用项目专属目录。密码只存入本机钥匙串。局域网 HTTP 会明文传输，请优先使用 HTTPS。</p>
        <div class="w3-field-group"><label class="w3-field-label" for="cloud-webdav-url">WebDAV 地址</label><input id="cloud-webdav-url" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" aria-label="服务器地址" placeholder="https://服务器/项目/" value="${esc(cfg.url||'')}"></div>
        <div class="w3-field-group"><label class="w3-field-label" for="cloud-webdav-user">用户名</label><input id="cloud-webdav-user" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" aria-label="用户名" placeholder="用户名" value="${esc(cfg.username||'')}"></div>
        <div class="w3-field-group"><label class="w3-field-label" for="cloud-webdav-pass">密码</label><div class="w3-pass-wrap"><input id="cloud-webdav-pass" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" aria-label="密码" type="password" placeholder="仅存入本机钥匙串"><button type="button" class="btn btn-ghost btn-xs w3-pass-toggle" id="btn-cloud-pass-toggle" data-cloud-pass-toggle="1" aria-pressed="false" aria-label="显示密码">显示</button></div></div>
        <div class="work-actions">${button('test','测试连接')}${button('configure','验证并保存')}${cfg.url ? button('forget','移除配置') : ''}</div>
        <p>${cfg.lastSync ? '上次同步 '+new Date(cfg.lastSync*1000).toLocaleString() : '尚未同步'} · 冲突时保留本地并另存远端副本</p>
        <div class="work-actions"><select id="cloud-mode" aria-label="同步方向"><option value="both">双向同步</option><option value="push">仅推送</option><option value="pull">仅拉取</option></select>
        ${button('preview','预览变更')}${button('sync','执行同步',true)}</div></section>
        <pre role="status" style="grid-column:1/-1;white-space:pre-wrap;overflow-wrap:anywhere"></pre>`;
      const out = panel.querySelector('pre'), mode = $('cloud-mode');
      const url = $('cloud-webdav-url'), username = $('cloud-webdav-user'), password = $('cloud-webdav-pass');
      const run = panel.querySelector('[data-cloud="sync"]'), preview = panel.querySelector('[data-cloud="preview"]');
      let token;
      const reset = () => {
        token = null;
        if (run) run.disabled = true;
        if (preview) preview.disabled = !cfg.url || cfg.url !== (url?.value || '') || cfg.username !== (username?.value || '') || !!(password?.value || '');
        if (out) out.textContent = '';
      };
      panel.oninput = reset;
      reset();
      keepFocusInDrawer();
      panel.onclick = async e => {
        const toggleBtn = e.target.closest?.('[data-cloud-pass-toggle]');
        if (toggleBtn && password) {
          const showing = password.type === 'password';
          password.type = showing ? 'text' : 'password';
          toggleBtn.textContent = showing ? '隐藏' : '显示';
          toggleBtn.setAttribute('aria-pressed', String(showing));
          toggleBtn.setAttribute('aria-label', showing ? '隐藏密码' : '显示密码');
          return;
        }
        const op = e.target.closest?.('[data-cloud]')?.dataset.cloud;
        if (!op || panel.inert || project !== state.project?.projectPath) return;
        panel.inert = true;
        if (out) out.textContent = '正在处理…';
        try {
          let message = '';
          if (op === 'copy') {
            const result = await request('cloud.migrate', {destination:panel.querySelector('select').value});
            message = '已校验副本。复制后会完整保留本机原件作备份，下次请直接打开云盘里的新项目文件夹继续工作：'+result.path;
          } else if (op.startsWith('hydrate-')) {
            await request('cloud.hydrate',{path:placeholders[Number(op.slice(8))]});
            message = '已请求下载，稍后请重新检测。';
          } else if (op === 'test' || op === 'configure') {
            const params = {url:url.value, username:username.value, password:password.value};
            password.value = '';
            if (op === 'test') await request('cloud.webdav.test', params);
            else await request('cloud.webdav.configure', params);
            if (op === 'test') { if (out) out.textContent = '连接成功'; return; }
            message = '配置已保存';
          } else if (op === 'forget') {
            await request('cloud.webdav.configure',{forget:true});
            message = '已移除配置与本机凭据';
          } else if (op === 'preview' || op === 'sync') {
            const flush=await window.__flushBeforeProjectSwitch();
            if (!flush.ok) throw Error(flush.error);
            if (op==='sync') document.body.inert=true;
            const result = op === 'preview' ? await request('cloud.webdav.preview',{mode:mode.value})
              : await request('cloud.webdav.sync',{mode:mode.value,token});
            const labels = {push:'上传',pull:'下载',conflict:'另存冲突副本',skip:'跳过'};
            const changes = Array.isArray(result?.changes) ? result.changes : [];
            const lines = changes.map(c=>(labels[c?.action]||c?.action||'变更')+'  '+(c?.saved||c?.path||'')).join('\n');
            if (op === 'preview') {
              token = result?.token;
              if (run) run.disabled = false;
              if (out) out.textContent = lines || '内容一致，可执行同步以记录基线。';
              return;
            }
            const pulled = changes.some(c => c?.action === 'pull' || c?.action === 'conflict');
            if (pulled && state.project?.projectPath) {
              try {
                const reloaded = await request('project.reload_current');
                if (reloaded?.projectId) acceptProject(reloaded);
                await prism.load?.().catch(() => {});
                await cck8?.load?.().catch(() => {});
                message = '同步完成，已自动重载最新项目数据。\n' + lines;
              } catch (_) {
                message = '同步完成，下载后请重新打开项目。\n' + lines;
              }
            } else {
              message = '同步完成。\n' + lines;
            }
          }
          document.body.inert=false;
          await cloudStatus(panel);
          const nextOut = panel.querySelector('pre');
          if (nextOut) nextOut.textContent = message;
        } catch (error) { reset(); if (out) out.textContent = sanitizeCloudErrorMessage(error); }
        finally { panel.inert = false;document.body.inert=false; }
      };
    } catch (error) {
      badge.classList?.toggle('is-warn', true);
      badge.textContent = '☁️ 云同步 · 检测失败';
      if (panel?.isConnected) {
        const msg = sanitizeCloudErrorMessage(error);
        panel.innerHTML = `<section class="work-card w3-cloud-err-card" role="alert">
          <h3 class="work-title">云同步状态暂时不可用</h3>
          <p class="work-muted">${esc(msg)}</p>
          <div class="work-actions"><button type="button" class="btn btn-sm" id="btn-cloud-retry" data-cloud-retry="1">重新检测</button></div>
        </section>`;
        panel.onclick = e => {
          if (e.target.closest?.('[data-cloud-retry]')) cloudStatus(panel);
        };
        keepFocusInDrawer();
      }
    }
  }

  async function refreshAll() {
    if (!state.project) return;
    state.project = await call('project.summary');
    state.files = state.project.files || [];
    if (state.scene === 'data') return refreshActiveScene();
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
    const refreshOverlay=()=>{
      if(!frame.isConnected || state.scene!=='wb')return;
      if(state.quant.mode==='wb')render();
      else renderWB(false,true);
    };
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
      const rect = img.getBoundingClientRect();
      const geometry = imagePreviewGeometry();
      if (!(rect.width > 0 && rect.height > 0 && geometry.width > 0 && geometry.height > 0)) {
        state.dragging = null;
        return;
      }
      const overlay = $('roi-overlay'), previous = overlay?.style.cssText;
      const handleEl = event.target?.closest?.('[data-roi-handle]');
      if (handleEl && state.roi && state.quant.mode !== 'wb') {
        event.stopPropagation();
        const dir = handleEl.dataset.roiHandle;
        const startRoi = { ...state.roi };
        if (!beginDrag(event, frame, committed => {
          if (!committed && overlay) overlay.style.cssText = previous;
          state.dragging = null;
        })) return;
        state.dragging = { id: event.pointerId, resizeHandle: dir, startRoi, rect, startX: event.clientX, startY: event.clientY, currentX: event.clientX, currentY: event.clientY };
        return;
      }
      if (state.quant.tool === 'scale-line') {
        const pt = imagePoint(event);
        if (!pt) return;
        if (!beginDrag(event, frame, () => { state.dragging = null; })) return;
        state.quant.scaleLine = { x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y, pixelLen: 0, popoverOpen: false, knownLength: state.quant.scaleLine?.knownLength ?? 100, unit: state.quant.scaleLine?.unit || 'um' };
        state.dragging = { id: event.pointerId, scaleLineMode: true, rect, startX: event.clientX, startY: event.clientY, currentX: event.clientX, currentY: event.clientY, startPt: pt };
        paintScaleLinePreview(pt.x, pt.y, pt.x, pt.y);
        return;
      }
      if (state.quant.mode === 'transwell' && ['add-point', 'del-point'].includes(state.quant.tool)) return;
      if (state.quant.mode === 'wound' && state.quant.tool === 'polygon') return;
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
      if (state.dragging.scaleLineMode) {
        const pt = imagePoint(event);
        if (pt && state.quant.scaleLine) {
          state.quant.scaleLine.x2 = pt.x;
          state.quant.scaleLine.y2 = pt.y;
          state.quant.scaleLine.pixelLen = Math.hypot(pt.x - state.quant.scaleLine.x1, pt.y - state.quant.scaleLine.y1);
          paintScaleLinePreview(state.quant.scaleLine.x1, state.quant.scaleLine.y1, pt.x, pt.y);
        }
        return;
      }
      if (state.dragging.resizeHandle) {
        const d = state.dragging, r = d.rect, geometry = imagePreviewGeometry(), ov = $('roi-overlay');
        if (ov && r.width > 0 && r.height > 0 && geometry.width > 0 && geometry.height > 0) {
          const dx = (event.clientX - d.startX) * geometry.width / r.width;
          const dy = (event.clientY - d.startY) * geometry.height / r.height;
          let x0 = d.startRoi.x, y0 = d.startRoi.y, x1 = d.startRoi.x + d.startRoi.width, y1 = d.startRoi.y + d.startRoi.height;
          if (d.resizeHandle.includes('w')) x0 = Math.max(0, Math.min(x1 - 6, Math.round(x0 + dx)));
          if (d.resizeHandle.includes('e')) x1 = Math.min(geometry.width, Math.max(x0 + 6, Math.round(x1 + dx)));
          if (d.resizeHandle.includes('n')) y0 = Math.max(0, Math.min(y1 - 6, Math.round(y0 + dy)));
          if (d.resizeHandle.includes('s')) y1 = Math.min(geometry.height, Math.max(y0 + 6, Math.round(y1 + dy)));
          d.nextRoi = { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
          ov.style.left = `${x0 / geometry.width * 100}%`;
          ov.style.top = `${y0 / geometry.height * 100}%`;
          ov.style.width = `${(x1 - x0) / geometry.width * 100}%`;
          ov.style.height = `${(y1 - y0) / geometry.height * 100}%`;
          ov.style.display = 'block';
        }
        return;
      }
      paintRoiPreview(img);
    });
    frame.addEventListener('pointerup', async event => {
      if (state.dragging?.id !== event.pointerId) return;
      const drag = state.dragging;
      endDrag(event);
      if (drag.scaleLineMode) {
        const pt = imagePoint(event) || { x: state.quant.scaleLine?.x2 ?? drag.startPt.x, y: state.quant.scaleLine?.y2 ?? drag.startPt.y };
        const x1 = drag.startPt.x, y1 = drag.startPt.y, x2 = pt.x, y2 = pt.y;
        const len = Math.hypot(x2 - x1, y2 - y1);
        if (len < 3) {
          state.quant.scaleLine = null;
          refreshOverlay();
          toast('请拖动至少 3 px 以量取显微镜标尺');
          return;
        }
        state.quant.scaleLine = {
          x1, y1, x2, y2, pixelLen: len, popoverOpen: true,
          knownLength: state.quant.scaleLine?.knownLength ?? 100,
          unit: state.quant.scaleLine?.unit || 'um',
        };
        refreshOverlay();
        setTimeout(() => $('scale-known-length')?.focus?.({preventScroll:true}), 20);
        return;
      }
      if (drag.resizeHandle) {
        if (!drag.nextRoi || openingImage || rotationJob) return;
        return spatialEdit(()=>applyRegion({...roiSnapshot(),roi:drag.nextRoi}));
      }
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
      if(state.quant.mode!=='wb')return spatialEdit(()=>applyRegion({...roiSnapshot(),roi}));
      try {
        await call('image.roi',roi);
        if(epoch!==imageEpoch||rotationJob)return;
        state.roi=roi;
        snapshotModeImage();
        render();await refreshProfile();render();
      }catch(error){showError(error);}
    });
    frame.addEventListener('click', async event => {
      if (rotationJob || openingImage) return;
      if (state.quant.mode === 'wound' && state.quant.tool === 'polygon') {
        const point = imagePoint(event);
        if (!point) return;
        const prior = state.quant.points || [];
        if (prior.length >= 3 && Math.hypot(point.x - prior[0].x, point.y - prior[0].y) <= 3) {
          await closePolygon();
        } else {
          pushRoiUndo();
          state.quant.polygonRoiId=null;
          state.quant.points = [...prior, { x: point.x, y: point.y }];
          state.quant.polygonClosed = false;
          snapshotModeImage();
        }
        refreshOverlay();
        return;
      }
      if (state.quant.mode === 'transwell' && ['add-point', 'del-point'].includes(state.quant.tool)) {
        event.preventDefault();
        const point = imagePoint(event);
        if (!point) return;
        const actionName = state.quant.tool === 'del-point' || event.button === 2 ? 'delete' : 'add';
        await spatialEdit(()=>editPoint(actionName,point)).catch(()=>{});
      }
    });
    frame.addEventListener('dblclick', async event => {
      if (rotationJob || openingImage) return;
      if (state.quant.mode !== 'wound' || state.quant.points.length < 3) return;
      event.preventDefault();
      await closePolygon();
      refreshOverlay();
    });
    frame.addEventListener('contextmenu', async event => {
      if (rotationJob || openingImage) return;
      if (state.quant.mode !== 'transwell') return;
      event.preventDefault();
      const point = imagePoint(event);
      if (!point) return;
      await spatialEdit(()=>editPoint('delete',point)).catch(()=>{});
    });
  }
  function paintScaleLinePreview(x1, y1, x2, y2) {
    const svg = $('scale-line-svg');
    const geometry = imagePreviewGeometry();
    if (!svg || !(geometry.width > 0 && geometry.height > 0)) return;
    svg.setAttribute('viewBox', `0 0 ${geometry.width} ${geometry.height}`);
    svg.style.display = 'block';
    const len = Math.hypot(x2 - x1, y2 - y1);
    svg.innerHTML = `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="p1-scale-line-halo"/>
      <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="p1-scale-line"/>
      <circle cx="${x1}" cy="${y1}" r="3.5" class="p1-scale-dot"/>
      <circle cx="${x2}" cy="${y2}" r="3.5" class="p1-scale-dot"/>`;
    let badge = $('scale-line-badge');
    if (!badge && svg.parentNode) {
      badge = document.createElement('span');
      badge.id = 'scale-line-badge';
      badge.className = 'p1-scale-badge';
      svg.parentNode.appendChild(badge);
    }
    if (badge) {
      badge.textContent = `${len.toFixed(1)} px`;
      badge.style.left = `${((x1 + x2) / 2) / geometry.width * 100}%`;
      badge.style.top = `${Math.max(6, ((y1 + y2) / 2) / geometry.height * 100 - 4)}%`;
    }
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
    if(activeWork)throw Error('已有任务进行中，请稍后重试');
    const q = state.quant, sameFile = state.image?.path === path;
    const angle = sameFile ? q.rotationDeg : 0;
    const previous = state.image;
    if (sameFile) profileMetadata();
    const epoch = ++imageEpoch;
    rotationJob = null;
    q.profileRequestSeq++;
    q.scanning = false;
    openingImage = true;
    syncWriteButton();
    try {
      const image = await call('image.open', {path, channel, rotationDeg: angle, padColor: q.padColor});
      if (epoch !== imageEpoch) return;
      if(!sameFile)resetImageContext(false);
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
      q.roiUndoStack = [];q.roiRedoStack=[];q.pointUndo=q.pointRedo=q.hasCount=false;
      q.thresholdMask = null;
      q.transwellMeta = null;
      q.transwellStainResult = null;
      q.scaleLine = null;
      q.calibrated = false;
      q.pixelWidth = 1;
      q.pixelHeight = 1;
      if (q.tool === 'scale-line') q.tool = 'rect';
      snapshotModeImage(q.mode);
    } finally {
      if (epoch === imageEpoch) {
        openingImage = false;
        q.rotationDeg = Number(state.image?.previewRotation || 0);
        q.alignGrid = q.rotationDeg !== 0;
        render();
      }
    }
    if (epoch === imageEpoch && (q.mode === 'if_ihc' || (q.mode === 'wound' && q.woundMethod === 'threshold'))) {
      await refreshThresholdMask({ includeOriginalRgb: q.mode === 'if_ihc' && q.ifViewMode === 'original_rgb' });
    } else if (epoch === imageEpoch && q.mode === 'transwell' && q.transwellSubMode === 'stain_area') {
      await refreshTranswellStainArea({ force: true });
    }
    if (epoch === imageEpoch && await refreshProfile()) render();
  }
  function quantParams() {
    const q = state.quant;
    const params = { imageGeometry:geometry(), mode: q.mode, group: $('quant-group')?.value || q.group,
      sample: $('quant-sample')?.value || q.sample,
      timepoint: q.mode === 'wound' ? ($('quant-timepoint')?.value || q.timepoint) : '',
      thresholdLow: Number($('quant-low')?.value ?? q.thresholdLow),
      thresholdHigh: Number($('quant-high')?.value ?? q.thresholdHigh),
      minSize: Number($('quant-min-size')?.value ?? q.minSize),
      maxSize: Number($('quant-max-size')?.value ?? q.maxSize),
      backgroundMean: Number($('quant-background')?.value ?? q.backgroundMean),
      referenceValue: $('quant-reference')?.value ?? q.referenceValue };
    if (q.mode === 'wound') {
      params.woundMethod = $('quant-wound-method')?.value || q.woundMethod;
      if (params.woundMethod === 'polygon') {
        params.kind='polygon';params.roiId=q.polygonRoiId;params.polygonClosed=q.polygonClosed===true;
        params.points=q.points.map(p=>[p.x,p.y]);
      }
    } else if (q.mode === 'transwell' && q.transwellSubMode === 'stain_area') {
      params.transwellMethod = 'stain_area_pct';
      params.metric = 'stain_area_pct';
      params.hueMin = Number($('tw-hsb-hmin')?.value ?? q.hsbHueMin ?? 170);
      params.hueMax = Number($('tw-hsb-hmax')?.value ?? q.hsbHueMax ?? 225);
      params.satMin = Number($('tw-hsb-smin')?.value ?? q.hsbSatMin ?? 100);
      params.satMax = Number($('tw-hsb-smax')?.value ?? q.hsbSatMax ?? 255);
      params.briMin = Number($('tw-hsb-bmin')?.value ?? q.hsbBriMin ?? 0);
      params.briMax = Number($('tw-hsb-bmax')?.value ?? q.hsbBriMax ?? 200);
      params.medianRadius = Number($('tw-hsb-med')?.value ?? q.hsbMedianRadius ?? 8);
      params.minArea = Number($('tw-hsb-minarea')?.value ?? q.hsbMinArea ?? 1800);
      Object.assign(params, currentRoiPayload());
    } else if (q.mode === 'transwell') {
      params.low = params.thresholdLow;
      params.high = params.thresholdHigh;
      params.watershed = $('quant-watershed') ? !!$('quant-watershed').checked : !!q.watershed;
      params.excludeEdges = $('quant-exclude-edges') ? !!$('quant-exclude-edges').checked : !!q.excludeEdges;
      params.darkObjects = !($('quant-transwell-bright') ? !!$('quant-transwell-bright').checked : !!q.transwellBrightCells);
      params.minCircularity = Number($('quant-min-circ')?.value ?? q.minCircularity ?? 0);
      params.maxCircularity = Number(q.maxCircularity ?? 1);
      Object.assign(params, currentRoiPayload());
    } else if (q.mode === 'if_ihc') {
      params.primaryMetric = $('quant-if-metric')?.value || q.ifPrimaryMetric || 'positiveAreaPct';
    }
    if (q.mode === 'if_ihc' && !state.roi) {
      params.x = 0; params.y = 0;
      params.width = state.image?.summary?.width || 1;
      params.height = state.image?.summary?.height || 1;
      params.kind = 'rectangle';
    } else if (state.roi && q.mode !== 'transwell' && !params.points) {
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
    if (action === 'host-open') return switchProjectWithFlush(() => native('host.openProject'));
    if (action === 'open-excel-import') {
      state.scene = 'data';
      await refreshActiveScene();
      prism.openExcelImportModal?.('timepoint_merge');
      return;
    }
    if (action === 'host-demo') return switchProjectWithFlush(() => native('host.newDemo'));
    if (action === 'import-images') return native('host.importImages');
    if(['point-undo','point-redo'].includes(action)&&state.quant.mode==='transwell')
      return spatialEdit(()=>editPoint(action.slice(6)));
    if(['roi-undo','roi-redo','roi-reset'].includes(action))return spatialEdit(()=>{
      if(action==='roi-reset')return applyRegion({...roiSnapshot(),roi:null,points:[],polygonClosed:false});
      const next=(action==='roi-undo'?state.quant.roiUndoStack:state.quant.roiRedoStack)?.at(-1);
      if(next)return applyRegion(next,action.slice(4));
    });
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
    if (action === 'zoom-fit') { closeStep1Pop(false); state.quant.zoomScale = null; render(); return; }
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
      nbPushUndo('lane-inc');
      nbEnsureLanesForCount(blot, blot.lanes.length + 1);
      if (blot.lanes.length) blot.lanes[blot.lanes.length - 1].manualAdded = true;
      nbScheduleSave(); render(); return;
    }
    if (action === 'nb-lane-dec') {
      const blot = nbActiveBlot();
      if (blot.lanes.length > 1) { nbPushUndo('lane-dec'); blot.lanes.pop(); nbScheduleSave(); render(); }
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
    if (action === 'nb-send-prism-new') return nbSendToPrism({ saveAsNew: true });
    if (action === 'nb-open-legacy') { state.quant.wbLayout = 'legacy'; render(); return; }
    if (action === 'nb-back-notebook') { state.quant.wbLayout = 'notebook'; render(); return; }
    if (action === 'profile-write' || action === 'wb-conflict-replace' || action === 'wb-conflict-new-blot') {
      const profile = state.quant.profile;
      if (!profile || rotationJob || openingImage || state.quant.scanning || state.writingBatch) return;
      const writeBands = profile.bands.map(b => ({ number: b.number, included: b.included !== false,
        laneIndex: Math.max(1, Number(b.laneIndex || b.number)),
        group: b.group.trim(), label: b.label.trim() || `条带${b.number}` }));
      if (writeBands.some(b => b.included && !b.group)) return toast('请补全纳入条带的组名');
      state.writingBatch = true;
      syncWriteButton();
      const projectId = state.project.projectId;
      const policy = action === 'wb-conflict-replace' ? 'replace' : (action === 'wb-conflict-new-blot' ? 'new_blot' : 'ask');
      const reqParams = { profileId: profile.profileId, bands: writeBands,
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
      await spatialQueue;
      if (rotationJob || openingImage) return toast('请等待图像更新完成');
      if (needsMask() && (state.quant.maskStatus!=='ready'||state.quant.maskKey!==maskKey())) {
        toast('请等待 ImageJ 重算，失败时请重新调整阈值');return;
      }
      const p = quantParams();
      if(p.points&&!p.polygonClosed)return toast('请点击首点闭合多边形');
      const version=maskKey();
      const out = await call('image.measure', p);
      if(version!==maskKey())return;
      state.lastMeasurement = out.measurement || {};
      state.wbGrid = out.grid;
      state.stats = out.stats;
      state.statsSource = out.stats?.source || 'image';
      state.transwellMarkers = out.markers || state.transwellMarkers;
      if (p.mode === 'transwell' && p.transwellMethod === 'stain_area_pct') {
        state.quant.transwellStainResult = {
          ...(state.quant.transwellStainResult || {}),
          stainAreaPct: out.stainAreaPct,
          stainAreaPx: out.stainAreaPx,
          stainAreaUm2: out.stainAreaUm2,
          roiAreaPx: out.roiAreaPx,
          roiAreaUm2: out.roiAreaUm2,
          regionCount: out.regionCount,
          maskDataURL: out.maskDataURL || state.quant.transwellStainResult?.maskDataURL,
          originalRgbDataURL: out.originalRgbDataURL || state.quant.transwellStainResult?.originalRgbDataURL,
        };
      } else if (p.mode === 'transwell') {
        state.quant.hasCount=out.hasCount;
        state.quant.pointUndo=out.canUndo;
        state.quant.pointRedo=out.canRedo;
        state.quant.transwellMeta = {
          ...(state.quant.transwellMeta || {}),
          automaticCount: out.automaticCount,
          manualAddCount: out.manualAddCount ?? 0,
          manualDeleteCount: out.manualDeleteCount ?? 0,
          netCount: out.count,
          detectedAreaPx: out.detectedAreaPx,
          roiAreaPx: out.roiAreaPx,
          densityPerMm2: out.densityPerMm2,
          densityPer10kPx: out.densityPer10kPx,
        };
      }
      state.project = await call('project.summary');
      if (p.mode === 'wound' && out.recomputedWoundRows > 0) {
        toast(`ImageJ1 已记录并自动回算 ${out.recomputedWoundRows} 条划痕愈合率`);
      } else if (p.mode === 'transwell' && p.transwellMethod === 'stain_area_pct') {
        toast(`已保存 Transwell 结晶紫阳性面积占比：${fmtShort(out.stainAreaPct, 2)}%`);
      } else if (p.mode === 'transwell') {
        toast(`已保存 Transwell 细胞计数：${fmtInt(out.count)} 个细胞`);
      } else {
        toast(`ImageJ1 已记录 ${state.lastMeasurement.primaryMetric || '测量值'}：${fmt(state.lastMeasurement.primaryValue ?? state.lastMeasurement.mean)}`);
      }
      render();
      return;
    }
    if (action === 'tw-hsb-refresh') {
      if (rotationJob || openingImage || !state.image?.previewDataURL) return;
      const res = await refreshTranswellStainArea({ force: true });
      if (res) toast(`ImageJ1 HSB 结晶紫阳性面积占比：${fmtShort(res.stainAreaPct, 2)}%（${fmtInt(res.regionCount)} 簇）`);
      return;
    }
    if (action === 'quant-auto-count') {
      if (rotationJob || openingImage) return;
      const p = quantParams();
      const version=maskKey();
      const out = await call('image.particles', {
        low: p.thresholdLow, high: p.thresholdHigh, darkObjects:p.darkObjects,
        minSize: p.minSize, maxSize: p.maxSize,
        watershed: p.watershed, excludeEdges: p.excludeEdges,
        minCircularity: p.minCircularity, maxCircularity: p.maxCircularity,
        ...(p.roi ? { roi: p.roi } : { fullImage: true }),
      });
      if(version!==maskKey() || rotationJob)return;
      state.transwellMarkers = out.markers || [];
      state.quant.pointUndo=state.quant.pointRedo=false;state.quant.hasCount=true;
      state.quant.transwellMeta = {
        automaticCount: out.automaticCount,
        manualAddCount: 0,
        manualDeleteCount: 0,
        netCount: out.netCount,
        detectedAreaPx: out.detectedAreaPx ?? out.totalAreaPx,
        roiAreaPx: out.roiAreaPx,
        densityPerMm2: out.densityPerMm2,
        densityPer10kPx: out.densityPer10kPx,
        watershed: out.watershed,
        roiApplied: out.roiApplied,
      };
      state.lastMeasurement = {
        mode: 'transwell',
        cellCount: out.netCount,
        automaticCount: out.automaticCount,
        manualAddCount: 0,
        manualDeleteCount: 0,
        detectedAreaPx: out.detectedAreaPx ?? out.totalAreaPx,
        areaPx: out.detectedAreaPx ?? out.totalAreaPx,
        roiAreaPx: out.roiAreaPx,
        densityPerMm2: out.densityPerMm2,
        densityPer10kPx: out.densityPer10kPx,
        group: p.group,
      };
      render();
      toast(`ImageJ1 ${out.watershed ? 'Watershed + ' : ''}ParticleAnalyzer 自动检出 ${out.automaticCount} 个细胞`);
      return;
    }
    if (action === 'quant-auto-otsu') {
      if (rotationJob || openingImage || !state.image?.previewDataURL) return;
      const q = state.quant;
      if (q.mode === 'wound') {
        changeWoundTool('threshold');
        q.showThresholdMask = true;
        render();
        const mask = await refreshThresholdMask({ autoOtsu: true, force: true });
        if (mask) toast(`ImageJ Auto-Otsu 阈值：${Math.round(mask.low)}–${Math.round(mask.high)}`);
        return;
      }
      if (q.mode === 'transwell') {
        const p = quantParams();
        const version=maskKey();
      const out = await call('image.particles', {
          autoOtsu: true, darkObjects: !q.transwellBrightCells,
          minSize: p.minSize, maxSize: p.maxSize,
          watershed: p.watershed, excludeEdges: p.excludeEdges,
          minCircularity: p.minCircularity, maxCircularity: p.maxCircularity,
          ...(p.roi ? { roi: p.roi } : { fullImage: true }),
        });
        if(version!==maskKey() || rotationJob)return;
        if (out.low != null) q.thresholdLow = Math.round(Number(out.low));
        if (out.high != null) q.thresholdHigh = Math.round(Number(out.high));
        state.transwellMarkers = out.markers || [];
        state.quant.pointUndo=state.quant.pointRedo=false;state.quant.hasCount=true;
        state.quant.transwellMeta = {
          automaticCount: out.automaticCount, manualAddCount: 0, manualDeleteCount: 0,
          netCount: out.netCount, detectedAreaPx: out.detectedAreaPx ?? out.totalAreaPx,
          roiAreaPx: out.roiAreaPx, densityPerMm2: out.densityPerMm2, densityPer10kPx: out.densityPer10kPx,
          watershed: out.watershed, roiApplied: out.roiApplied,
        };
        state.lastMeasurement = {
          mode: 'transwell', cellCount: out.netCount, automaticCount: out.automaticCount,
          manualAddCount: 0, manualDeleteCount: 0,
          detectedAreaPx: out.detectedAreaPx ?? out.totalAreaPx, areaPx: out.detectedAreaPx ?? out.totalAreaPx,
          roiAreaPx: out.roiAreaPx, densityPerMm2: out.densityPerMm2, densityPer10kPx: out.densityPer10kPx,
          group: p.group,
        };
        render();
        toast(`ImageJ Auto-Otsu (${q.thresholdLow}–${q.thresholdHigh}) 检出 ${out.automaticCount} 个细胞`);
        return;
      }
      if (q.mode === 'if_ihc') {
        q.showThresholdMask = true;
        if (q.ifViewMode === 'channel_only') q.ifViewMode = 'channel_mask';
        const mask = await refreshThresholdMask({ autoOtsu: true, force: true });
        render();
        if (mask) toast(`ImageJ Auto-Otsu 阳性阈值：${Math.round(mask.low)}–${Math.round(mask.high)}（占比 ${fmtShort(mask.positiveAreaPct, 2)}%）`);
        return;
      }
      return;
    }
    if (action === 'quant-send-prism') return sendNonWbToPrism();
    if (action === 'quant-calibrate') {
      const pixelWidth = Number($('quant-pixel-width')?.value || state.quant.pixelWidth);
      if (!Number.isFinite(pixelWidth) || pixelWidth <= 0) return toast('请输入大于 0 的比例尺数值（μm/px）');
      const out = await call('image.calibration', { pixelWidth, pixelHeight: pixelWidth, unit: 'um' });
      state.quant.pixelWidth = pixelWidth;
      state.quant.pixelHeight = pixelWidth;
      state.quant.calibrated = true;
      if (out.densityPerMm2 != null && state.quant.transwellMeta) {
        state.quant.transwellMeta.densityPerMm2 = out.densityPerMm2;
        state.quant.transwellMeta.detectedAreaUm2 = out.detectedAreaUm2;
      }
      closeStep1Pop(false);
      render();
      toast(`已应用 ${pixelWidth.toPrecision(4)} μm/px ImageJ1 标定`);
      return;
    }
    if (action === 'quant-cal-clear') {
      const out = await call('image.calibration', { pixelWidth: 1, pixelHeight: 1, unit: 'pixel', clear: true });
      state.quant.pixelWidth = 1;
      state.quant.pixelHeight = 1;
      state.quant.calibrated = false;
      state.quant.scaleLine = null;
      if (state.quant.transwellMeta) {
        state.quant.transwellMeta.densityPerMm2 = out.densityPerMm2 ?? null;
        state.quant.transwellMeta.detectedAreaUm2 = null;
      }
      closeStep1Pop(false);
      render();
      toast('已恢复仅像素 (px) 模式');
      return;
    }
    if (action === 'scale-line-cancel') {
      state.quant.scaleLine = null;
      if (state.quant.tool === 'scale-line') state.quant.tool = state.quant.mode === 'wound' && state.quant.woundMethod === 'polygon' ? 'polygon' : 'rect';
      render();
      return;
    }
    if (action === 'scale-line-apply') {
      const sl = state.quant.scaleLine;
      if (!sl || !(sl.pixelLen > 0)) return toast('请先在图上画一条标尺线');
      const known = Number($('scale-known-length')?.value ?? sl.knownLength);
      const unit = $('scale-known-unit')?.value === 'mm' ? 'mm' : 'um';
      if (!Number.isFinite(known) || known <= 0) return toast('请输入大于 0 的已知标尺长度');
      const knownUm = unit === 'mm' ? known * 1000.0 : known;
      const pixelWidth = knownUm / sl.pixelLen;
      const out = await call('image.calibration', { pixelWidth, pixelHeight: pixelWidth, unit: 'um' });
      state.quant.pixelWidth = pixelWidth;
      state.quant.pixelHeight = pixelWidth;
      state.quant.calibrated = true;
      state.quant.scaleLine = { ...sl, knownLength: known, unit, popoverOpen: false };
      if (state.quant.tool === 'scale-line') state.quant.tool = state.quant.mode === 'wound' && state.quant.woundMethod === 'polygon' ? 'polygon' : 'rect';
      if (out.densityPerMm2 != null && state.quant.transwellMeta) {
        state.quant.transwellMeta.densityPerMm2 = out.densityPerMm2;
        state.quant.transwellMeta.detectedAreaUm2 = out.detectedAreaUm2;
      }
      render();
      toast(`标尺校准完成：${pixelWidth.toPrecision(4)} μm/px（ImageJ1 Calibration）`);
      return;
    }
    if (action === 'nonwb-preview-reset') {
      state.quant.previewBrightness = 1.0;
      state.quant.previewContrast = 1.0;
      state.quant.previewInvert = false;
      render();
      toast('已重置纯预览显示（原始定量不受影响）');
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
    if (action === 'save-draft' && projectLease.projectSessionId) {
      if ((await window.__flushBeforeProjectSwitch()).ok) toast('已保存项目草稿');
      return;
    }
    if (action === 'save-draft') { const res = await call('files.save_draft'); state.project = await call('project.summary'); render(); toast(`已保存 ${res.files.length} 个工作站草稿`); return; }
    if (action === 'save-as') { const path = state.conflictPath || state.document?.path || state.grid?.path || state.project.roles?.experiment; if (path) { const out = await call('files.save_as', { path }); toast(`安全副本已写入 ${out.path}`); $('alert-bar').hidden = true; state.conflictPath = null; await refreshAll(); } return; }
    if (action === 'reload-original') { const path = state.conflictPath || state.document?.path || state.grid?.path || state.project.roles?.experiment; if (path) { await call('files.reload', { path }); $('alert-bar').hidden = true; state.conflictPath = null; await refreshAll(); } return; }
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
      else if (el.id === 'nb-auto-crop-toggle' || el.hasAttribute?.('data-auto-crop-toggle')) {
        const out = await call('presets.settings', { wbAutoCrop: !!el.checked });
        if (out && typeof out === 'object') state.userPresets = out;
        for (const control of document.querySelectorAll?.('[data-auto-crop-toggle]') || []) control.checked = !!out.wbAutoCrop;
        toast(el.checked ? '已开启自动框选：导入新 4:3 大图将自动聚焦膜区' : '已关闭自动框选：导入新图将保留完整原图');
      }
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
      else if (el.dataset.nbBoxOpt) {
        const [sid, key] = el.dataset.nbBoxOpt.split('|');
        const val = key === 'bgMethod' ? el.value : Math.max(1, Math.round(Number(el.value || 1)));
        nbPushUndo('box-opt');
        await nbUpdateStrip(sid, { [key]: val });
      }
      else if (el.dataset.nbRbMode) {
        const sid = el.dataset.nbRbMode, hit = nbFindStrip(sid);
        if (hit) {
          nbPushUndo('rolling-ball');
          const nextR = el.value === 'rolling' ? Math.max(5, Number(hit.strip.rollingBallRadius || 50)) : 0;
          hit.strip.rollingBallRadius = nextR;
          await nbUpdateStrip(sid, { rollingBallRadius: nextR });
          toast(nextR > 0 ? `已启用 ImageJ Rolling Ball 扣背景（半径 ${Math.round(nextR)} px）` : '已切回上下环带扣背景');
        }
      }
      else if (el.dataset.nbRbRadius) {
        const sid = el.dataset.nbRbRadius, hit = nbFindStrip(sid);
        if (hit) {
          const r = Math.max(0, Math.min(500, Math.round(Number(el.value || 0))));
          nbPushUndo('rolling-ball-radius');
          hit.strip.rollingBallRadius = r;
          await nbUpdateStrip(sid, { rollingBallRadius: r });
        }
      }
      else if (el.dataset.nbVisualInvert) {
        const sid = el.dataset.nbVisualInvert, hit = nbFindStrip(sid);
        if (hit) {
          hit.strip.visualInvert = !!el.checked;
          nbApplyVisualToSlot(sid);
          nbScheduleSave();
        }
      }
      else if (el.id === 'nonwb-preview-invert') {
        state.quant.previewInvert = !!el.checked;
        applyNonWbPreviewFilterDom();
      }
      else if (el.id === 'scale-known-unit') {
        if (state.quant.scaleLine) {
          state.quant.scaleLine.unit = el.value === 'mm' ? 'mm' : 'um';
          const calc = $('scale-pop-calc');
          const kv = Number($('scale-known-length')?.value ?? state.quant.scaleLine.knownLength);
          const umPx = state.quant.scaleLine.pixelLen > 0 ? ((state.quant.scaleLine.unit === 'mm' ? kv * 1000 : kv) / state.quant.scaleLine.pixelLen) : 0;
          if (calc) calc.innerHTML = `换算比例：<strong>${umPx > 0 && Number.isFinite(umPx) ? `${umPx.toPrecision(4)} μm/px` : '—'}</strong>（写入 ImageJ1 Calibration）`;
        }
      }
      else if (el.dataset.nbFirstMarker) {
        const sid = el.dataset.nbFirstMarker, hit = nbFindStrip(sid);
        if (hit) {
          nbPushUndo('first-marker');
          const on = !!el.checked;
          hit.strip.firstLaneMarker = on;
          const set = new Set((hit.strip.markerBandNumbers || []).map(Number));
          if (on) set.add(1); else set.delete(1);
          hit.strip.markerBandNumbers = [...set].sort((a, b) => a - b);
          const lanesChanged = nbSyncLanesToMaxActive(hit.blot);
          nbScheduleSave();
          if (lanesChanged || !nbPatchStripCard(sid)) nbPreserveScroll(renderWbNotebook);
          else nbPatchResults();
        }
      }
      else if (el.dataset.nbRotInput) {
        const angle = Number(el.value);
        if (Number.isFinite(angle)) { nbPushUndo('rotate'); nbScheduleRotate(el.dataset.nbRotInput, angle, 180); }
      }
      else if (el.dataset.nbOpt) {
        const [sid, key] = el.dataset.nbOpt.split('|');
        const val = key === 'sensitivity' ? Number(el.value) : el.value;
        nbPushUndo('strip-opt');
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
      else if (el.id === 'quant-sample') { state.quant.sample = el.value; patchLiveMaskDom(); }
      else if (el.id === 'quant-timepoint') { state.quant.timepoint = el.value; patchLiveMaskDom(); }
      else if (el.id === 'quant-background') state.quant.backgroundMean = Number(el.value || 0);
      else if (el.id === 'quant-reference') state.quant.referenceValue = el.value;
      else if (el.id === 'quant-low') { state.quant.thresholdLow = Number(el.value); if (state.quant.mode === 'if_ihc' || (state.quant.mode === 'wound' && state.quant.woundMethod === 'threshold')) scheduleThresholdMaskRefresh(180); }
      else if (el.id === 'quant-high') { state.quant.thresholdHigh = Number(el.value); if (state.quant.mode === 'if_ihc' || (state.quant.mode === 'wound' && state.quant.woundMethod === 'threshold')) scheduleThresholdMaskRefresh(180); }
      else if (el.id === 'quant-min-size') state.quant.minSize = Number(el.value);
      else if (el.id === 'quant-max-size') state.quant.maxSize = Number(el.value);
      else if (el.id === 'quant-min-circ') state.quant.minCircularity = Math.max(0, Math.min(1, Number(el.value || 0)));
      else if (el.id === 'quant-watershed') { state.quant.watershed = !!el.checked; patchLiveMaskDom(); }
      else if (el.id === 'quant-exclude-edges') { state.quant.excludeEdges = !!el.checked; }
      else if (el.id === 'quant-transwell-bright') { state.quant.transwellBrightCells = !!el.checked; }
      else if (el.id === 'tw-hsb-hmin') { state.quant.hsbHueMin = Math.max(0, Math.min(255, Number(el.value || 0))); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-hmax') { state.quant.hsbHueMax = Math.max(0, Math.min(255, Number(el.value || 255))); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-smin') { state.quant.hsbSatMin = Math.max(0, Math.min(255, Number(el.value || 0))); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-smax') { state.quant.hsbSatMax = Math.max(0, Math.min(255, Number(el.value || 255))); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-bmin') { state.quant.hsbBriMin = Math.max(0, Math.min(255, Number(el.value || 0))); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-bmax') { state.quant.hsbBriMax = Math.max(0, Math.min(255, Number(el.value || 255))); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-med') { state.quant.hsbMedianRadius = Math.max(0, Number(el.value || 0)); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'tw-hsb-minarea') { state.quant.hsbMinArea = Math.max(0, Number(el.value || 0)); scheduleTranswellStainRefresh(180); }
      else if (el.id === 'quant-show-mask') {
        state.quant.showThresholdMask = !!el.checked;
        patchLiveMaskDom();
        if (state.quant.showThresholdMask && !state.quant.thresholdMask) refreshThresholdMask().catch(() => {});
      }
      else if (el.id === 'quant-if-metric') {
        state.quant.ifPrimaryMetric = el.value || 'positiveAreaPct';
        patchLiveMaskDom();
      }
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
      else if (el.id === 'quant-wound-method') {
        changeWoundTool(el.value);
        render();
        if (el.value === 'threshold') refreshThresholdMask({ force: true }).catch(() => {});
      }
      else if (el.id === 'stats-mode') await configureStats({ source: 'image', mode: el.value, metric: '', timepoint: '', channel: '' });
      else if (el.id === 'stats-metric') await configureStats({ source: 'image', mode: state.stats.mode, metric: el.value, timepoint: state.stats.timepoint || '', channel: state.stats.selection?.channel || '' });
      else if (el.id === 'stats-timepoint') await configureStats({ source: 'image', mode: state.stats.mode, metric: state.stats.metric, timepoint: el.value, channel: state.stats.selection?.channel || '' });
      else if (el.id === 'stats-channel') await configureStats({ source: 'image', mode: state.stats.mode, metric: state.stats.metric, timepoint: state.stats.timepoint || '', channel: el.value });
    } catch (_) {}
  });

  function editBandInput(el, commit = false) {
    const q = state.quant;
    if (el.id === 'rotation-number') el.dataset.editing = '1';
    else if (el.id === 'quant-low' || el.id === 'quant-high') {
      const v = Number(el.value);
      if (Number.isFinite(v)) {
        if (el.id === 'quant-low') q.thresholdLow = v;
        else q.thresholdHigh = v;
        if (q.mode === 'if_ihc' || (q.mode === 'wound' && q.woundMethod === 'threshold')) {
          scheduleThresholdMaskRefresh(180);
        }
      }
    } else if (el.id === 'profile-group-list') {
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
    if (event.target?.dataset?.nbGroupRename && !composing && ensureNotebook().renamingGroup) {
      void nbRenameGroup(event.target.dataset.nbGroupRename, event.target.value);
    }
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
    if (el?.dataset?.nbGroupRename) {
      if (key === 'Enter') {
        event.preventDefault();
        return void nbRenameGroup(el.dataset.nbGroupRename, el.value);
      } else if (key === 'Escape') {
        event.preventDefault();
        ensureNotebook().renamingGroup = null;
        render();
      }
      return;
    }
    if (key === 'Escape' && nbPickerState) {
      event.preventDefault();
      nbCloseImgPicker();
      return;
    }
    if (nbPickerState && (key === 'ArrowDown' || key === 'ArrowUp')) {
      const items = Array.from(document.getElementById?.('wb-nb-img-picker')?.querySelectorAll?.('button[role="menuitem"]') || []);
      if (items.length) {
        event.preventDefault();
        const cur = items.indexOf(document.activeElement);
        const next = key === 'ArrowDown' ? (cur + 1) % items.length : (cur <= 0 ? items.length - 1 : cur - 1);
        items[next]?.focus?.();
        return;
      }
    }
    if (key === 'Escape' && state.scene === 'wb' && state.quant.mode === 'wb') {
      const drawingStrip = nbActiveBlot()?.strips?.find?.(s => s.peakDrawMode);
      if (drawingStrip) {
        drawingStrip.peakDrawMode = false;
        drawingStrip.peakFullRedraw = false;
        if (!nbPatchStripCard(drawingStrip.slotId)) nbPreserveScroll(renderWbNotebook);
        return;
      }
    }
    if (el?.dataset?.nbRename) {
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
    if (el?.dataset?.peakLabel || el?.dataset?.peakGroup) {
      event.preventDefault();
      const prefix = el.dataset.peakGroup ? 'group-' : 'label-';
      const next = $(prefix + (Number(el.dataset.peakLabel || el.dataset.peakGroup) + (key === 'ArrowUp' ? -1 : 1)));
      if (next) { next.focus(); next.select(); }
    }
  });
  document.addEventListener('click', async event => {
    try {
    // WebKit may pre-toggle a checkbox before dispatching click. Cancel the
    // pointer activation without writing checked here. Keyboard/AT use change.
    if ((event.detail > 0 || event.pointerType) && event.target.closest('[data-include-cell]')) {
      event.preventDefault();
      return;
    }
    const openPickerBtn = event.target.closest?.('[data-nb-open-picker]');
    if (openPickerBtn) {
      event.stopPropagation?.();
      nbOpenImgPicker(openPickerBtn.dataset.nbOpenPicker, openPickerBtn);
      return;
    }
    const pickItemBtn = event.target.closest?.('[data-nb-pick-item]');
    if (pickItemBtn) {
      const sid = pickItemBtn.dataset.nbPickSlot, rel = pickItemBtn.dataset.nbPickItem;
      nbCloseImgPicker();
      if (sid && rel) await nbOpenStripImage(sid, rel);
      return;
    }
    const pickImportBtn = event.target.closest?.('[data-nb-pick-import]');
    if (pickImportBtn) {
      const sid = pickImportBtn.dataset.nbPickImport;
      nbCloseImgPicker();
      state.quant.pendingImportSlotId = sid;
      await action('import-images');
      return;
    }
    const modePickOpen = event.target.closest?.('[data-mode-pick-open]');
    if (modePickOpen) {
      event.stopPropagation?.();
      openModeImgPicker(modePickOpen);
      return;
    }
    const modePickItem = event.target.closest?.('[data-mode-pick-item]');
    if (modePickItem) {
      const rel = modePickItem.dataset.modePickItem;
      nbCloseImgPicker();
      if (rel) await openImage(rel, state.quant.channel);
      return;
    }
    const modePickImport = event.target.closest?.('[data-mode-pick-import]');
    if (modePickImport) {
      nbCloseImgPicker();
      await action('import-images');
      return;
    }
    if (nbPickerState && !event.target.closest?.('#wb-nb-img-picker') && !event.target.closest?.('#wb-nb-thumb-preview')) {
      nbCloseImgPicker();
    }
    const hudPopBtn = event.target.closest?.('[data-hud-pop]');
    if (hudPopBtn) {
      const kind = hudPopBtn.dataset.hudPop;
      toggleStep1Pop(kind === 'zoom' ? 'hud-pop-zoom' : 'hud-pop-rotate', hudPopBtn, { align: 'left', fallbackW: kind === 'zoom' ? 210 : 256, fallbackH: 132, kind });
      return;
    }
    const qPopBtn = event.target.closest?.('[data-qpop]');
    if (qPopBtn) {
      const kind = qPopBtn.dataset.qpop;
      const popMap = { filter: 'qpop-filter', scale: 'qpop-scale', preview: 'qpop-preview', imginfo: 'qpop-imginfo', project: 'project-menu-pop' };
      const popId = popMap[kind] || 'qpop-preview';
      toggleStep1Pop(popId, qPopBtn, { align: 'right', fallbackW: kind === 'project' ? 164 : (kind === 'imginfo' ? 304 : 256), fallbackH: kind === 'project' ? 84 : 184, kind });
      return;
    }
    const nbProtPopBtn = event.target.closest?.('[data-nb-prot-pop]');
    if (nbProtPopBtn) {
      openNbProtPop(nbProtPopBtn.dataset.nbProtPop, nbProtPopBtn);
      return;
    }
    if (step1Pop.id && !event.target.closest?.('#' + step1Pop.id) && !event.target.closest?.('[data-hud-pop],[data-qpop],[data-nb-prot-pop]')) {
      closeStep1Pop(false);
    }
    const hubEnter = event.target.closest('[data-hub-enter]');
    if (hubEnter) {
      closeStep1Pop(false);
      const target = hubEnter.dataset.hubEnter;
      if (target === 'data') {
        state.scene = 'data';
        await refreshActiveScene();
      } else if (target === 'cck8') {
        state.scene = 'cck8';
        await refreshActiveScene();
      } else if (target === 'excel_import') {
        state.scene = 'data';
        await refreshActiveScene();
        prism.openExcelImportModal?.('timepoint_merge');
      } else if (['wb', 'wound', 'transwell', 'if_ihc'].includes(target)) {
        state.scene = 'wb';
        if (state.quant.mode !== target) {
          state.quant.mode = target;
          state.quant.thresholdMask = null;
          state.quant.transwellMeta = null;
          state.image = null;
          state.roi = null;
          state.quant.points = [];
          state.transwellMarkers = [];
          if (target === 'wound') { state.quant.tool = 'rect'; state.quant.woundMethod = 'threshold'; }
          else if (target === 'transwell') { state.quant.tool = 'rect'; }
          else if (target === 'if_ihc') { state.quant.tool = 'rect'; }
        }
        await refreshActiveScene();
      }
      return;
    }
    const scene = event.target.closest('[data-scene-go]'); if (scene) { closeStep1Pop(false); state.scene = scene.dataset.sceneGo; await refreshActiveScene(); return; }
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
    if (nbBrush) {
      const picked = nbBrush.dataset.nbBrush;
      ensureNotebook().activeBrushGroup = picked;
      for (const b of document.querySelectorAll?.('[data-nb-brush]') || []) {
        b.classList?.toggle('is-active', b.dataset.nbBrush === picked);
      }
      return;
    }
    const nbNorm = event.target.closest('[data-nb-norm]');
    if (nbNorm) { ensureNotebook().normMode = nbNorm.dataset.nbNorm; render(); return; }
    const nbTargetTab = event.target.closest('[data-nb-target-tab]');
    if (nbTargetTab) { ensureNotebook().activeTargetKey = nbTargetTab.dataset.nbTargetTab; render(); return; }
    const nbToggleDrawer = event.target.closest('[data-nb-toggle-drawer]');
    if (nbToggleDrawer) {
      const sid = nbToggleDrawer.dataset.nbToggleDrawer, hit = nbFindStrip(sid);
      if (hit) {
        hit.strip.expanded = !hit.strip.expanded;
        if (!nbPatchStripCard(sid)) nbPreserveScroll(renderWbNotebook);
      }
      return;
    }
    const nbDrawerTab = event.target.closest('[data-nb-drawer-tab]');
    if (nbDrawerTab) {
      const [sid, tab] = nbDrawerTab.dataset.nbDrawerTab.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        hit.strip.drawerTab = ['geom', 'bg', 'visual', 'crop'].includes(tab) ? tab : 'geom';
        if (!nbPatchStripCard(sid)) nbPreserveScroll(renderWbNotebook);
      }
      return;
    }
    const nbQMethod = event.target.closest('[data-nb-qmethod]');
    if (nbQMethod) {
      const [sid, qm] = nbQMethod.dataset.nbQmethod.split('|');
      await nbUpdateStrip(sid, { quantMethod: qm === 'profile_peak' ? 'profile_peak' : 'uniform_box' });
      return;
    }
    const nbAutoStr = event.target.closest('[data-nb-auto-straighten]');
    if (nbAutoStr) {
      const sid = nbAutoStr.dataset.nbAutoStraighten;
      clearTimeout(nbRotPending.get(sid)?.timer);
      nbRotPending.delete(sid);
      nbPushUndo('auto-straighten');
      await nbUpdateStrip(sid, { autoStraighten: true });
      return;
    }
    const editName = event.target.closest?.('[data-nb-edit-name]');
    if (editName) { ensureNotebook().renamingSlotId = editName.dataset.nbEditName; render(); return; }
    const svgCopyBtn = event.target.closest?.('[data-nb-svg-copy]');
    if (svgCopyBtn) {
      nbCloseCtxMenu();
      await nbCopyPreviewSvg(svgCopyBtn.dataset.nbSvgCopy);
      return;
    }
    const ctxSubBtn = event.target.closest?.('[data-nb-ctx-sub]');
    if (ctxSubBtn && nbCtxState) {
      nbRenderCtxSubmenu(ctxSubBtn);
      return;
    }
    const grpCtxItem = event.target.closest?.('[data-nb-grp-ctx]');
    if (grpCtxItem && nbCtxState?.slotId === '__group__') {
      const gName = nbCtxState.groupName;
      const gAct = grpCtxItem.dataset.nbGrpCtx;
      nbCloseCtxMenu();
      if (gAct === 'rename') { ensureNotebook().renamingGroup = gName; render(); }
      else if (gAct === 'delete') {
        try {
          const out = await call('presets.wb_group', { action: 'delete', name: gName });
          if (out && Array.isArray(out.wbGroups)) state.userPresets = out;
          render();
        } catch (err) { toast(err?.message || '无法删除该分组'); }
      }
      return;
    }
    const ctxItem = event.target.closest?.('[data-nb-ctx]');
    if (ctxItem && nbCtxState) {
      const ctx = nbCtxState;
      const act = ctxItem.dataset.nbCtx;
      nbCloseCtxMenu();
      if (act === 'delete-box' && ctx.bandNumber != null) await nbDeleteBox(ctx.slotId, ctx.bandNumber);
      else if (act === 'toggle-marker' && ctx.bandNumber != null) nbToggleMarker(ctx.slotId, ctx.bandNumber);
      else if (act === 'clear-boxes') await nbClearBoxes(ctx.slotId);
      else if (act === 'auto-detect') { nbPushUndo('auto-detect'); await nbUpdateStrip(ctx.slotId, { quantMethod: 'uniform_box', autoDetectBoxes: true }); }
      else if (act === 'qmethod|uniform_box') { nbPushUndo('qmethod'); await nbUpdateStrip(ctx.slotId, { quantMethod: 'uniform_box' }); }
      else if (act === 'qmethod|profile_peak') { nbPushUndo('qmethod'); await nbUpdateStrip(ctx.slotId, { quantMethod: 'profile_peak' }); }
      else if (act === 'reset-zoom') nbSetCardZoom(ctx.slotId, 1);
      else if (act === 'peak-redraw') {
        const hit = nbFindStrip(ctx.slotId);
        if (hit?.strip) {
          hit.strip.peakDrawMode = true;
          hit.strip.peakFullRedraw = false;
          if (!nbPatchStripCard(ctx.slotId)) nbPreserveScroll(renderWbNotebook);
        }
      } else if (act === 'peak-redraw-full') {
        const hit = nbFindStrip(ctx.slotId);
        if (hit?.strip) {
          hit.strip.peakDrawMode = true;
          hit.strip.peakFullRedraw = true;
          if (!nbPatchStripCard(ctx.slotId)) nbPreserveScroll(renderWbNotebook);
        }
      } else if (act === 'peak-reset-roi') {
        nbPushUndo('peak-reset-roi');
        await nbUpdateStrip(ctx.slotId, { cropRoi: null, autoCrop: false, resetSplits: true });
      }
      return;
    }
    const nbAutoDetect = event.target.closest('[data-nb-auto-detect]');
    if (nbAutoDetect) {
      nbPushUndo('auto-detect');
      await nbUpdateStrip(nbAutoDetect.dataset.nbAutoDetect, { quantMethod: 'uniform_box', autoDetectBoxes: true });
      return;
    }
    const nbClearBoxesBtn = event.target.closest('[data-nb-clear-boxes]');
    if (nbClearBoxesBtn) {
      await nbClearBoxes(nbClearBoxesBtn.dataset.nbClearBoxes);
      return;
    }
    const nbCardZoom = event.target.closest('[data-nb-card-zoom]');
    if (nbCardZoom) {
      const [sid, raw] = nbCardZoom.dataset.nbCardZoom.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        const cur = Math.max(1, Number(hit.strip.cardZoom || 1));
        const next = raw === 'reset' ? 1 : raw === 'in' ? cur * 1.25 : raw === 'out' ? cur / 1.25 : cur + Number(raw);
        nbSetCardZoom(sid, next);
      }
      return;
    }
    const nbResetBoxes = event.target.closest('[data-nb-reset-boxes]');
    if (nbResetBoxes) { nbPushUndo('reset-boxes'); await nbUpdateStrip(nbResetBoxes.dataset.nbResetBoxes, { resetBoxes: true, quantMethod: 'uniform_box' }); return; }
    const nbResetVis = event.target.closest('[data-nb-reset-visual]');
    if (nbResetVis) {
      const sid = nbResetVis.dataset.nbResetVisual, hit = nbFindStrip(sid);
      if (hit) {
        hit.strip.visualBrightness = 1.0; hit.strip.visualContrast = 1.0; hit.strip.visualInvert = false;
        nbApplyVisualToSlot(sid); nbScheduleSave();
        if (!nbPatchStripCard(sid)) nbPreserveScroll(renderWbNotebook);
      }
      return;
    }
    const nbRbPreset = event.target.closest('[data-nb-rb-preset]');
    if (nbRbPreset) {
      const [sid, rawR] = nbRbPreset.dataset.nbRbPreset.split('|');
      const r = Math.max(1, Math.min(500, Number(rawR || 50)));
      const hit = nbFindStrip(sid);
      if (hit) {
        nbPushUndo('rolling-ball-preset');
        hit.strip.rollingBallRadius = r;
        await nbUpdateStrip(sid, { rollingBallRadius: r });
        toast(`ImageJ Rolling Ball 半径已设为 ${r} px`);
      }
      return;
    }
    const nbBoxDel = event.target.closest('[data-nb-box-del]');
    if (nbBoxDel) {
      event.stopPropagation?.();
      await nbDeleteBox(nbBoxDel.dataset.nbSlot, Number(nbBoxDel.dataset.nbBoxDel));
      return;
    }
    const nbMarker = event.target.closest('[data-nb-marker]');
    if (nbMarker) {
      const [sid, rawNum] = nbMarker.dataset.nbMarker.split('|');
      nbToggleMarker(sid, Number(rawNum));
      return;
    }
    const nbRemoveStrip = event.target.closest('[data-nb-remove-strip]');
    if (nbRemoveStrip) {
      const hit = nbFindStrip(nbRemoveStrip.dataset.nbRemoveStrip);
      if (hit) {
        const closedSlotId = hit.strip.slotId;
        if (hit.strip.path) request('wb_slot.close', { slotId: closedSlotId }).catch(() => {});
        if (hit.strip.role === 'internal') {
          Object.assign(hit.strip, makeEmptyStrip(hit.blot.id, 'internal', 1), { slotId: closedSlotId });
        } else {
          hit.blot.strips = hit.blot.strips.filter(s => s.slotId !== closedSlotId);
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
      closeStep1Pop(false);
      if (hit) { hit.strip.proteinName = pname; nbScheduleSave(); render(); }
      return;
    }
    const nbRot = event.target.closest('[data-nb-rot]');
    if (nbRot) {
      const [sid, rawDelta] = nbRot.dataset.nbRot.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        if (!nbRotPending.has(sid)) nbPushUndo('rotate');
        const d = Number(rawDelta);
        const base = nbRotPending.get(sid)?.targetDeg ?? Number(hit.strip.rotationDeg || 0);
        const nextAngle = d === 0 ? 0 : Math.round((base + d) * 1e4) / 1e4;
        nbScheduleRotate(sid, nextAngle, 180);
      }
      return;
    }
    const nbLaneShift = event.target.closest('[data-nb-lane-shift]');
    if (nbLaneShift) {
      const [sid, raw] = nbLaneShift.dataset.nbLaneShift.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        nbPushUndo('lane-shift');
        hit.strip.laneOffset = raw === 'reset' ? 0 : Math.max(-10, Number(hit.strip.laneOffset || 0) + Number(raw));
        nbScheduleSave(); render();
      }
      return;
    }
    const laneToggle = event.target.closest('[data-nb-lane-toggle]');
    if (laneToggle) {
      const laneIdx = Number(laneToggle.dataset.nbLaneToggle);
      const lane = nbActiveBlot().lanes.find(l => Number(l.laneIndex) === laneIdx);
      if (lane) { nbPushUndo('lane-toggle'); lane.included = lane.included === false; nbScheduleSave(); nbPreserveScroll(renderWbNotebook); }
      return;
    }
    const nbRoiZoom = event.target.closest('[data-roi-zoom]');
    if (nbRoiZoom) {
      const [sid, raw] = nbRoiZoom.dataset.roiZoom.split('|');
      const hit = nbFindStrip(sid);
      if (hit) {
        const cur = Math.max(1, Number(hit.strip.roiZoom || 1));
        const next = raw === 'reset' ? 1 : raw === 'in' ? cur * 1.25 : raw === 'out' ? cur / 1.25 : cur + Number(raw);
        nbSetRoiZoom(sid, next);
      }
      return;
    }
    const nbAutoCrop = event.target.closest('[data-nb-auto-crop]');
    if (nbAutoCrop) { nbPushUndo('auto-crop'); await nbUpdateStrip(nbAutoCrop.dataset.nbAutoCrop, { autoCrop: true }); return; }
    const nbResetCrop = event.target.closest('[data-nb-reset-crop]');
    if (nbResetCrop) { nbPushUndo('reset-crop'); await nbUpdateStrip(nbResetCrop.dataset.nbResetCrop, { cropRoi: null }); return; }
    const nbEqSplit = event.target.closest('[data-nb-equal-split]');
    if (nbEqSplit) {
      nbPushUndo('equal-split');
      const [sid, rawN] = nbEqSplit.dataset.nbEqualSplit.split('|');
      await nbUpdateStrip(sid, { equalSplitCount: Math.max(1, Number(rawN || 6)) });
      return;
    }
    const nbResetSplits = event.target.closest('[data-nb-reset-splits]');
    if (nbResetSplits) { nbPushUndo('reset-splits'); await nbUpdateStrip(nbResetSplits.dataset.nbResetSplits, { resetSplits: true }); return; }
    const nbSplitDel = event.target.closest('[data-nb-split-del]');
    if (nbSplitDel) {
      event.stopPropagation?.();
      nbPushUndo('delete-split');
      await nbDeleteSplit(nbSplitDel.dataset.nbSlot, Number(nbSplitDel.dataset.nbSplitDel));
      return;
    }
    const nbSurface = event.target.closest('[data-nb-surface]');
    if (nbSurface && !event.target.closest('[data-nb-split-drag]')) {
      const sid = nbSurface.dataset.nbSurface, hit = nbFindStrip(sid);
      const svg = nbSurface.closest?.('[data-nb-profile-svg]');
      if (hit?.strip?.profile && svg) {
        nbPushUndo('add-split');
        const minX = Number(svg.dataset.minX ?? hit.strip.profile.positions[0] ?? 0);
        const maxX = Number(svg.dataset.maxX ?? hit.strip.profile.positions[hit.strip.profile.positions.length - 1] ?? 1);
        const { pos } = nbClientToSplitPos(svg, 'svg', minX, maxX, event.clientX);
        await nbAddSplit(sid, pos);
      }
      return;
    }
    const nbStripOv = event.target.closest('[data-nb-strip-overlay]');
    if (nbStripOv && !event.target.closest('[data-nb-split-drag]') && !event.target.closest('[data-nb-split-del]')) {
      nbPushUndo('add-split');
      const sid = nbStripOv.dataset.nbStripOverlay;
      const minX = Number(nbStripOv.dataset.minX || 0), maxX = minX + Math.max(1, Number(nbStripOv.dataset.spanX || 1));
      const { pos } = nbClientToSplitPos(nbStripOv, 'strip', minX, maxX, event.clientX);
      await nbAddSplit(sid, pos);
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
    const twSubBtn = event.target.closest?.('[data-tw-submode]');
    if (twSubBtn) {
      const nextSub = twSubBtn.dataset.twSubmode === 'stain_area' ? 'stain_area' : 'count';
      state.quant.transwellSubMode = nextSub;
      if (nextSub === 'stain_area' && ['add-point', 'del-point'].includes(state.quant.tool)) {
        state.quant.tool = 'rect';
      }
      render();
      if (nextSub === 'stain_area' && state.image?.previewDataURL) {
        await refreshTranswellStainArea({ force: true });
      }
      return;
    }
    const ifViewBtn = event.target.closest?.('[data-if-view]');
    if (ifViewBtn) {
      const nextView = ifViewBtn.dataset.ifView || 'channel_mask';
      state.quant.ifViewMode = nextView;
      if (nextView === 'channel_mask') state.quant.showThresholdMask = true;
      render();
      if (state.image?.previewDataURL && (nextView === 'original_rgb' || (nextView === 'channel_mask' && !state.quant.thresholdMask))) {
        await refreshThresholdMask({ includeOriginalRgb: nextView === 'original_rgb', force: true });
      }
      return;
    }
    const mode = event.target.closest('[data-quant-mode]'); if (mode) {
      closeStep1Pop(false);
      const prevMode = state.quant.mode;
      const nextMode = mode.dataset.quantMode;
      if (prevMode !== nextMode) {
        snapshotModeImage(prevMode);
        state.quant.independentFields=false;
      }
      ++maskReqSeq; clearTimeout(maskDebounceTimer);
      state.quant.transwellStainResult=null;
      state.quant.maskKey=state.quant.maskStatus=null;
      state.quant.mode = nextMode;
      state.quant.thresholdMask = null;
      profileMetadata(); state.quant.profile = null; state.quant.profileRequestSeq++; state.quant.scanning = false;
      if (nextMode === 'wb') {
        restoreModeImage('wb');
      } else {
        restoreModeImage(nextMode);
        if(state.image && prevMode!==nextMode){
          const old=state.image, epoch=++imageEpoch;
          try {
            const next=await call('image.open',{path:old.path,channel:old.channel,
              rotationDeg:old.previewRotation,padColor:old.padColor});
            if(epoch!==imageEpoch||state.quant.mode!==nextMode)return;
            if(old.originalSha256!==next.originalSha256){
              state.roi=null;state.quant.points=[];state.quant.polygonClosed=false;state.quant.roiUndoStack=[];state.quant.roiRedoStack=[];
            }
            state.image=next;state.transwellMarkers=[];state.quant.transwellMeta=null;
          }catch(_){if(epoch===imageEpoch)state.image=null;}
        }
      }
      state.quant.tool = nextMode === 'wound' ? (state.quant.woundMethod === 'threshold' ? 'rect' : 'polygon') : 'rect';
      render();
      if (state.image?.previewDataURL && (nextMode === 'if_ihc' || (nextMode === 'wound' && state.quant.woundMethod === 'threshold'))) {
        await refreshThresholdMask({ includeOriginalRgb: nextMode === 'if_ihc' && state.quant.ifViewMode === 'original_rgb' });
      } else if (state.image?.previewDataURL && nextMode === 'transwell' && state.quant.transwellSubMode === 'stain_area') {
        await refreshTranswellStainArea({ force: true });
      }
      if (nextMode === 'wb' && state.quant.wbLayout === 'legacy' && state.quant.wbMode === 'batch' && state.image && !state.quant.profile) {
        await refreshProfile(); render();
      }
      return;
    }
    if (event.target.id==='independent-fields') {state.quant.independentFields=event.target.checked;return;}
    const tool = event.target.closest('[data-quant-tool]'); if (tool) {
      const nextTool = tool.dataset.quantTool;
      if (nextTool === 'scale-line') closeStep1Pop(false);
      state.quant.tool = (nextTool === 'scale-line' && state.quant.tool === 'scale-line')
        ? (state.quant.mode === 'wound' && state.quant.woundMethod === 'polygon' ? 'polygon' : 'rect')
        : nextTool;
      if (state.quant.tool === 'scale-line') {
        toast('请在左图显微镜标尺上按住左键拖出一条直线');
      }
      if (state.quant.mode === 'wound' && (state.quant.tool === 'polygon' || state.quant.tool === 'rect')) {
        changeWoundTool(state.quant.tool === 'polygon' ? 'polygon' : 'threshold');
      }
      render();
      if (state.quant.mode === 'wound' && state.quant.woundMethod === 'threshold' && state.image?.previewDataURL) {
        refreshThresholdMask({ force: true }).catch(() => {});
      }
      return;
    }
    const merge = event.target.closest('[data-merge]'); if (merge) { const [primaryId, duplicateId] = merge.dataset.merge.split('|'); state.references = await call('references.merge', { primaryId, duplicateId }); render(); return; }
    const recBtn = event.target.closest('[data-open-recent]');
    if (recBtn && recBtn.dataset.openRecent) { await switchProjectWithFlush(() => native('host.openRecentProject', { path: recBtn.dataset.openRecent })); return; }
    const button = event.target.closest('button'); if (!button) return;
    const id = button.id;
    if (button.dataset.deleteMeasure) {
      if (!(event.detail > 1)) await action('delete-measure', button);
      return;
    }
    if (button.dataset.action) { try { await action(button.dataset.action, button); } catch (_) {} return; }
    if (id === 'btn-open-project') { closeStep1Pop(false); await switchProjectWithFlush(() => native('host.openProject')); }
    else if (id === 'btn-new-demo') { closeStep1Pop(false); await switchProjectWithFlush(() => native('host.newDemo')); }
    else if (id === 'btn-guide' || id === 'btn-guide-hide') { state.guideOn = id === 'btn-guide' ? !state.guideOn : false; render(); }
    else if (id === 'btn-cloud-close') { closeCloudDrawer(); }
    else if (id === 'btn-update') { openUpdaterDrawer(); }
    else if (id === 'btn-updater-close') { closeUpdaterDrawer(); }
    else if (id === 'btn-updater-open-page') {
      const targetUrl = updaterState.lastCheck?.releaseUrl || 'https://github.com/fengtong2001-ui/LabArchive-Workstation/releases/latest';
      try {
        const res = await request('host.openReleasePage', { url: targetUrl });
        if (!res?.opened) toast('未能打开浏览器，请手动访问 GitHub Releases 页面');
      } catch (_) {
        toast('当前环境不支持自动打开浏览器，请访问 GitHub Releases 页面');
      }
    }
    else if (id === 'btn-qa') { $('qa-pop').hidden = !$('qa-pop').hidden; if (!$('qa-pop').hidden) refreshQA(); }
    else if (id === 'btn-qa-close') $('qa-pop').hidden = true;
    else if (id === 'btn-cmd') { openPalette(); }
    else if (id === 'btn-undo' || id === 'btn-redo') {
      const kind = id === 'btn-redo' ? 'redo' : 'undo';
      await runAppHistory(kind);
    }
    else if (id === 'btn-step-prev' || id === 'btn-step-next') {
      if (id === 'btn-step-next' && state.scene === 'hub') {
        state.scene = 'data'; await refreshActiveScene(); return;
      }
      if (id === 'btn-step-prev' && (state.scene === 'wb' || state.scene === 'cck8')) {
        state.scene = 'hub'; await refreshActiveScene(); return;
      }
      if (id === 'btn-step-prev' && state.scene === 'data') {
        state.scene = state.lastExpScene === 'cck8' ? 'cck8' : 'wb'; await refreshActiveScene(); return;
      }
      if (id === 'btn-step-next' && state.scene === 'cck8') {
        state.scene = 'data'; await refreshActiveScene(); return;
      }
      if (id === 'btn-step-next' && state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy' && nbComputeResults().ok) {
        await nbSendToPrism(); return;
      }
      if (id === 'btn-step-next' && state.scene === 'wb' && ['wound', 'transwell', 'if_ihc'].includes(state.quant.mode) && nonWbModeRows(state.quant.mode).length > 0) {
        await sendNonWbToPrism(); return;
      }
      const i = ORDER.indexOf(state.scene); state.scene = ORDER[Math.max(0, Math.min(ORDER.length - 1, i + (id === 'btn-step-next' ? 1 : -1)))]; await refreshActiveScene();
    }
    else if (id === 'btn-qa-reset') $('qa-pop').hidden = true;
    } catch (err) {
      toast('操作失败：' + (err?.message || err), 'err');
      console.error(err);
    }
  });
  function paletteCommands() {
    return [
      { id: 'go-hub', label: '⊞ 实验大厅（切换专项实验与项目总览）', run: async () => { state.scene = 'hub'; await refreshActiveScene(); } },
      { id: 'go-wb', label: '图像定量（WB / 划痕 / Transwell / IF-IHC）', run: async () => { state.scene = 'wb'; await refreshActiveScene(); } },
      { id: 'go-cck8', label: 'CCK-8 细胞增殖与毒性（多文件 96 孔板）', run: async () => { state.scene = 'cck8'; await refreshActiveScene(); } },
      { id: 'go-excel', label: '导入多个 Excel / CSV 表格到 Prism…', run: async () => { state.scene = 'data'; await refreshActiveScene(); prism.openExcelImportModal?.('timepoint_merge'); } },
      { id: 'go-data', label: '数据与作图（Prism 统计与出图中心）', run: async () => { state.scene = 'data'; await refreshActiveScene(); } },
      { id: 'cloud', label: '☁️ 云同步与备份（系统云盘 / WebDAV）', run: () => { if (state.project) openCloudDrawer(); } },
      { id: 'updater', label: '检查软件更新…', run: () => { openUpdaterDrawer(); } },
      { id: 'open', label: '打开项目文件夹…', run: () => switchProjectWithFlush(() => native('host.openProject')) },
      { id: 'demo', label: '新建示例项目…', run: () => switchProjectWithFlush(() => native('host.newDemo')) },
      { id: 'theme', label: '切换浅色 / 深色主题', run: () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark') },
    ];
  }
  function renderPaletteList(q = '') {
    const listEl = $('pal-list');
    if (!listEl) return;
    const kw = String(q || '').trim().toLowerCase();
    const hits = paletteCommands().filter(c => !kw || c.label.toLowerCase().includes(kw));
    listEl.innerHTML = hits.length
      ? hits.map(c => `<button type="button" class="pal-item" data-pal-cmd="${esc(c.id)}">${esc(c.label)}</button>`).join('')
      : '<div class="work-muted" style="padding:10px 12px">未找到匹配命令</div>';
  }
  function openPalette() {
    $('pal-bg').hidden = false;
    $('pal-in').value = '';
    renderPaletteList('');
    $('pal-in').focus();
  }
  $('cloud-drawer-bg')?.addEventListener?.('click', event => { if (event.target === $('cloud-drawer-bg')) closeCloudDrawer(); });
  $('updater-drawer-bg')?.addEventListener?.('click', event => { if (event.target === $('updater-drawer-bg')) closeUpdaterDrawer(); });
  $('updater-auto-check')?.addEventListener?.('change', async event => {
    const chk = event.target;
    const next = !!chk.checked;
    try {
      const saved = await request('updater.prefs', { autoCheckOnLaunch: next });
      updaterState.prefs = { ...updaterState.prefs, ...saved };
      toast(next ? '已开启启动时自动检查更新' : '已关闭启动时自动检查更新');
    } catch (err) {
      chk.checked = !next;
      toast('更新设置保存失败：' + (err?.message || err), 'err');
    }
  });
  $('pal-bg').addEventListener('click', event => { if (event.target === $('pal-bg')) $('pal-bg').hidden = true; });
  $('pal-list')?.addEventListener?.('click', async event => {
    const btn = event.target.closest?.('[data-pal-cmd]');
    if (!btn) return;
    const cmd = paletteCommands().find(c => c.id === btn.dataset.palCmd);
    $('pal-bg').hidden = true;
    if (cmd) await cmd.run();
  });
  $('pal-in').addEventListener('input', () => renderPaletteList($('pal-in').value));
  $('pal-in').addEventListener('keydown', async event => {
    if (event.key === 'Escape') { $('pal-bg').hidden = true; return; }
    if (event.key === 'Enter') {
      const query = $('pal-in').value.trim().toLowerCase();
      const hit = paletteCommands().find(c => !query || c.label.toLowerCase().includes(query));
      $('pal-bg').hidden = true;
      if (hit) await hit.run();
    }
  });
  document.addEventListener('keydown', event => {
    if (composing || event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Tab' && trapDrawerTab(event)) return;
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); openPalette(); }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'z') {
      if (event.defaultPrevented) return;
      const tag = String(event.target?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || event.target?.isContentEditable) return;
      event.preventDefault();
      const kind = event.shiftKey ? 'redo' : 'undo';
      runAppHistory(kind).catch(() => {});
    }
    if(state.scene==='wb'&&state.quant.mode!=='wb'&&state.image&&!state.dragging&&!event.defaultPrevented&&
       !event.ctrlKey&&!event.metaKey&&!event.altKey&&!event.target?.closest?.('input,textarea,select,[contenteditable],[role=dialog]')&&
       ['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key)&&state.quant.tool!=='scale-line'){
      const step=event.shiftKey?10:1;
      const [dx,dy]={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,-step],ArrowDown:[0,step]}[event.key];
      event.preventDefault();spatialEdit(()=>moveRegion(dx,dy));return;
    }
    if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)
        && state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
      const tag = String(event.target?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || event.target?.isContentEditable) return;
      const nb = ensureNotebook();
      const bSid = nb.selectedBoxSlotId;
      const bHit = bSid ? nbFindStrip(bSid) : null;
      const strip = bHit?.strip;
      if (strip && strip.selectedBoxNum != null && (strip.profile?.quantMethod || strip.quantMethod) === 'uniform_box') {
        const bandsArr = strip.profile?.bands || [];
        const targetBand = bandsArr.find(b => Number(b.number) === Number(strip.selectedBoxNum));
        if (targetBand) {
          event.preventDefault();
          const step = event.shiftKey ? 5 : 1;
          const dx = event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0;
          const dy = event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0;
          if (!nbNudgePending || nbNudgePending.slotId !== bSid) {
            nbPushUndo('nudge-box');
          }
          const roi = nbGetRoi(strip);
          const nextBoxes = bandsArr.map(b => {
            if (Number(b.number) !== Number(strip.selectedBoxNum)) return { cx: Number(b.cx), cy: Number(b.cy) };
            return {
              cx: Math.max(roi.x, Math.min(roi.x + roi.width - 1, Number(b.cx) + dx)),
              cy: Math.max(roi.y, Math.min(roi.y + roi.height - 1, Number(b.cy) + dy)),
            };
          });
          const bw = strip.profile?.boxW || strip.boxW;
          const bh = strip.profile?.boxH || strip.boxH;
          nbApplyOptimisticBoxes(bSid, nextBoxes, bw, bh);
          nbNudgePending = { slotId: bSid, customBoxes: nextBoxes, boxW: bw, boxH: bh };
          if (nbNudgeTimer) { clearTimeout(nbNudgeTimer); nbNudgeTimer = null; }
          if (typeof setTimeout === 'function') {
            nbNudgeTimer = setTimeout(() => {
              const job = nbNudgePending;
              nbNudgeTimer = null;
              nbNudgePending = null;
              if (job) {
                void nbUpdateStrip(job.slotId, {
                  quantMethod: 'uniform_box', boxW: job.boxW, boxH: job.boxH, customBoxes: job.customBoxes,
                });
              }
            }, 180);
          } else {
            const job = nbNudgePending;
            nbNudgePending = null;
            if (job) {
              void nbUpdateStrip(job.slotId, {
                quantMethod: 'uniform_box', boxW: job.boxW, boxH: job.boxH, customBoxes: job.customBoxes,
              });
            }
          }
          return;
        }
      }
    }
    if (event.key === 'Escape') {
      if (step1Pop.id) { event.preventDefault(); closeStep1Pop(true); return; }
      $('qa-pop').hidden = true; $('pal-bg').hidden = true; closeCloudDrawer(); closeUpdaterDrawer(); nbCloseCtxMenu();
    }
    if (event.key === ' ' || event.code === 'Space') {
      const tag = String(event.target?.tagName || '').toUpperCase();
      if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT' && !event.target?.isContentEditable &&
          state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
        spaceHeld = true;
        for (const el of document.querySelectorAll?.('[data-nb-card-viewport], [data-roi-viewport]') || []) el.classList?.add('is-space-pan');
        event.preventDefault?.();
      }
    }
    if ((event.key === 'Delete' || event.key === 'Backspace') && state.scene === 'wb' && state.quant.mode === 'wb' && state.quant.wbLayout !== 'legacy') {
      const tag = String(event.target?.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || event.target?.isContentEditable) return;
      const nb = ensureNotebook();
      const bSid = nb.selectedBoxSlotId;
      const bHit = bSid ? nbFindStrip(bSid) : null;
      if (bHit?.strip && bHit.strip.selectedBoxNum != null) {
        event.preventDefault();
        nbDeleteBox(bSid, bHit.strip.selectedBoxNum).catch(() => {});
        return;
      }
      const sid = nb.selectedSplitSlotId;
      const hit = sid ? nbFindStrip(sid) : null;
      if (hit?.strip && hit.strip.selectedSplit != null) {
        event.preventDefault();
        nbDeleteSplit(sid, hit.strip.selectedSplit).catch(() => {});
      }
    }
  });
  function releaseSpacePan() {
    if (!spaceHeld) return;
    spaceHeld = false;
    for (const el of document.querySelectorAll?.('[data-nb-card-viewport], [data-roi-viewport]') || []) el.classList?.remove('is-space-pan');
  }
  document.addEventListener('keyup', event => {
    if (event.key === ' ' || event.code === 'Space') releaseSpacePan();
  });
  window.addEventListener?.('blur', releaseSpacePan);
  async function refreshQA() {
    const ping = await call('ping');
    $('qa-content').innerHTML = `<div>Python 子进程 PID：${esc(ping.pid)} · 本地 stdin/stdout JSON Lines</div>
      <div>项目路径：${esc(state.project?.projectPath || '尚未打开')}</div>
      <div>项目文件数：${esc(state.project?.fileCount || 0)} · ImageJ：${state.image ? esc(state.image.engine) : '未启动'}</div>
      <div>当前工作区：${esc(LABELS[state.scene] || state.scene)} · 存储阶段：${esc(humanSaveStage(state.project?.saveStage || 'clean'))}</div>`;
  }
  document.addEventListener('dblclick', event => {
    const brushChip = event.target.closest?.('[data-nb-brush]');
    if (brushChip && state.scene === 'wb' && state.quant.mode === 'wb') {
      event.preventDefault?.();
      ensureNotebook().renamingGroup = brushChip.dataset.nbBrush;
      render();
      return;
    }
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
  document.addEventListener('input', event => {
    const vis = event.target?.dataset?.nbVisual;
    if (vis) {
      const [sid, kind] = vis.split('|'), hit = nbFindStrip(sid);
      if (hit) {
        const v = Number(event.target.value);
        if (Number.isFinite(v)) {
          if (kind === 'brightness') { hit.strip.visualBrightness = v; const lb = $('nb-vb-' + sid); if (lb) lb.textContent = v.toFixed(2); }
          else { hit.strip.visualContrast = v; const lc = $('nb-vc-' + sid); if (lc) lc.textContent = v.toFixed(2); }
          nbApplyVisualToSlot(sid);
          nbScheduleSave();
        }
      }
      return;
    }
    const rotSid = event.target?.dataset?.nbRotInput;
    if (rotSid) {
      const ang = Number(event.target.value);
      if (Number.isFinite(ang)) nbScheduleRotate(rotSid, ang, 180);
      return;
    }
    if (event.target?.id === 'nonwb-preview-brightness' || event.target?.id === 'nonwb-preview-contrast') {
      const v = Number(event.target.value);
      if (Number.isFinite(v)) {
        if (event.target.id === 'nonwb-preview-brightness') {
          state.quant.previewBrightness = v;
          const lb = $('nonwb-pb-val'); if (lb) lb.textContent = `${Math.round(v * 100)}%`;
        } else {
          state.quant.previewContrast = v;
          const lc = $('nonwb-pc-val'); if (lc) lc.textContent = `${Math.round(v * 100)}%`;
        }
        applyNonWbPreviewFilterDom();
      }
      return;
    }
    if (event.target?.id === 'scale-known-length' && state.quant.scaleLine) {
      const kv = Number(event.target.value);
      state.quant.scaleLine.knownLength = event.target.value;
      const unit = $('scale-known-unit')?.value === 'mm' ? 'mm' : 'um';
      const umPx = (Number.isFinite(kv) && kv > 0 && state.quant.scaleLine.pixelLen > 0)
        ? ((unit === 'mm' ? kv * 1000 : kv) / state.quant.scaleLine.pixelLen) : 0;
      const calc = $('scale-pop-calc');
      if (calc) calc.innerHTML = `换算比例：<strong>${umPx > 0 && Number.isFinite(umPx) ? `${umPx.toPrecision(4)} μm/px` : '—'}</strong>（写入 ImageJ1 Calibration）`;
    }
  });
  document.addEventListener('paste', async event => {
    if (state.scene !== 'wb' || !state.project) return;
    const ae = document.activeElement;
    if (ae) {
      const tag = String(ae.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || Boolean(ae.isContentEditable)) return;
    }
    const items = event.clipboardData?.items;
    if (!items || !items.length) return;
    let imgFile = null;
    for (const it of items) {
      if (it && typeof it.type === 'string' && it.type.startsWith('image/')) {
        imgFile = it.getAsFile?.();
        if (imgFile) break;
      }
    }
    if (!imgFile) return;
    event.preventDefault();
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('读取剪贴板图片失败'));
        reader.readAsDataURL(imgFile);
      });
      if (!dataUrl) return;
      const res = await call('project.import_image_bytes', {
        dataBase64: dataUrl,
        filenameHint: imgFile.name || 'clipboard.png',
      });
      await window.__imagesImported({ ok: true, result: res, error: null });
      toast('已从剪贴板 ⌘V 直接贴图并载入');
    } catch (err) {
      showError(err);
    }
  });
  document.addEventListener('contextmenu', event => {
    const brushChip = event.target.closest?.('[data-nb-brush]');
    if (brushChip && state.scene === 'wb' && state.quant.mode === 'wb') {
      event.preventDefault?.();
      nbOpenGroupCtxMenu(brushChip.dataset.nbBrush, event.clientX, event.clientY);
      return;
    }
    const prevSvg = event.target.closest?.('.wb-nb-preview-svg');
    if (prevSvg) {
      event.preventDefault?.();
      nbOpenSvgCtxMenu(event.clientX, event.clientY);
      return;
    }
    const sp = event.target.closest?.('[data-nb-split-drag], [data-nb-split-group]');
    if (sp && !event.target.closest?.('[data-nb-split-del]')) {
      event.preventDefault?.();
      const sid = sp.dataset.nbSlot;
      const pos = Number(sp.dataset.nbSplitDrag ?? sp.dataset.nbSplitGroup);
      if (sid && Number.isFinite(pos)) nbDeleteSplit(sid, pos).catch(() => {});
      return;
    }
    const cvp = event.target.closest?.('[data-nb-card-viewport]');
    if (cvp) {
      event.preventDefault?.();
      if (Date.now() < nbSuppressCtxMenuUntil) return;
      const bx = event.target.closest?.('[data-nb-box-drag]');
      const bandNum = bx && !event.target.closest?.('[data-nb-box-del]') ? Number(bx.dataset.nbBoxDrag) : null;
      nbOpenCtxMenu(cvp.dataset.nbCardViewport, bandNum, event.clientX, event.clientY);
      return;
    }
    const rvp = event.target.closest?.('[data-roi-viewport]');
    if (rvp) {
      event.preventDefault?.();
      return;
    }
    const peakCanvas = event.target.closest?.('.wb-nb-strip-canvas[data-nb-canvas]');
    if (peakCanvas) {
      event.preventDefault?.();
      nbOpenCtxMenu(peakCanvas.dataset.nbCanvas, null, event.clientX, event.clientY);
    }
  });
  document.addEventListener('pointerover', event => {
    const subBtn = event.target.closest?.('[data-nb-ctx-sub]');
    if (subBtn && nbCtxState) {
      nbRenderCtxSubmenu(subBtn);
      return;
    }
    if (nbCtxState && event.target.closest?.('#wb-nb-ctx-menu') && !event.target.closest?.('[data-nb-ctx-sub]')) {
      document.getElementById?.('wb-nb-ctx-sub')?.remove?.();
      for (const el of document.querySelectorAll?.('[data-nb-ctx-sub]') || []) el.classList?.remove('is-open');
    }
  });
  document.addEventListener('wheel', event => {
    const cvp = event.target.closest?.('[data-nb-card-viewport]');
    if (cvp) {
      if (!(event.ctrlKey || event.metaKey)) return;
      if (!event.deltaY) return;
      event.preventDefault?.();
      const sid = cvp.dataset.nbCardViewport, hit = nbFindStrip(sid);
      if (!hit) return;
      const vr = cvp.getBoundingClientRect?.() || { left: 0, top: 0 };
      const cur = Math.max(1, Number(hit.strip.cardZoom || 1));
      const next = cur * Math.exp(-event.deltaY * 0.0025);
      nbSetCardZoom(sid, next, event.clientX - vr.left, event.clientY - vr.top);
      return;
    }
    const vp = event.target.closest?.('[data-roi-viewport]');
    if (!vp) return;
    if (!(event.ctrlKey || event.metaKey)) return;
    if (!event.deltaY) return;
    event.preventDefault?.();
    const sid = vp.dataset.roiViewport, hit = nbFindStrip(sid);
    if (!hit) return;
    const box = vp.getBoundingClientRect?.();
    const ax = box?.width > 0 ? event.clientX - box.left : null;
    const ay = box?.height > 0 ? event.clientY - box.top : null;
    const cur = Math.max(1, Number(hit.strip.roiZoom || 1));
    const next = cur * Math.exp(-event.deltaY * 0.0025);
    nbSetRoiZoom(sid, next, ax, ay);
  }, { passive: false });
  function nbRoiPointerToPx(vp, clientX, clientY) {
    const sid = vp.dataset.roiViewport, srcW = Math.max(1, Number(vp.dataset.srcW || 1)), srcH = Math.max(1, Number(vp.dataset.srcH || 1));
    const stageEl = vp.querySelector?.(`[data-roi-stage="${sid}"]`) || vp.querySelector?.(`[data-roi-world="${sid}"]`);
    const sr = stageEl?.getBoundingClientRect?.();
    if (sr?.width > 0 && sr?.height > 0) {
      const { nx, ny } = nbRoiNormFromRect(sr, clientX, clientY);
      return { x: nx * srcW, y: ny * srcH, srcW, srcH, nx, ny };
    }
    const baseW = Math.max(1, Number(vp.dataset.baseW || srcW)), baseH = Math.max(1, Number(vp.dataset.baseH || srcH));
    const vr = vp.getBoundingClientRect?.() || { left: 0, top: 0 };
    const hit = nbFindStrip(sid), s = hit?.strip || {};
    const z = Math.max(1, Number(s.roiZoom || 1));
    const lx = ((clientX - vr.left) - Number(s.roiPanX || 0)) / z;
    const ly = ((clientY - vr.top) - Number(s.roiPanY || 0)) / z;
    const nx = Math.max(0, Math.min(1, lx / baseW)), ny = Math.max(0, Math.min(1, ly / baseH));
    return { x: nx * srcW, y: ny * srcH, srcW, srcH, nx, ny };
  }
  function nbPaintRoiBox(vp, roi) {
    const sid = vp.dataset.roiViewport, box = vp.querySelector?.(`[data-roi-box="${sid}"]`);
    if (!box || !roi) return;
    const srcW = Math.max(1, Number(vp.dataset.srcW || 1)), srcH = Math.max(1, Number(vp.dataset.srcH || 1));
    box.style.left = `${(roi.x / srcW * 100).toFixed(3)}%`;
    box.style.top = `${(roi.y / srcH * 100).toFixed(3)}%`;
    box.style.width = `${Math.max(0.5, roi.width / srcW * 100).toFixed(3)}%`;
    box.style.height = `${Math.max(0.5, roi.height / srcH * 100).toFixed(3)}%`;
  }
  function nbSplitNeighborBounds(strip, origPos) {
    const cur = (strip?.profile?.boundaries || []).map(Number).filter(Number.isFinite).sort((a, b) => a - b);
    const { start, end } = nbStripRoiSpan(strip);
    const idx = cur.findIndex(v => Math.abs(v - Number(origPos)) <= 0.5);
    if (idx <= 0 || idx >= cur.length - 1) return { lo: start + 2, hi: end - 2 };
    const lo = Math.max(start + 2, Math.round(cur[idx - 1]) + 2);
    const hi = Math.min(end - 2, Math.round(cur[idx + 1]) - 2);
    return lo <= hi ? { lo, hi } : { lo: Math.round(origPos), hi: Math.round(origPos) };
  }
  function nbPaintStampGhost(ov, strip, cx, cy, bw, bh, bgPx, labelText = '') {
    if (!ov) return;
    const roi = nbGetRoi(strip);
    const rx = roi.x, ry = roi.y, rw = Math.max(1, roi.width), rh = Math.max(1, roi.height);
    const sid = strip.slotId;
    const x0 = Math.max(rx, Math.min(rx + rw - bw, cx - bw / 2));
    const y0 = Math.max(ry, Math.min(ry + rh - bh, cy - bh / 2));
    const gh = ov.querySelector?.(`[data-nb-stamp-ghost="${sid}"]`);
    const gu = ov.querySelector?.(`[data-nb-ghost-u="${sid}"]`);
    const gl = ov.querySelector?.(`[data-nb-ghost-l="${sid}"]`);
    const pill = ov.querySelector?.(`[data-nb-size-pill="${sid}"]`);
    if (gh) {
      gh.style.left = `${((x0 - rx) / rw * 100).toFixed(2)}%`;
      gh.style.top = `${((y0 - ry) / rh * 100).toFixed(2)}%`;
      gh.style.width = `${(bw / rw * 100).toFixed(2)}%`;
      gh.style.height = `${(bh / rh * 100).toFixed(2)}%`;
      gh.hidden = false; gh.removeAttribute?.('hidden');
    }
    if (gu) {
      const uy = Math.max(ry, y0 - bgPx), uh = Math.max(0, y0 - uy);
      gu.style.left = `${((x0 - rx) / rw * 100).toFixed(2)}%`;
      gu.style.top = `${((uy - ry) / rh * 100).toFixed(2)}%`;
      gu.style.width = `${(bw / rw * 100).toFixed(2)}%`;
      gu.style.height = `${(uh / rh * 100).toFixed(2)}%`;
      gu.hidden = uh <= 0; if (uh > 0) gu.removeAttribute?.('hidden'); else gu.setAttribute?.('hidden', '');
    }
    if (gl) {
      const ly = y0 + bh, lh = Math.max(0, Math.min(ry + rh, ly + bgPx) - ly);
      gl.style.left = `${((x0 - rx) / rw * 100).toFixed(2)}%`;
      gl.style.top = `${((ly - ry) / rh * 100).toFixed(2)}%`;
      gl.style.width = `${(bw / rw * 100).toFixed(2)}%`;
      gl.style.height = `${(lh / rh * 100).toFixed(2)}%`;
      gl.hidden = lh <= 0; if (lh > 0) gl.removeAttribute?.('hidden'); else gl.setAttribute?.('hidden', '');
    }
    if (pill && labelText) {
      pill.textContent = labelText;
      pill.style.left = `${((x0 + bw / 2 - rx) / rw * 100).toFixed(2)}%`;
      pill.style.top = `${Math.max(10, (y0 - ry) / rh * 100).toFixed(2)}%`;
      pill.hidden = false; pill.removeAttribute?.('hidden');
    }
  }
  function nbHideStampGhost(ov, sid) {
    if (!ov) return;
    for (const sel of [`[data-nb-stamp-ghost="${sid}"]`, `[data-nb-ghost-u="${sid}"]`, `[data-nb-ghost-l="${sid}"]`, `[data-nb-size-pill="${sid}"]`]) {
      const el = ov.querySelector?.(sel);
      if (el) { el.hidden = true; el.setAttribute?.('hidden', ''); }
    }
  }
  function nbPaintLiveUniformBoxes(ov, strip, boxes, bgPx) {
    if (!ov) return;
    const roi = nbGetRoi(strip);
    const rx = roi.x, ry = roi.y, rw = Math.max(1, roi.width), rh = Math.max(1, roi.height);
    for (const b of boxes) {
      const el = ov.querySelector?.(`[data-nb-box-drag="${b.number}"]`);
      if (el) {
        el.style.left = `${((b.x - rx) / rw * 100).toFixed(2)}%`;
        el.style.top = `${((b.y - ry) / rh * 100).toFixed(2)}%`;
        el.style.width = `${(b.width / rw * 100).toFixed(2)}%`;
        el.style.height = `${(b.height / rh * 100).toFixed(2)}%`;
      }
      const gu = ov.querySelector?.(`[data-nb-ring-u="${b.number}"]`);
      if (gu) {
        const uy = Math.max(ry, b.y - bgPx), uh = Math.max(0, b.y - uy);
        gu.style.left = `${((b.x - rx) / rw * 100).toFixed(2)}%`;
        gu.style.top = `${((uy - ry) / rh * 100).toFixed(2)}%`;
        gu.style.width = `${(b.width / rw * 100).toFixed(2)}%`;
        gu.style.height = `${(uh / rh * 100).toFixed(2)}%`;
      }
      const gl = ov.querySelector?.(`[data-nb-ring-l="${b.number}"]`);
      if (gl) {
        const ly = b.y + b.height, lh = Math.max(0, Math.min(ry + rh, ly + bgPx) - ly);
        gl.style.left = `${((b.x - rx) / rw * 100).toFixed(2)}%`;
        gl.style.top = `${((ly - ry) / rh * 100).toFixed(2)}%`;
        gl.style.width = `${(b.width / rw * 100).toFixed(2)}%`;
        gl.style.height = `${(lh / rh * 100).toFixed(2)}%`;
      }
    }
  }
  document.addEventListener('pointerdown', event => {
    if (nbCtxState && !event.target.closest?.('#wb-nb-ctx-menu') && !event.target.closest?.('#wb-nb-ctx-sub')) {
      nbCloseCtxMenu();
    }
    // Right-button pan (>=4px) vs short right-click custom menu (<4px) on card & ROI viewports!
    if (event.button === 2) {
      const rCard = event.target.closest?.('[data-nb-card-viewport]');
      const rRoi = event.target.closest?.('[data-roi-viewport]');
      const rVp = rCard || rRoi;
      if (rVp && !event.target.closest?.('button, input, select')) {
        const spHit = rCard ? event.target.closest?.('[data-nb-split-drag], [data-nb-split-group]') : null;
        if (spHit && !event.target.closest?.('[data-nb-split-del]')) return;
        const bx = rCard ? event.target.closest?.('[data-nb-box-drag]') : null;
        const bandNum = bx && !event.target.closest?.('[data-nb-box-del]') ? Number(bx.dataset.nbBoxDrag) : null;
        nbRightPan = {
          pointerId: event.pointerId, vp: rVp,
          kind: rCard ? 'card' : 'roi',
          slotId: rCard ? rCard.dataset.nbCardViewport : rRoi.dataset.roiViewport,
          bandNumber: bandNum,
          startX: event.clientX, startY: event.clientY,
          scrollL0: Number(rVp.scrollLeft || 0), scrollT0: Number(rVp.scrollTop || 0),
          moved: false,
        };
        try { rVp.setPointerCapture?.(event.pointerId); } catch (_) {}
      }
      return;
    }
    // 0. Main-card silent pan shortcuts: Space+drag or middle-click on outer viewport.
    const panVp = event.target.closest?.('[data-nb-card-viewport]');
    if (panVp && !event.target.closest?.('button, input, select')) {
      const sid = panVp.dataset.nbCardViewport, hit = nbFindStrip(sid);
      const wantPan = hit && ((spaceHeld && event.button === 0) || event.button === 1);
      if (wantPan && beginDrag(event, panVp, () => { nbBoxDrag = null; panVp.classList?.remove('is-panning'); }, [0, 1])) {
        panVp.classList?.add('is-panning');
        nbBoxDrag = {
          mode: 'cardPan', pointerId: event.pointerId, slotId: sid, cvp: panVp,
          startX: event.clientX, startY: event.clientY,
          scrollL0: Number(panVp.scrollLeft || 0), scrollT0: Number(panVp.scrollTop || 0),
        };
        return;
      }
    }
    // 1. Resize handle (8-direction uniform sync resize for ALL boxes!).
    const boxHandle = event.target.closest?.('[data-nb-box-handle]');
    if (boxHandle && event.button === 0) {
      const sid = boxHandle.dataset.nbSlot, handle = boxHandle.dataset.nbBoxHandle;
      const num = Number(boxHandle.dataset.nbBoxNum);
      const ov = boxHandle.closest?.('[data-nb-box-overlay]');
      const hit = nbFindStrip(sid);
      const boxBands = hit?.strip?.profile?.bands || [];
      const origBand = boxBands.find(b => Number(b.number) === num);
      if (origBand?.box && ov && beginDrag(event, boxHandle, completed => {
        const d = nbBoxDrag; nbBoxDrag = null;
        if (!d) return;
        nbHideStampGhost(d.ov, d.slotId);
        if (completed && d.moved && d.lastResult) {
          nbPushUndo('resize-boxes');
          const sorted = d.lastResult.boxes.map(b => ({ cx: b.cx, cy: b.cy })).sort((a, b) => a.cx - b.cx);
          nbApplyOptimisticBoxes(d.slotId, sorted, d.lastResult.boxW, d.lastResult.boxH);
          void nbUpdateStrip(d.slotId, { quantMethod: 'uniform_box', boxW: d.lastResult.boxW, boxH: d.lastResult.boxH, customBoxes: sorted });
        }
      })) {
        const origBox = { ...origBand.box, number: origBand.number };
        const allBoxes = boxBands.map(b => ({ number: b.number, cx: Number(b.cx), cy: Number(b.cy) }));
        nbBoxDrag = {
          mode: 'resize', pointerId: event.pointerId, slotId: sid, ov, handle,
          origBox, allBoxes, bgPx: Number(hit.strip.profile?.bgBandPx || hit.strip.bgBandPx || 8),
          lastResult: null, moved: false,
        };
      }
      return;
    }
    // Alt/Option translates the whole row, with one shared image-bound delta.
    const boxHit = event.target.closest?.('[data-nb-box-drag]');
    if (boxHit && !event.target.closest?.('[data-nb-box-del]') && event.button === 0) {
      const sid = boxHit.dataset.nbSlot, num = Number(boxHit.dataset.nbBoxDrag);
      const ov = boxHit.closest?.('[data-nb-box-overlay]');
      const hit = nbFindStrip(sid);
      const boxBands = hit?.strip?.profile?.bands || [];
      const band = boxBands.find(b => Number(b.number) === num);
      if (band?.box && ov && beginDrag(event, boxHit, completed => {
        const d = nbBoxDrag; nbBoxDrag = null;
        if (!d) return;
        const h2 = nbFindStrip(d.slotId);
        if (completed && d.moved && d.lastBoxes && h2?.strip) {
          nbPushUndo('move-box');
          const sorted = d.lastBoxes.map(b => ({ cx: b.cx, cy: b.cy })).sort((a, b) => a.cx - b.cx);
          nbApplyOptimisticBoxes(d.slotId, sorted, h2.strip.profile?.boxW, h2.strip.profile?.boxH);
          void nbUpdateStrip(d.slotId, { quantMethod: 'uniform_box', boxW: h2.strip.profile?.boxW, boxH: h2.strip.profile?.boxH, customBoxes: sorted });
        } else if (completed && h2?.strip) {
          h2.strip.selectedBoxNum = d.num;
          ensureNotebook().selectedBoxSlotId = d.slotId;
          if (!nbPatchStripCard(d.slotId)) nbPreserveScroll(renderWbNotebook);
        }
      })) {
        const pt0 = nbBoxStagePoint(ov, hit.strip, event.clientX, event.clientY);
        nbBoxDrag = {
          mode: 'moveOne', all: event.altKey, pointerId: event.pointerId, slotId: sid, ov, num,
          startPt: pt0, bgPx: Number(hit.strip.profile?.bgBandPx || hit.strip.bgBandPx || 8),
          origBoxes: boxBands.map(b => ({ number: b.number, cx: Number(b.cx), cy: Number(b.cy), x: Number(b.box.x), y: Number(b.box.y), width: Number(b.box.width), height: Number(b.box.height) })),
          lastBoxes: null, moved: false,
        };
      }
      return;
    }
    // 3. Blank area on uniform_box overlay (0 boxes: drawFirst | >=1 boxes: stamp).
    const boxOv = event.target.closest?.('[data-nb-box-overlay]');
    if (boxOv && !event.target.closest?.('[data-nb-box-del]') && event.button === 0) {
      const sid = boxOv.dataset.nbBoxOverlay, hit = nbFindStrip(sid);
      if (!hit?.strip?.profile) return;
      const curBands = hit.strip.profile.bands || [];
      const bgPx = Number(hit.strip.profile?.bgBandPx || hit.strip.bgBandPx || 8);
      const pt0 = nbBoxStagePoint(boxOv, hit.strip, event.clientX, event.clientY);
      if (curBands.length === 0) {
        if (beginDrag(event, boxOv, completed => {
          const d = nbBoxDrag; nbBoxDrag = null;
          if (!d) return;
          nbHideStampGhost(d.ov, d.slotId);
          if (completed && d.curBox && d.curBox.width >= 6 && d.curBox.height >= 6) {
            nbPushUndo('draw-first-box');
            const c = [{ cx: d.curBox.x + d.curBox.width / 2, cy: d.curBox.y + d.curBox.height / 2 }];
            nbApplyOptimisticBoxes(d.slotId, c, d.curBox.width, d.curBox.height);
            void nbUpdateStrip(d.slotId, {
              quantMethod: 'uniform_box', boxW: d.curBox.width, boxH: d.curBox.height,
              customBoxes: c,
            });
          }
        })) {
          nbBoxDrag = { mode: 'drawFirst', pointerId: event.pointerId, slotId: sid, ov: boxOv, startPt: pt0, bgPx, curBox: { x: pt0.x, y: pt0.y, width: 0, height: 0 } };
        }
      } else {
        const bw = Math.max(8, Number(hit.strip.profile.boxW || hit.strip.boxW || 40));
        const bh = Math.max(8, Number(hit.strip.profile.boxH || hit.strip.boxH || 24));
        if (beginDrag(event, boxOv, completed => {
          const d = nbBoxDrag; nbBoxDrag = null;
          if (!d) return;
          nbHideStampGhost(d.ov, d.slotId);
          const h2 = nbFindStrip(d.slotId);
          if (completed && !d.panned && h2?.strip?.profile) {
            nbPushUndo('stamp-box');
            const next = [...(h2.strip.profile.bands || []).map(b => ({ cx: b.cx, cy: b.cy })), { cx: d.cx, cy: d.cy }].sort((a, b) => a.cx - b.cx);
            nbApplyOptimisticBoxes(d.slotId, next, d.bw, d.bh);
            void nbUpdateStrip(d.slotId, { quantMethod: 'uniform_box', boxW: d.bw, boxH: d.bh, customBoxes: next });
          }
        })) {
          const vp = boxOv.closest?.('[data-nb-card-viewport]');
          nbBoxDrag = { mode: 'stamp', pan: nbFullBox(hit.strip) && vp, startX:event.clientX, startY:event.clientY,
            sl:vp?.scrollLeft, st:vp?.scrollTop, pointerId: event.pointerId, slotId: sid, ov: boxOv, bw, bh, bgPx, cx: pt0.x, cy: pt0.y };
          nbPaintStampGhost(boxOv, hit.strip, pt0.x, pt0.y, bw, bh, bgPx, `L${curBands.length + 1}`);
        }
      }
      return;
    }
    // Peak mode full-image big-box redraw.
    const peakDraw = event.target.closest?.('[data-nb-peak-draw]');
    if (peakDraw && event.button === 0) {
      const sid = peakDraw.dataset.nbPeakDraw, hit = nbFindStrip(sid);
      const stageEl = peakDraw.closest?.('.wb-nb-strip-stage');
      if (hit?.strip && stageEl && beginDrag(event, peakDraw, completed => {
        const d = nbPeakRoiDrag; nbPeakRoiDrag = null;
        if (!d) return;
        d.boxEl?.classList?.remove('is-dragging');
        if (completed && d.curRoi && d.curRoi.width >= 12 && d.curRoi.height >= 12) {
          nbPushUndo('peak-roi-draw');
          void nbUpdateStrip(d.slotId, { cropRoi: d.curRoi, quantMethod: 'profile_peak', resetSplits: true, peakRedrawDone: true });
        }
      })) {
        const imgEl = stageEl.querySelector?.(`#nb-img-${sid}`);
        const imgSrc = imgEl?.getAttribute?.('src') || '';
        const srcW = Math.max(1, Number(hit.strip.sourceWidth || hit.strip.profile?.width || 1));
        const srcH = Math.max(1, Number(hit.strip.sourceHeight || hit.strip.profile?.height || 1));
        const showingFull = !hit.strip.cropRoi || (!!hit.strip.peakFullRedraw && !!hit.strip.fullPreviewDataURL && imgSrc === hit.strip.fullPreviewDataURL);
        const drawBase = showingFull ? { x: 0, y: 0, width: srcW, height: srcH } : nbGetRoi(hit.strip);
        const rect = stageEl.getBoundingClientRect?.() || { left: 0, top: 0, width: 1, height: 1 };
        const x0 = drawBase.x + Math.max(0, Math.min(1, (event.clientX - rect.left) / Math.max(1, rect.width))) * drawBase.width;
        const y0 = drawBase.y + Math.max(0, Math.min(1, (event.clientY - rect.top) / Math.max(1, rect.height))) * drawBase.height;
        peakDraw.classList?.add('is-dragging');
        nbPeakRoiDrag = { mode: 'draw', pointerId: event.pointerId, slotId: sid, stageEl, boxEl: peakDraw, srcW, srcH, baseRoi: drawBase, startX: x0, startY: y0, curRoi: null, moved: false };
      }
      return;
    }
    // Peak mode draggable big ROI box edge/corner handles.
    const peakHandle = event.target.closest?.('[data-nb-peak-handle]');
    if (peakHandle && event.button === 0) {
      const sid = peakHandle.dataset.nbSlot, handle = peakHandle.dataset.nbPeakHandle;
      const boxEl = peakHandle.closest?.('[data-nb-peak-roi]');
      const stageEl = peakHandle.closest?.('.wb-nb-strip-stage');
      const hit = nbFindStrip(sid);
      if (hit?.strip?.profile && boxEl && stageEl && beginDrag(event, peakHandle, completed => {
        const d = nbPeakRoiDrag; nbPeakRoiDrag = null;
        if (!d) return;
        d.boxEl?.classList?.remove('is-dragging');
        d.stageEl?.classList?.remove('is-peak-resizing');
        if (completed && d.moved && d.curRoi && d.curRoi.width >= 12 && d.curRoi.height >= 12) {
          nbPushUndo('peak-roi-resize');
          void nbUpdateStrip(d.slotId, { cropRoi: d.curRoi, quantMethod: 'profile_peak', resetSplits: false });
        } else {
          if (d.boxEl?.style) { d.boxEl.style.left = '0'; d.boxEl.style.top = '0'; d.boxEl.style.right = '0'; d.boxEl.style.bottom = '0'; d.boxEl.style.width = ''; d.boxEl.style.height = ''; }
          const pill = d.boxEl?.querySelector?.(`[data-nb-peak-pill="${d.slotId}"]`);
          if (pill) { pill.hidden = true; pill.setAttribute?.('hidden', ''); }
        }
      })) {
        const roi = nbGetRoi(hit.strip);
        const srcW = Math.max(1, Number(hit.strip.sourceWidth || hit.strip.profile?.width || roi.width));
        const srcH = Math.max(1, Number(hit.strip.sourceHeight || hit.strip.profile?.height || roi.height));
        boxEl.classList?.add('is-dragging');
        stageEl.classList?.add('is-peak-resizing');
        nbPeakRoiDrag = { mode: 'resize', handle, pointerId: event.pointerId, slotId: sid, stageEl, boxEl, srcW, srcH, baseRoi: { ...roi }, curRoi: { ...roi }, moved: false };
        const pill = boxEl.querySelector?.(`[data-nb-peak-pill="${sid}"]`);
        if (pill) { pill.textContent = `${Math.round(roi.width)} × ${Math.round(roi.height)} px`; pill.hidden = false; pill.removeAttribute?.('hidden'); }
      }
      return;
    }
    const splitHit = event.target.closest?.('[data-nb-split-drag]');
    if (splitHit && !event.target.closest?.('[data-nb-split-del]') && event.button === 0) {
      const sid = splitHit.dataset.nbSlot, origPos = Number(splitHit.dataset.nbSplitDrag);
      const hit = nbFindStrip(sid);
      const svg = splitHit.closest?.('[data-nb-profile-svg]');
      const ov = splitHit.closest?.('[data-nb-strip-overlay]');
      const host = svg || ov;
      if (hit?.strip?.profile && host && beginDrag(event, splitHit, completed => {
        const d = nbSplitDrag; nbSplitDrag = null;
        if (!d) return;
        const h2 = nbFindStrip(d.slotId);
        if (completed && h2?.strip?.profile && d.moved && d.curPos !== d.origPos) {
          nbPushUndo('move-split');
          const next = nbNextSplitBoundaries(h2.strip, 'move', d.curPos, d.origPos);
          h2.strip.selectedSplit = d.curPos;
          void nbUpdateStrip(d.slotId, { boundaries: next });
        } else if (d.moved) {
          nbPatchStripCard(d.slotId);
        } else {
          splitHit.closest?.('.wb-split-group')?.classList.remove('is-dragging');
        }
      })) {
        const { start, end } = nbStripRoiSpan(hit.strip);
        const minX = svg ? Number(svg.dataset.minX ?? start) : Number(ov.dataset.minX ?? start);
        const maxX = svg ? Number(svg.dataset.maxX ?? end) : minX + Math.max(1, Number(ov.dataset.spanX ?? (end - start)));
        const { lo, hi } = nbSplitNeighborBounds(hit.strip, origPos);
        nbSplitDrag = {
          pointerId: event.pointerId, slotId: sid, mode: svg ? 'svg' : 'strip',
          host, minX, maxX, lo, hi, origPos, curPos: origPos, startX: event.clientX, moved: false,
        };
        hit.strip.selectedSplit = origPos;
        ensureNotebook().selectedBoxSlotId = null;
        ensureNotebook().selectedSplitSlotId = sid;
        for (const node of document.querySelectorAll?.('.wb-split-group.is-selected, [data-nb-split-drag].is-selected') || []) {
          node.classList.remove('is-selected');
        }
        splitHit.closest?.('.wb-split-group')?.classList.add('is-dragging', 'is-selected');
        splitHit.classList?.add('is-selected');
      }
      return;
    }
    const vp = event.target.closest?.('[data-roi-viewport]');
    if (vp && (event.button === 0 || event.button === 1)) {
      const sid = vp.dataset.roiViewport, hit = nbFindStrip(sid);
      if (!hit || !beginDrag(event, vp, completed => {
        const d = nbRoiDrag; nbRoiDrag = null;
        vp.classList?.remove('is-panning');
        if (completed && d && d.kind !== 'pan' && d.moved && d.curRoi && d.curRoi.width >= 8 && d.curRoi.height >= 8) {
          void nbUpdateStrip(d.slotId, { cropRoi: d.curRoi });
        }
      }, [0, 1])) return;
      const srcW = Math.max(1, Number(vp.dataset.srcW || 1)), srcH = Math.max(1, Number(vp.dataset.srcH || 1));
      const baseRoi = hit.strip.cropRoi || { x: 0, y: 0, width: srcW, height: srcH };
      if (event.shiftKey || spaceHeld || event.button === 1) {
        vp.classList?.add('is-panning');
        nbRoiDrag = { pointerId: event.pointerId, slotId: sid, vp, kind: 'pan', startX: event.clientX, startY: event.clientY, scrollL0: Number(vp.scrollLeft || 0), scrollT0: Number(vp.scrollTop || 0) };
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
    if (!beginDrag(event, laneEl, completed => {
      if (!nbDrag) return;
      nbDrag = null;
      if (completed) nbScheduleSave();
      render();
    })) return;
    const nb = ensureNotebook(), laneIdx = Number(laneEl.dataset.nbLane);
    const lane = nbActiveBlot().lanes.find(l => Number(l.laneIndex) === laneIdx);
    if (lane) { nbPushUndo('paint-lane'); lane.group = nb.activeBrushGroup; laneEl.classList.add('is-swept'); }
    nbDrag = { pointerId: event.pointerId, group: nb.activeBrushGroup };
  });
  document.addEventListener('pointerup', event => {
    if (nbRightPan && (event.pointerId == null || nbRightPan.pointerId === event.pointerId)) {
      const rp = nbRightPan;
      nbRightPan = null;
      rp.vp?.classList?.remove('is-panning');
      try { if (rp.vp?.hasPointerCapture?.(rp.pointerId)) rp.vp.releasePointerCapture(rp.pointerId); } catch (_) {}
      nbSuppressCtxMenuUntil = Date.now() + 450;
      if (!rp.moved && rp.kind === 'card') {
        nbOpenCtxMenu(rp.slotId, rp.bandNumber, event.clientX, event.clientY);
      }
    }
  });
  document.addEventListener('pointercancel', event => {
    if (nbRightPan && (event.pointerId == null || nbRightPan.pointerId === event.pointerId)) {
      const rp = nbRightPan; nbRightPan = null;
      rp.vp?.classList?.remove('is-panning');
    }
  });
  document.addEventListener('pointermove', event => {
    if (nbRightPan && nbRightPan.pointerId === event.pointerId) {
      const rp = nbRightPan;
      const dx = event.clientX - rp.startX, dy = event.clientY - rp.startY;
      if (!rp.moved && Math.hypot(dx, dy) >= 4) {
        rp.moved = true;
        nbCloseCtxMenu();
        rp.vp?.classList?.add('is-panning');
      }
      if (rp.moved && rp.vp) {
        rp.vp.scrollLeft = rp.scrollL0 - dx;
        rp.vp.scrollTop = rp.scrollT0 - dy;
      }
      return;
    }
    if (nbBoxDrag && nbBoxDrag.pointerId === event.pointerId) {
      const d = nbBoxDrag, hit = nbFindStrip(d.slotId);
      if (!hit?.strip) return;
      if (d.mode === 'cardPan') {
        if (d.cvp) {
          d.cvp.scrollLeft = d.scrollL0 - (event.clientX - d.startX);
          d.cvp.scrollTop = d.scrollT0 - (event.clientY - d.startY);
        }
        return;
      }
      const pt = nbBoxStagePoint(d.ov, hit.strip, event.clientX, event.clientY);
      const roi = nbGetRoi(hit.strip);
      if (d.mode === 'drawFirst') {
        const x0 = Math.min(d.startPt.x, pt.x), x1 = Math.max(d.startPt.x, pt.x);
        const y0 = Math.min(d.startPt.y, pt.y), y1 = Math.max(d.startPt.y, pt.y);
        const wPx = Math.round(x1 - x0), hPx = Math.round(y1 - y0);
        d.curBox = { x: x0, y: y0, width: wPx, height: hPx };
        if (wPx >= 2 && hPx >= 2) nbPaintStampGhost(d.ov, hit.strip, x0 + wPx / 2, y0 + hPx / 2, Math.max(2, wPx), Math.max(2, hPx), d.bgPx, `${wPx} × ${hPx} px`);
      } else if (d.mode === 'stamp') {
        if (d.pan && (d.panned || Math.hypot(event.clientX-d.startX,event.clientY-d.startY) >= 4)) {
          d.panned = true;
          nbHideStampGhost(d.ov,d.slotId);
          d.pan.scrollLeft = d.sl + d.startX-event.clientX;
          d.pan.scrollTop = d.st + d.startY-event.clientY;
          return;
        }
        d.cx = pt.x; d.cy = pt.y;
        nbPaintStampGhost(d.ov, hit.strip, pt.x, pt.y, d.bw, d.bh, d.bgPx, `L${(hit.strip.profile?.bands?.length || 0) + 1}`);
      } else if (d.mode === 'resize') {
        d.lastResult = computeUniformResize(d.origBox, d.handle, pt, roi, d.allBoxes);
        d.moved = true;
        nbPaintLiveUniformBoxes(d.ov, hit.strip, d.lastResult.boxes, d.bgPx);
        const db = d.lastResult.boxes.find(b => Number(b.number) === Number(d.origBox.number));
        if (db) {
          const pill = d.ov.querySelector?.(`[data-nb-size-pill="${d.slotId}"]`);
          if (pill) {
            pill.textContent = `${d.lastResult.boxW} × ${d.lastResult.boxH} px`;
            pill.style.left = `${((db.cx - roi.x) / Math.max(1, roi.width) * 100).toFixed(2)}%`;
            pill.style.top = `${Math.max(10, (db.y - roi.y) / Math.max(1, roi.height) * 100).toFixed(2)}%`;
            pill.hidden = false; pill.removeAttribute?.('hidden');
          }
        }
      } else if (d.mode === 'moveOne') {
        let dx = Math.round(pt.x - d.startPt.x), dy = Math.round(pt.y - d.startPt.y);
        if (d.all) {
          for (const b of d.origBoxes) {
            dx = Math.max(roi.x-b.x, Math.min(roi.x+roi.width-b.width-b.x, dx));
            dy = Math.max(roi.y-b.y, Math.min(roi.y+roi.height-b.height-b.y, dy));
          }
        }
        if (Math.abs(dx) >= 0.5 || Math.abs(dy) >= 0.5) d.moved = true;
        d.lastBoxes = d.origBoxes.map(b => {
          if (!d.all && Number(b.number) !== d.num) return b;
          const nx = Math.max(roi.x, Math.min(roi.x + roi.width - b.width, b.x + dx));
          const ny = Math.max(roi.y, Math.min(roi.y + roi.height - b.height, b.y + dy));
          return { ...b, x: nx, y: ny, cx: nx + b.width / 2, cy: ny + b.height / 2 };
        });
        nbPaintLiveUniformBoxes(d.ov, hit.strip, d.lastBoxes, d.bgPx);
      }
      return;
    }
    if (!nbBoxDrag && !nbDrag) {
      const boxOvHover = event.target?.closest?.('[data-nb-box-overlay]');
      if (boxOvHover) {
        const sid = boxOvHover.dataset.nbBoxOverlay, hit = nbFindStrip(sid);
        const hoverBands = hit?.strip?.profile?.bands || [];
        if (hoverBands.length > 0 && hit?.strip?.cardTool !== 'pan' && !spaceHeld && !event.target.closest?.('[data-nb-box-drag]') && !event.target.closest?.('[data-nb-box-handle]') && !event.target.closest?.('[data-nb-box-del]')) {
          const pt = nbBoxStagePoint(boxOvHover, hit.strip, event.clientX, event.clientY);
          const bw = Math.max(8, Number(hit.strip.profile?.boxW || hit.strip.boxW || 40));
          const bh = Math.max(8, Number(hit.strip.profile?.boxH || hit.strip.boxH || 24));
          const bgPx = Number(hit.strip.profile?.bgBandPx || hit.strip.bgBandPx || 8);
          nbPaintStampGhost(boxOvHover, hit.strip, pt.x, pt.y, bw, bh, bgPx, `L${hoverBands.length + 1} · 点击盖章`);
        } else if (hit?.strip) {
          nbHideStampGhost(boxOvHover, sid);
        }
      }
    }
    if (nbPeakRoiDrag && nbPeakRoiDrag.pointerId === event.pointerId) {
      const d = nbPeakRoiDrag;
      const sr = d.stageEl?.getBoundingClientRect?.() || { left: 0, top: 0, width: 1, height: 1 };
      const rawNx = (event.clientX - sr.left) / Math.max(1, sr.width);
      const rawNy = (event.clientY - sr.top) / Math.max(1, sr.height);
      const nx = d.mode === 'draw' ? Math.max(0, Math.min(1, rawNx)) : rawNx;
      const ny = d.mode === 'draw' ? Math.max(0, Math.min(1, rawNy)) : rawNy;
      const b = d.baseRoi;
      const px = b.x + nx * b.width, py = b.y + ny * b.height;
      let x0 = b.x, y0 = b.y, x1 = b.x + b.width, y1 = b.y + b.height;
      if (d.mode === 'draw') {
        x0 = Math.min(d.startX, px); x1 = Math.max(d.startX, px);
        y0 = Math.min(d.startY, py); y1 = Math.max(d.startY, py);
        const draft = d.boxEl?.querySelector?.(`[data-nb-peak-draft="${d.slotId}"]`);
        if (draft) {
          draft.style.left = `${((x0 - b.x) / Math.max(1, b.width) * 100).toFixed(2)}%`;
          draft.style.top = `${((y0 - b.y) / Math.max(1, b.height) * 100).toFixed(2)}%`;
          draft.style.width = `${Math.max(0.5, (x1 - x0) / Math.max(1, b.width) * 100).toFixed(2)}%`;
          draft.style.height = `${Math.max(0.5, (y1 - y0) / Math.max(1, b.height) * 100).toFixed(2)}%`;
          draft.hidden = false; draft.removeAttribute?.('hidden');
        }
      } else {
        if (d.handle.includes('w')) x0 = Math.max(0, Math.min(b.x + b.width - 12, px));
        if (d.handle.includes('e')) x1 = Math.min(d.srcW, Math.max(b.x + 12, px));
        if (d.handle.includes('n')) y0 = Math.max(0, Math.min(b.y + b.height - 12, py));
        if (d.handle.includes('s')) y1 = Math.min(d.srcH, Math.max(b.y + 12, py));
        if (d.boxEl?.style) {
          d.boxEl.style.left = `${((x0 - b.x) / Math.max(1, b.width) * 100).toFixed(2)}%`;
          d.boxEl.style.top = `${((y0 - b.y) / Math.max(1, b.height) * 100).toFixed(2)}%`;
          d.boxEl.style.width = `${((x1 - x0) / Math.max(1, b.width) * 100).toFixed(2)}%`;
          d.boxEl.style.height = `${((y1 - y0) / Math.max(1, b.height) * 100).toFixed(2)}%`;
          d.boxEl.style.right = 'auto';
          d.boxEl.style.bottom = 'auto';
        }
      }
      d.curRoi = {
        x: Math.round(Math.max(0, x0)), y: Math.round(Math.max(0, y0)),
        width: Math.round(Math.max(1, Math.min(d.srcW - Math.round(Math.max(0, x0)), x1 - x0))),
        height: Math.round(Math.max(1, Math.min(d.srcH - Math.round(Math.max(0, y0)), y1 - y0))),
      };
      d.moved = true;
      const pill = d.boxEl?.querySelector?.(`[data-nb-peak-pill="${d.slotId}"]`);
      if (pill) { pill.textContent = `${d.curRoi.width} × ${d.curRoi.height} px`; pill.hidden = false; pill.removeAttribute?.('hidden'); }
      return;
    }
    if (nbSplitDrag && nbSplitDrag.pointerId === event.pointerId) {
      const d = nbSplitDrag;
      const { pos: rawPos } = nbClientToSplitPos(d.host, d.mode, d.minX, d.maxX, event.clientX);
      const pos = Math.max(d.lo, Math.min(d.hi, rawPos));
      d.curPos = pos;
      if (Math.abs(event.clientX - d.startX) >= 2) d.moved = true;
      const span = Math.max(1, d.maxX - d.minX);
      const pct = ((pos - d.minX) / span * 100).toFixed(2);
      const px = 40 + (pos - d.minX) / span * 624;
      const svgEl = document.querySelector?.(`[data-nb-profile-svg="${d.slotId}"]`);
      const g = svgEl?.querySelector?.(`[data-nb-split-group="${d.origPos}"]`);
      if (g) {
        const line = g.querySelector?.('.wb-split-line'), hitR = g.querySelector?.('.wb-split-hit');
        const c = g.querySelector?.('.wb-split-del-hit'), tx = g.querySelector?.('.wb-split-del-x');
        if (line) { line.setAttribute('x1', px.toFixed(1)); line.setAttribute('x2', px.toFixed(1)); }
        if (hitR) hitR.setAttribute('x', (px - 10).toFixed(1));
        if (c) c.setAttribute('cx', px.toFixed(1));
        if (tx) tx.setAttribute('x', px.toFixed(1));
      }
      for (const node of document.querySelectorAll?.(`[data-nb-strip-overlay="${d.slotId}"] [data-nb-split-drag="${d.origPos}"]`) || []) {
        node.style.left = `${pct}%`;
      }
      return;
    }
    if (nbRoiDrag && nbRoiDrag.pointerId === event.pointerId) {
      const hit = nbFindStrip(nbRoiDrag.slotId);
      if (!hit) return;
      if (nbRoiDrag.kind === 'pan') {
        nbRoiDrag.vp.scrollLeft = nbRoiDrag.scrollL0 - (event.clientX - nbRoiDrag.startX);
        nbRoiDrag.vp.scrollTop = nbRoiDrag.scrollT0 - (event.clientY - nbRoiDrag.startY);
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
        if (ghost && !event.target.closest?.('[data-nb-split-drag]') && !event.target.closest?.('[data-nb-split-del]')) {
          const ratio = nbSvgRatioFromClient(svg, event.clientX);
          const sx = 40 + ratio * 624;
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
    const boxOv = event.target?.closest?.('[data-nb-box-overlay]');
    if (boxOv && !nbBoxDrag && !boxOv.contains?.(event.relatedTarget)) {
      nbHideStampGhost(boxOv, boxOv.dataset.nbBoxOverlay);
    }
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
  window.addEventListener?.('resize', () => { nbAlignBubblesToImage(); nbCloseCtxMenu(); nbCloseImgPicker(); });
  window.addEventListener?.('blur', () => { nbCloseCtxMenu(); nbCloseImgPicker(); });
  const startup = refreshProject();
  if (typeof setTimeout === 'function' && typeof window.__MAC_APP_TEST_HOOK__ !== 'function') {
    setTimeout(() => { updaterSilentLaunchCheck().catch(() => {}); }, 2500);
  }
  if (typeof window.__MAC_APP_TEST_HOOK__ === 'function') {
    window.__MAC_APP_TEST_HOOK__({ state, call, startup, refreshProject, refreshActiveScene, action,
      acceptProject, setTheme, render, configureStats, openImage, quantParams,
      refreshProfile, editProfileBoundaries, rotateImage,
      inferProteinFromFilename, formatWbPairTsv, refreshWbPairPreview,
      nbOpenStripImage, nbUpdateStrip, nbComputeResults, nbReadyResults, nbSendToPrism, ensureNotebook,
      nbScheduleSave, flushPendingWbSave, findWoundBaselineArea,
      nbSerialize, nbRestoreStrips, renderWelcome, openCloudDrawer, closeCloudDrawer,
      openUpdaterDrawer, closeUpdaterDrawer, updaterRefreshStatus, updaterCheckNow, updaterSilentLaunchCheck, updaterCancelDownload, updaterState,
      humanSaveStage,
      nbToggleMarker, nbAllStripBands, cleanPaperDisplay,
      computeContainRect, nbNextSplitBoundaries, nbDeleteSplit, nbAddSplit, nbSetRoiZoom,
      nbSvgRatioFromClient, nbClientToSplitPos, nbRoiNormFromRect, nbRoiPointerToPx, nbSplitNeighborBounds,
      nbAlignBubblesToImage, nbStripImgXSpan, nbStripRoiSpan,
      nbPatchStripCard, nbPatchResults, nbPreserveScroll, nbVisualFilterStyle, nbUniformBoxOverlayHtml,
      computeUniformResize, nbBoxStagePoint, nbSetCardZoom, nbApplyBoxLayout, nbClearBoxes, nbDeleteBox, nbGetRefStripForCopy,
      nbPreviewRotate, nbScheduleRotate, nbSetCardTool,
      nbApplyOptimisticBoxes, nbOpenCtxMenu, nbCloseCtxMenu, nbRenameGroup, nbPeakRoiBoxHtml, nbOpenGroupCtxMenu,
      nbOpenImgPicker, nbCloseImgPicker, nbPreviewPickerItem,
      nbPushUndo, nbRunHistory, nbSyncLanesToMaxActive, refreshThresholdMask, refreshTranswellStainArea, sendNonWbToPrism,
      nbBakePreviewSvgText, nbCopyPreviewSvg, cloudStatus, drawerFocusState, runAppHistory, cck8, prism });
  }
})();
