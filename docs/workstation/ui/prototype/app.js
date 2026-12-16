/* ==========================================================================
   实验档案科研工作站 · 双轨档案台（Archival Bench）离线交互原型 V1
   零外部依赖 · 纯本地运行 · 完整演示 S1 / S2 / S4 与全部关键边界状态
   ========================================================================== */
(() => {
  'use strict';

  // ---------------- 精确统计计算（S1 独立双样本 t 检验，等方差 & Welch） ----------------
  function mean(arr) {
    return arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0;
  }
  function variance(arr) {
    if (arr.length < 2) return 0;
    const m = mean(arr);
    return arr.reduce((s, v) => s + (v - m) ** 2, 0) / (arr.length - 1);
  }
  // 标准正则化不完全 Beta 函数与双侧 Student t 分布 P 值（无需外部库，误差 < 1e-11）
  function logGamma(z) {
    const g = 7;
    const p = [
      0.99999999999980993, 676.5203681218851, -1259.1392167224028,
      771.32342877765313, -176.61502916214059, 12.507343278686905,
      -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7
    ];
    if (z < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * z)) - logGamma(1 - z);
    z -= 1;
    let x = p[0];
    for (let i = 1; i < g + 2; i++) x += p[i] / (z + i);
    const t = z + g + 0.5;
    return 0.5 * Math.log(2 * Math.PI) + (z + 0.5) * Math.log(t) - t + Math.log(x);
  }
  function betacf(a, b, x) {
    const maxIt = 200, eps = 3e-13, fpMin = 1e-30;
    let qab = a + b, qap = a + 1, qam = a - 1;
    let c = 1, d = 1 - qab * x / qap;
    if (Math.abs(d) < fpMin) d = fpMin;
    d = 1 / d;
    let h = d;
    for (let m = 1; m <= maxIt; m++) {
      const m2 = 2 * m;
      let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
      d = 1 + aa * d; if (Math.abs(d) < fpMin) d = fpMin;
      c = 1 + aa / c; if (Math.abs(c) < fpMin) c = fpMin;
      d = 1 / d; h *= d * c;
      aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
      d = 1 + aa * d; if (Math.abs(d) < fpMin) d = fpMin;
      c = 1 + aa / c; if (Math.abs(c) < fpMin) c = fpMin;
      d = 1 / d;
      const del = d * c;
      h *= del;
      if (Math.abs(del - 1) < eps) break;
    }
    return h;
  }
  function betai(a, b, x) {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    const bt = Math.exp(logGamma(a + b) - logGamma(a) - logGamma(b) + a * Math.log(x) + b * Math.log(1 - x));
    return x < (a + 1) / (a + b + 2) ? bt * betacf(a, b, x) / a : 1 - bt * betacf(b, a, 1 - x) / b;
  }
  function tTestTwoSample(g1, g2, welch = false) {
    const n1 = g1.length, n2 = g2.length;
    const m1 = mean(g1), m2 = mean(g2);
    const v1 = variance(g1), v2 = variance(g2);
    let t, df;
    if (!welch) {
      df = n1 + n2 - 2;
      const sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df;
      const se = Math.sqrt(sp2 * (1 / n1 + 1 / n2));
      t = se === 0 ? 0 : (m1 - m2) / se;
    } else {
      const s1 = v1 / n1, s2 = v2 / n2;
      const se = Math.sqrt(s1 + s2);
      t = se === 0 ? 0 : (m1 - m2) / se;
      df = (s1 + s2) ** 2 / ((s1 ** 2) / (n1 - 1) + (s2 ** 2) / (n2 - 1));
    }
    const x = df / (df + t * t);
    const p = betai(df / 2, 0.5, x);
    return { m1, m2, sd1: Math.sqrt(v1), sd2: Math.sqrt(v2), t, df, p };
  }

  // ---------------- 合成 WB 8-bit 灰阶条带夹具（完全确定性、无外链） ----------------
  const WB_W = 480, WB_H = 144;
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  function createWbStrip(index, strengths) {
    let seed = 57245 + index * 89;
    const rand = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296) - 0.5;
    const pix = new Uint8Array(WB_W * WB_H);
    const bands = strengths.map((s, j) => [s, 48 + j * 96 + rand() * 5, 72 + rand() * 8, 28 + rand() * 5, 12 + rand() * 4]);
    for (let x = 0; x < WB_W; x++) {
      const streak = rand() * 3 + 2 * Math.sin(0.09 * x + index);
      for (let y = 0; y < WB_H; y++) {
        const i = y * WB_W + x;
        let z = 220 + 5 * Math.sin(x / 60 + y / 88 + index) + streak + 14 * rand();
        for (const [str, bx, by, a, b] of bands) {
          const u = x - bx, v = y - by;
          z -= str * (0.85 * Math.exp(-(((u / a) ** 4 + (v / b) ** 2) * 0.78)) + 0.15 * Math.exp(-((u / 38) ** 2 + (v / 22) ** 2)));
        }
        pix[i] = clamp(Math.round(z), 0, 255);
      }
    }
    return { id: `WB-0${index + 1}`, file: `WB-0${index + 1}.tif`, hash: `sha256:9f${index + 2}a4c8e`, pix };
  }
  const wbStrips = [
    [112, 185, 132, 193, 99],
    [174, 109, 198, 150, 185],
    [85, 165, 116, 84, 155],
    [185, 93, 161, 199, 121]
  ].map((s, idx) => createWbStrip(idx, s));

  function measureWbRoi(stripIdx, roi) {
    const pix = wbStrips[stripIdx].pix;
    let sum = 0;
    for (let y = roi.y; y < roi.y + roi.h; y++) {
      for (let x = roi.x; x < roi.x + roi.w; x++) {
        sum += pix[y * WB_W + x];
      }
    }
    return sum / (roi.w * roi.h);
  }
  const defaultWbRoi = j => ({ x: 12 + 96 * j, y: 47, w: 72, h: 50 });

  // ---------------- 应用全局状态（严格区分视图态与数据会话态） ----------------
  const state = {
    theme: 'light',
    contrast: 'normal',
    scenario: 's1', // 's1' | 's2' | 's4'
    navTab: 'files', // 'files' | 'lineage' | 'states' | 'workers'
    navOpen: true,
    inspectorTab: 'lineage', // 'props' | 'lineage' | 'history'
    inspectorOpen: true,
    focusedPane: 'grid', // 当前唯一聚焦窗格
    maximizedPane: null,
    imeComposing: false,
    darkPaper: false,

    // 边界异常演练开关（用于一次评审检验全部规范状态）
    sim: {
      stale: false,
      conflict: false,
      brokenLink: false,
      readonly: false,
      empty: false,
      loading: false,
      imeMock: false
    },

    // 场景 S1 会话数据
    s1: {
      activeGridTab: 'exp', // 'exp' (实验组/G1.xlsx) | 'ctrl' (对照组/G1.xlsx)
      profile: 'excel', // 'excel' | 'wps'
      selectedCell: { r: 2, c: 1 }, // B4 (0-indexed data row 2, col 1 = B)
      highlightLinked: false,
      welch: false,
      revision: 7,
      tx: 16,
      saveStage: 'clean', // 'clean' | 'draft_saved' | 'project_confirmed' | 'conflict' | 'readonly'
      expRows: [
        { id: '0007', b: 1, c: 4 },
        { id: '0008', b: 2, c: 5 },
        { id: '0009', b: 3, c: 6 }
      ],
      ctrlRows: [
        { id: '0101', b: 10, c: 12 },
        { id: '0102', b: 11, c: 13 },
        { id: '0103', b: 12, c: 14 }
      ],
      dirtyCells: new Set(),
      frozenSnapshot: { revision: 7, m1: 2, m2: 5, t: -3.674234614175, df: 4, p: 0.02131164113 },
      selectedField: 'live-p', // 'live-p' | 'frozen-p' | 'cite-1'
      // 严格按会话隔离的撤销/重做栈
      undoStacks: { exp: [], ctrl: [], doc: [], wb: [], refs: [] },
      redoStacks: { exp: [], ctrl: [], doc: [], wb: [], refs: [] }
    },

    // 场景 S2 WB 测量会话数据（视图关闭后会话仍独立存活）
    s2: {
      showStripPane: true,
      rightTab: 'sheet', // 'sheet' | 'prism'
      stripIndex: 1,
      roi: defaultWbRoi(2),
      brightness: 0, // 仅影响显示，不改底层像素
      showRecordedMarks: true,
      metric: 'scatter', // 'scatter' | 'sd'
      activeRow: -1,
      rows: []
    },

    // 场景 S4 文献库与引文会话数据
    s4: {
      citeStyle: 'numeric', // 'numeric' | 'author-year'
      selectedRefId: 'ref-1',
      search: '',
      mergedUndoSnapshot: null,
      refs: [
        { id: 'ref-1', authors: '张明, 李华', year: 2025, suffix: 'a', title: 'Western Blot 定量归一化的系统误差评估', journal: '生物物理学报', pages: '42–45', pdf: 'Zhang2025a.pdf', pdfOk: true, dupGroup: 'dup-1' },
        { id: 'ref-1-dup', authors: '张明, 李华', year: 2025, suffix: 'a', title: 'Western Blot 定量归一化的系统误差评估 (重复导入)', journal: '生物物理学报', pages: '42–45', pdf: 'Zhang2025a_copy.pdf', pdfOk: true, dupGroup: 'dup-1' },
        { id: 'ref-2', authors: '张明, 王磊', year: 2025, suffix: 'b', title: '跨软件科研数据溯源与版本隔离架构', journal: '实验档案与信息学', pages: '112–120', pdf: 'Zhang2025b.pdf', pdfOk: true, dupGroup: null },
        { id: 'ref-3', authors: 'Chen Y, Patel R', year: 2024, suffix: '', title: 'Reproducible Statistical Pipelines for Benchtop Microscopy', journal: 'J. Lab. Comput.', pages: '18–29', pdf: 'Chen2024.pdf', pdfOk: false, dupGroup: null }
      ],
      inTextCites: [
        { citeId: 'c1', refId: 'ref-1', page: 'p.42' },
        { citeId: 'c2', refId: 'ref-2', page: '' }
      ]
    },

    // 后台计算任务队列（演示可取消长任务）
    workers: [
      { id: 'run-8', name: '独立双样本 t 检验 (t检验-S1.prism)', status: 'done', progress: 100, detail: '输入 r7 · 耗时 18ms' }
    ]
  };

  // 初始化 S2 默认 5 条记录
  function initS2Rows() {
    state.s2.rows = [];
    for (let s = 0; s < 2; s++) {
      const count = s === 0 ? 3 : 2;
      for (let j = 0; j < count; j++) {
        const r = defaultWbRoi(j);
        state.s2.rows.push({
          strip: s,
          seq: j + 1,
          roi: { ...r },
          mean: measureWbRoi(s, r)
        });
      }
    }
  }
  initS2Rows();

  // ---------------- DOM 引用 ----------------
  const $ = id => document.getElementById(id);
  const workspaceEl = $('workspace');
  const navDrawerEl = $('nav-drawer');
  const navBodyEl = $('nav-drawer-body');
  const navTitleEl = $('nav-drawer-title');
  const inspectorDrawerEl = $('inspector-drawer');
  const inspectorBodyEl = $('inspector-body');
  const savePillEl = $('btn-save-pill');
  const savePillTextEl = $('save-pill-text');
  const paletteBackdrop = $('palette-backdrop');
  const paletteInput = $('palette-input');
  const paletteList = $('palette-list');
  const commitBackdrop = $('commit-backdrop');
  const contextMenu = $('context-menu');
  const toastStack = $('toast-stack');

  let lastTriggerEl = null;

  function toast(msg, tone = 'info', action = null) {
    const el = document.createElement('div');
    el.className = 'la-toast';
    el.dataset.tone = tone;
    const span = document.createElement('span');
    span.textContent = msg;
    el.appendChild(span);
    if (action) {
      const btn = document.createElement('button');
      btn.className = 'la-btn la-btn-sm';
      btn.textContent = action.label;
      btn.onclick = () => { action.onClick(); el.remove(); };
      el.appendChild(btn);
    }
    toastStack.appendChild(el);
    while (toastStack.children.length > 3) toastStack.firstElementChild.remove();
    if (tone !== 'danger') setTimeout(() => el.remove(), 3200);
  }

  function currentSessionKey() {
    if (state.scenario === 's1') {
      if (state.focusedPane === 'grid') return state.s1.activeGridTab;
      if (state.focusedPane === 'doc') return 'doc';
      return state.s1.activeGridTab;
    }
    if (state.scenario === 's2') return 'wb';
    return 'refs';
  }

  function currentS1Stats() {
    const bVals = state.s1.expRows.map(r => r.b);
    const cVals = state.s1.expRows.map(r => r.c);
    return tTestTwoSample(bVals, cVals, state.s1.welch);
  }

  function effectiveSaveStage() {
    if (state.sim.readonly) return 'readonly';
    if (state.sim.conflict) return 'conflict';
    return state.s1.saveStage;
  }

  // ---------------- 核心业务动作 ----------------
  function editS1Cell(tab, rowIdx, colKey, newVal) {
    if (state.sim.readonly) {
      toast('当前为只读降级模式，禁止直接修改原件会话', 'danger');
      return;
    }
    const rows = tab === 'exp' ? state.s1.expRows : state.s1.ctrlRows;
    const num = Number(newVal);
    if (!Number.isFinite(num)) {
      toast('请输入合法数值（文本编号列 A 保持字符串类型）', 'draft');
      return;
    }
    const oldVal = rows[rowIdx][colKey];
    if (oldVal === num) return;

    state.s1.undoStacks[tab].push({ rowIdx, colKey, oldVal, newVal: num, label: `修改 ${colKey.toUpperCase()}${rowIdx + 2} (${oldVal}→${num})` });
    state.s1.redoStacks[tab] = [];
    rows[rowIdx][colKey] = num;

    if (tab === 'exp') {
      state.s1.dirtyCells.add(`${rowIdx}-${colKey}`);
      state.s1.revision += 1;
      state.s1.tx += 1;
      state.s1.saveStage = 'draft_saved';
      toast(`已写入草稿 tx${state.s1.tx} · r${state.s1.revision}，动态图与正文已刷新，冻结快照保持 r${state.s1.frozenSnapshot.revision}`, 'live');
    } else {
      toast(`已更新干扰样本 对照组/G1.xlsx，实验组与论文结果未受影响`, 'info');
    }
    renderAll();
  }

  function performUndo() {
    const key = currentSessionKey();
    const stack = state.s1.undoStacks[key];
    if (!stack || !stack.length) {
      toast(`当前聚焦会话（${sessionLabel(key)}）无可撤销操作`, 'info');
      return;
    }
    const op = stack.pop();
    state.s1.redoStacks[key].push(op);

    if (key === 'exp' || key === 'ctrl') {
      const rows = key === 'exp' ? state.s1.expRows : state.s1.ctrlRows;
      rows[op.rowIdx][op.colKey] = op.oldVal;
      if (key === 'exp') {
        state.s1.revision = Math.max(7, state.s1.revision - 1);
        state.s1.tx += 1;
        if (state.s1.undoStacks.exp.length === 0) {
          state.s1.dirtyCells.clear();
          state.s1.saveStage = 'clean';
        }
      }
      toast(`已撤销「${sessionLabel(key)}」：${op.label}`, 'info');
    } else if (key === 'wb') {
      if (op.type === 'append') {
        state.s2.rows.pop();
        state.s2.stripIndex = op.row.strip;
        state.s2.roi = { ...op.row.roi };
        toast(`已撤销 WB 测量记录 (${wbStrips[op.row.strip].id})`, 'info');
      }
    } else if (key === 'refs') {
      if (op.type === 'merge') {
        state.s4.refs = op.prevRefs;
        state.s4.inTextCites = op.prevCites;
        toast('已撤销文献重复条目合并，原条目与附件均已恢复', 'live');
      }
    }
    renderAll();
  }

  function performRedo() {
    const key = currentSessionKey();
    const stack = state.s1.redoStacks[key];
    if (!stack || !stack.length) return;
    const op = stack.pop();
    state.s1.undoStacks[key].push(op);

    if (key === 'exp' || key === 'ctrl') {
      const rows = key === 'exp' ? state.s1.expRows : state.s1.ctrlRows;
      rows[op.rowIdx][op.colKey] = op.newVal;
      if (key === 'exp') {
        state.s1.revision += 1;
        state.s1.tx += 1;
        state.s1.saveStage = 'draft_saved';
      }
      toast(`已重做「${sessionLabel(key)}」：${op.label}`, 'info');
    } else if (key === 'wb' && op.type === 'append') {
      state.s2.rows.push(op.row);
      state.s2.activeRow = state.s2.rows.length - 1;
      toast('已重做 WB 测量记录', 'info');
    } else if (key === 'refs' && op.type === 'merge') {
      executeRefMerge(true);
      return;
    }
    renderAll();
  }

  function sessionLabel(key) {
    return {
      exp: '实验组/G1.xlsx',
      ctrl: '对照组/G1.xlsx',
      doc: '论文初稿.docx',
      wb: '灰度记录.xlsx (WB)',
      refs: '科研文献库'
    }[key] || key;
  }

  // S2 WB 测量并追加
  function measureAndAppendWb() {
    const s = state.s2.stripIndex;
    const r = state.s2.roi;
    const dupIdx = state.s2.rows.findIndex(item =>
      item.strip === s && item.roi.x === r.x && item.roi.y === r.y && item.roi.w === r.w && item.roi.h === r.h
    );
    if (dupIdx >= 0) {
      state.s2.activeRow = dupIdx;
      toast(`该选区已在第 ${dupIdx + 2} 行记录，已定位未重复追加`, 'info');
      renderAll();
      return;
    }
    const seq = state.s2.rows.filter(item => item.strip === s).length + 1;
    const row = { strip: s, seq, roi: { ...r }, mean: measureWbRoi(s, r) };
    state.s2.rows.push(row);
    state.s2.activeRow = state.s2.rows.length - 1;
    state.s1.undoStacks.wb.push({ type: 'append', row, label: `追加 ${wbStrips[s].id} 选区 0${seq}` });
    state.s1.redoStacks.wb = [];
    toast(`已追加 ${wbStrips[s].id} · 选区 0${seq}（均值 ${row.mean.toFixed(2)}）至 灰度记录.xlsx`, 'live');
    renderAll();
  }

  // S4 合并重复文献（可撤销）
  function executeRefMerge(isRedo = false) {
    const dup = state.s4.refs.find(r => r.id === 'ref-1-dup');
    if (!dup) {
      toast('当前没有待合并的重复文献条目', 'info');
      return;
    }
    if (!isRedo) {
      state.s1.undoStacks.refs.push({
        type: 'merge',
        label: '合并重复条目：张明等 (2025a)',
        prevRefs: JSON.parse(JSON.stringify(state.s4.refs)),
        prevCites: JSON.parse(JSON.stringify(state.s4.inTextCites))
      });
      state.s1.redoStacks.refs = [];
    }
    state.s4.refs = state.s4.refs.filter(r => r.id !== 'ref-1-dup');
    state.s4.inTextCites.forEach(c => { if (c.refId === 'ref-1-dup') c.refId = 'ref-1'; });
    state.s4.selectedRefId = 'ref-1';
    toast('已合并重复条目并保留全部附件，按 ⌘Z 可逆还原', 'live', { label: '撤销合并', onClick: performUndo });
    renderAll();
  }

  function insertCitation(refId) {
    const ref = state.s4.refs.find(r => r.id === refId);
    if (!ref) return;
    if (!state.s4.inTextCites.some(c => c.refId === refId)) {
      state.s4.inTextCites.push({ citeId: 'c' + (state.s4.inTextCites.length + 1), refId, page: 'p.18' });
    }
    state.s4.selectedRefId = refId;
    toast(`已在正文插入引文：${ref.authors} (${ref.year}${ref.suffix})`, 'live');
    renderAll();
  }

  function formatInTextCite(cite, idx) {
    const ref = state.s4.refs.find(r => r.id === cite.refId);
    if (!ref) return '[缺失引用]';
    if (state.s4.citeStyle === 'numeric') {
      return `[${idx + 1}${cite.page ? ', ' + cite.page : ''}]`;
    }
    const firstAuthor = ref.authors.split(',')[0].trim();
    return `(${firstAuthor}等, ${ref.year}${ref.suffix}${cite.page ? ', ' + cite.page : ''})`;
  }

  // ---------------- 渲染左侧抽屉 (L2b) ----------------
  function renderNavDrawer() {
    navDrawerEl.classList.toggle('is-collapsed', !state.navOpen);
    document.querySelectorAll('.la-activity-btn').forEach(btn => {
      btn.classList.toggle('is-active', btn.dataset.nav === state.navTab);
    });
    const titles = { files: '项目档案', lineage: '数据血缘图谱', states: '边界状态演练', workers: '后台任务队列' };
    navTitleEl.textContent = titles[state.navTab];

    if (state.navTab === 'files') {
      const stage = effectiveSaveStage();
      navBodyEl.innerHTML = `
        <div class="la-tree-group">
          <div class="la-tree-folder">▾ 实验组/ <span style="font-weight:400;margin-left:auto">asset-exp</span></div>
          <button class="la-tree-item ${state.scenario === 's1' && state.s1.activeGridTab === 'exp' ? 'is-selected' : ''}" data-open-file="exp">
            <span class="la-tree-left">
              <span class="la-asset-dot" style="background:var(--la-asset-tag-a)"></span>
              <span class="la-tree-name">G1.xlsx</span>
            </span>
            ${stage === 'draft_saved' ? '<span class="la-pill la-pill-draft">草稿</span>' : '<span class="la-pill la-pill-live">r' + state.s1.revision + '</span>'}
          </button>
          <button class="la-tree-item ${state.scenario === 's2' ? 'is-selected' : ''}" data-open-file="wb">
            <span class="la-tree-left">
              <span class="la-asset-dot" style="background:var(--la-asset-tag-d)"></span>
              <span class="la-tree-name">WB-01~04.tif</span>
            </span>
            <span class="la-pill la-pill-info">4 张</span>
          </button>
        </div>
        <div class="la-tree-group">
          <div class="la-tree-folder">▾ 对照组/ <span style="font-weight:400;margin-left:auto">同名干扰</span></div>
          <button class="la-tree-item ${state.scenario === 's1' && state.s1.activeGridTab === 'ctrl' ? 'is-selected' : ''}" data-open-file="ctrl">
            <span class="la-tree-left">
              <span class="la-asset-dot" style="background:var(--la-asset-tag-b)"></span>
              <span class="la-tree-name">G1.xlsx</span>
            </span>
            <span class="la-pill la-pill-readonly">原件</span>
          </button>
        </div>
        <div class="la-tree-group">
          <div class="la-tree-folder">▾ 分析、论文与文献/</div>
          <button class="la-tree-item" data-open-file="prism">
            <span class="la-tree-left">
              <span class="la-asset-dot" style="background:var(--la-asset-tag-c)"></span>
              <span class="la-tree-name">t检验-S1.prism</span>
            </span>
            <span class="la-pill ${state.sim.stale ? 'la-pill-draft' : 'la-pill-live'}">${state.sim.stale ? '过期' : '动态'}</span>
          </button>
          <button class="la-tree-item" data-open-file="doc">
            <span class="la-tree-left">
              <span class="la-asset-dot" style="background:var(--la-asset-tag-a)"></span>
              <span class="la-tree-name">论文初稿.docx</span>
            </span>
          </button>
          <button class="la-tree-item ${state.scenario === 's4' ? 'is-selected' : ''}" data-open-file="refs">
            <span class="la-tree-left">
              <span class="la-asset-dot" style="background:var(--la-asset-tag-d)"></span>
              <span class="la-tree-name">文献库 (${state.s4.refs.length})</span>
            </span>
          </button>
        </div>
        <div class="la-prop-section" style="margin-top:12px">
          <div class="la-prop-title">后台存活会话</div>
          <div style="font-size:11.5px;color:var(--la-ink-secondary)">
            • 灰度记录.xlsx（${state.s2.rows.length} 行）<br>
            <span style="color:var(--la-ink-tertiary)">关闭视图窗格不释放会话数据</span>
          </div>
        </div>
      `;
    } else if (state.navTab === 'lineage') {
      const stats = currentS1Stats();
      navBodyEl.innerHTML = `
        <div class="la-prop-section">
          <div class="la-prop-title">S1 依赖血缘 <span class="la-pill la-pill-live">无环</span></div>
          <div style="font-size:12px;display:flex;flex-direction:column;gap:8px">
            <div><strong>源表</strong>：实验组/G1.xlsx<br><span class="la-mono" style="font-size:11px;color:var(--la-ink-tertiary)">Raw!B2:C4 · r${state.s1.revision}</span></div>
            <div style="padding-left:10px;border-left:2px solid var(--la-live-solid)">
              <span class="la-pill la-pill-live">● 动态引用</span> t检验-S1.prism<br>
              <span class="la-mono" style="font-size:11px">P = ${stats.p.toFixed(5)} (r${state.s1.revision})</span>
            </div>
            <div style="padding-left:10px;border-left:2px solid var(--la-live-solid)">
              <span class="la-pill la-pill-live">● 动态字段</span> 论文初稿.docx<br>
              <span class="la-mono" style="font-size:11px">同批版本 r${state.s1.revision}</span>
            </div>
            <div style="padding-left:10px;border-left:2px solid var(--la-frozen-solid)">
              <span class="la-pill la-pill-frozen">🔒 冻结快照</span> 论文初稿.docx<br>
              <span class="la-mono" style="font-size:11px">P = ${state.s1.frozenSnapshot.p.toFixed(5)} (锁定 r${state.s1.frozenSnapshot.revision})</span>
            </div>
          </div>
        </div>
        <div class="la-prop-section" style="margin-top:8px">
          <div class="la-prop-title">干扰隔离</div>
          <div style="font-size:11.5px;color:var(--la-ink-secondary)">对照组/G1.xlsx（独立 assetId）未接入本依赖图，修改互不触发。</div>
        </div>
      `;
    } else if (state.navTab === 'states') {
      const items = [
        ['stale', '过期缓存态（上游变更未重算）'],
        ['conflict', '外部冲突态（原件已被外部改动）'],
        ['brokenLink', '引用断链态（源列删除/失联）'],
        ['readonly', '只读降级态（离线跨机/目录只读）'],
        ['empty', '空态（无窗格/空内容引导）'],
        ['loading', '加载骨架态（耗时任务占位）'],
        ['imeMock', 'IME 组合保护态（暂停快捷键）']
      ];
      navBodyEl.innerHTML = `
        <div style="font-size:11.5px;color:var(--la-ink-secondary);margin-bottom:8px">勾选任意状态，即时检视规范中定义的视觉编码与恢复路径：</div>
        <div style="display:flex;flex-direction:column;gap:6px">
          ${items.map(([k, label]) => `
            <label style="display:flex;align-items:center;gap:8px;padding:6px 8px;border:1px solid var(--la-border-default);border-radius:5px;background:var(--la-surface-canvas);cursor:pointer;font-size:12px">
              <input type="checkbox" data-sim="${k}" ${state.sim[k] ? 'checked' : ''}>
              <span>${label}</span>
            </label>
          `).join('')}
          <button class="la-btn" id="btn-sim-reset" style="margin-top:4px">恢复全部正常态</button>
        </div>
      `;
    } else {
      navBodyEl.innerHTML = `
        <div style="display:flex;flex-direction:column;gap:8px">
          <button class="la-btn la-btn-primary" id="btn-spawn-worker">模拟耗时拟合任务（可取消）</button>
          ${state.workers.map(w => `
            <div class="la-prop-section">
              <div class="la-prop-title">
                <span>${w.name}</span>
                <span class="la-pill ${w.status === 'running' ? 'la-pill-info' : w.status === 'cancelled' ? 'la-pill-draft' : 'la-pill-live'}">${w.status === 'running' ? '运行中' : w.status === 'cancelled' ? '已取消' : '完成'}</span>
              </div>
              <div style="font-size:11.5px;color:var(--la-ink-secondary);margin-bottom:6px">${w.detail}</div>
              <div style="height:4px;background:var(--la-border-default);border-radius:999px;overflow:hidden">
                <div style="height:100%;width:${w.progress}%;background:var(--la-accent-default)"></div>
              </div>
              ${w.status === 'running' ? `<button class="la-btn la-btn-sm" data-cancel-worker="${w.id}" style="margin-top:8px">取消任务</button>` : ''}
            </div>
          `).join('')}
        </div>
      `;
    }
  }

  // ---------------- 渲染中央多窗格区 (L3) ----------------
  function renderWorkspace() {
    if (state.sim.empty) {
      workspaceEl.dataset.layout = 'single';
      workspaceEl.innerHTML = `
        <section class="la-pane is-focused">
          <div class="la-empty-state">
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>
            <div style="font-size:15px;font-weight:600;color:var(--la-ink-primary)">当前没有打开的编辑窗格</div>
            <div style="font-size:12.5px;max-width:300px">关闭窗格仅释放视图，后台会话与草稿仍安全保留。可立即恢复上次布局或按 ⌘K 快速打开文件。</div>
            <div style="display:flex;gap:8px;margin-top:6px">
              <button class="la-btn la-btn-primary" id="btn-exit-empty">恢复当前场景布局</button>
              <button class="la-btn" id="btn-empty-cmd">打开命令面板 (⌘K)</button>
            </div>
          </div>
        </section>
      `;
      return;
    }

    if (state.scenario === 's1') renderS1Workspace();
    else if (state.scenario === 's2') renderS2Workspace();
    else renderS4Workspace();
  }

  function paneHeaderHtml(paneId, tabsHtml, isMax) {
    return `
      <div class="la-pane-header">
        <div class="la-tab-strip">${tabsHtml}</div>
        <div class="la-pane-actions">
          <button class="la-btn la-btn-ghost la-btn-icon la-btn-sm" data-pane-max="${paneId}" title="${isMax ? '恢复分屏 (Esc)' : '最大化聚焦此窗格'}" aria-label="切换最大化">${isMax ? '⤡' : '⤢'}</button>
        </div>
      </div>
    `;
  }

  function renderS1Workspace() {
    const max = state.maximizedPane;
    workspaceEl.dataset.layout = max ? 'single' : 's1';
    const stats = currentS1Stats();
    const isExp = state.s1.activeGridTab === 'exp';
    const rows = isExp ? state.s1.expRows : state.s1.ctrlRows;
    const sel = state.s1.selectedCell;
    const activeCellCoord = `${['A', 'B', 'C'][sel.c]}${sel.r + 2}`;
    const activeCellVal = sel.c === 0 ? rows[sel.r].id : (sel.c === 1 ? rows[sel.r].b : rows[sel.r].c);

    const gridPane = `
      <section class="la-pane la-pane-slot-0 ${state.focusedPane === 'grid' ? 'is-focused' : ''}" data-pane="grid">
        ${paneHeaderHtml('grid', `
          <button class="la-tab ${isExp ? 'is-active' : ''}" data-grid-tab="exp">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-a)"></span>
            <span class="la-tab-path">实验组/</span><span>G1.xlsx</span>
            ${state.s1.saveStage === 'draft_saved' ? '<span class="la-tab-dirty" title="草稿未确认"></span>' : ''}
          </button>
          <button class="la-tab ${!isExp ? 'is-active' : ''}" data-grid-tab="ctrl">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-b)"></span>
            <span class="la-tab-path">对照组/</span><span>G1.xlsx</span>
          </button>
        `, max === 'grid')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            <button class="la-btn la-btn-primary la-btn-sm" id="btn-s1-demo-edit" ${!isExp ? 'disabled' : ''}>
              ${state.s1.expRows[2].b === 3 ? '演示 S1：B4 改为 6' : '恢复 S1：B4 改回 3'}
            </button>
            <span class="la-divider-v"></span>
            <button class="la-btn la-btn-sm" id="btn-toggle-profile" title="切换 Excel / WPS 工具配置（不改变底层数据模型）">
              配置：${state.s1.profile === 'excel' ? 'Excel' : 'WPS 表格'}
            </button>
          </div>
          <div class="la-strip-group">
            <span class="la-pill ${isExp ? 'la-pill-live' : 'la-pill-readonly'}">${isExp ? '● 下游已链接 (2)' : '⊘ 未关联干扰样本'}</span>
          </div>
        </div>
        ${state.sim.readonly ? `<div class="la-banner la-banner-readonly"><span>⊘ 只读降级模式：原件目录不可写，仅可另存副本。</span></div>` : ''}
        ${state.sim.conflict ? `<div class="la-banner la-banner-danger"><span>! 外部冲突：磁盘上的 实验组/G1.xlsx 已被其他程序修改。</span><button class="la-btn la-btn-sm" id="btn-open-conflict">处理冲突</button></div>` : ''}
        <div class="la-formula-bar">
          <span class="la-name-box">${activeCellCoord}</span>
          <span style="font-style:italic;color:var(--la-ink-tertiary);font-family:var(--la-font-editorial)">fx</span>
          <input class="la-formula-input ${state.imeComposing || state.sim.imeMock ? 'is-composing' : ''}" id="formula-input" value="${activeCellVal}" ${sel.c === 0 || state.sim.readonly ? 'readonly' : ''} aria-label="单元格公式与数值编辑栏">
          <button class="la-btn la-btn-sm" id="btn-apply-cell" ${sel.c === 0 || state.sim.readonly ? 'disabled' : ''}>应用</button>
        </div>
        <div class="la-grid-wrap">
          ${state.sim.loading ? renderSkeletonHtml() : `
          <table class="la-grid-table" role="grid" aria-label="实验数据工作表">
            <thead>
              <tr>
                <th style="width:38px"></th>
                <th class="${sel.c === 0 ? 'is-col-active' : ''}">A · 样本编号</th>
                <th class="${sel.c === 1 ? 'is-col-active' : ''}">B · 处理组</th>
                <th class="${sel.c === 2 ? 'is-col-active' : ''}">C · 对照组</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td class="la-row-num">1</td>
                <td class="la-cell-text" style="font-weight:600;color:var(--la-ink-secondary)">编号(文本)</td>
                <td class="la-cell-num" style="font-weight:600;color:var(--la-ink-secondary)">读数 B</td>
                <td class="la-cell-num" style="font-weight:600;color:var(--la-ink-secondary)">读数 C</td>
              </tr>
              ${rows.map((row, ri) => `
                <tr>
                  <td class="la-row-num">${ri + 2}</td>
                  <td class="la-cell-text ${sel.r === ri && sel.c === 0 ? 'is-selected' : ''}" data-cell="${ri}-0">${row.id}<span class="la-cell-text-tag">TXT</span></td>
                  <td class="la-cell-num ${isExp && state.s1.highlightLinked ? 'is-linked-range' : ''} ${sel.r === ri && sel.c === 1 ? 'is-selected' : ''} ${isExp && state.s1.dirtyCells.has(`${ri}-b`) ? 'is-dirty' : ''}" data-cell="${ri}-1">${row.b}</td>
                  <td class="la-cell-num ${isExp && state.s1.highlightLinked ? 'is-linked-range' : ''} ${sel.r === ri && sel.c === 2 ? 'is-selected' : ''} ${isExp && state.s1.dirtyCells.has(`${ri}-c`) ? 'is-dirty' : ''}" data-cell="${ri}-2">${row.c}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
          `}
        </div>
        <div class="la-sheet-footer">
          <div style="display:flex;align-items:center;gap:8px">
            <span class="la-sheet-tab">Raw</span>
            <span style="color:var(--la-ink-tertiary);font-size:11.5px">前导零编号 0007 保持文本不转数字</span>
          </div>
          <span class="la-mono" style="font-size:11.5px;color:var(--la-ink-secondary)">均值 B=${mean(rows.map(r => r.b)).toFixed(2)} · C=${mean(rows.map(r => r.c)).toFixed(2)}</span>
        </div>
      </section>
    `;

    // SVG 统计图
    const maxY = Math.max(8, Math.ceil(Math.max(...state.s1.expRows.map(r => Math.max(r.b, r.c))) + 1));
    const yPos = v => 124 - (v / maxY) * 102;
    const prismPane = `
      <section class="la-pane ${state.focusedPane === 'prism' ? 'is-focused' : ''}" data-pane="prism">
        ${paneHeaderHtml('prism', `
          <button class="la-tab is-active">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-c)"></span>
            <span>t检验-S1.prism</span>
          </button>
        `, max === 'prism')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            <div class="la-segmented">
              <button class="la-seg-btn ${!state.s1.welch ? 'is-active' : ''}" data-welch="0">等方差 t 检验</button>
              <button class="la-seg-btn ${state.s1.welch ? 'is-active' : ''}" data-welch="1">Welch 校正</button>
            </div>
          </div>
          <div class="la-strip-group">
            ${state.sim.brokenLink
              ? '<span class="la-pill la-pill-danger">✕ 断链 · 源范围失效</span>'
              : state.sim.stale
                ? '<span class="la-pill la-pill-draft">⚠ 过期缓存 · 待重算</span>'
                : `<span class="la-pill la-pill-live">● 动态同步 r${state.s1.revision}</span>`}
          </div>
        </div>
        <div class="la-pane-content">
          ${state.sim.loading ? renderSkeletonHtml() : `
          <div class="la-prism-body">
            <div class="la-stat-kpis">
              <div class="la-kpi-card">
                <div class="la-kpi-label">处理组 B 均值 ± SD</div>
                <div class="la-kpi-val la-mono" style="color:var(--la-viz-1)">${stats.m1.toFixed(2)} <span style="font-size:12px;color:var(--la-ink-tertiary)">± ${stats.sd1.toFixed(2)}</span></div>
              </div>
              <div class="la-kpi-card">
                <div class="la-kpi-label">对照组 C 均值 ± SD</div>
                <div class="la-kpi-val la-mono" style="color:var(--la-viz-2)">${stats.m2.toFixed(2)} <span style="font-size:12px;color:var(--la-ink-tertiary)">± ${stats.sd2.toFixed(2)}</span></div>
              </div>
              <div class="la-kpi-card">
                <div class="la-kpi-label">双侧 P 值 (df=${stats.df.toFixed(state.s1.welch ? 2 : 0)})</div>
                <div class="la-kpi-val la-mono" style="color:${stats.p < 0.05 ? 'var(--la-live-fg)' : 'var(--la-ink-primary)'}">${stats.p.toFixed(5)}</div>
              </div>
            </div>
            <div class="la-chart-box">
              <svg viewBox="0 0 360 150" width="100%" height="145" role="img" aria-label="S1 双样本均值与散点统计图">
                ${[0, Math.round(maxY / 2), maxY].map(tick => `
                  <line x1="36" y1="${yPos(tick)}" x2="340" y2="${yPos(tick)}" stroke="var(--la-viz-gridline)" stroke-dasharray="${tick === 0 ? 'none' : '3 3'}"/>
                  <text x="28" y="${yPos(tick) + 4}" text-anchor="end" fill="var(--la-viz-axis)" font-size="10" class="la-mono">${tick}</text>
                `).join('')}
                <!-- Group B bar + points -->
                <rect x="82" y="${yPos(stats.m1)}" width="64" height="${124 - yPos(stats.m1)}" fill="var(--la-viz-1)" fill-opacity="0.22" stroke="var(--la-viz-1)" stroke-width="1.5" rx="2"/>
                ${state.s1.expRows.map((r, i) => `<circle cx="${102 + i * 12}" cy="${yPos(r.b)}" r="4" fill="var(--la-surface-paper)" stroke="var(--la-viz-1)" stroke-width="2"/>`).join('')}
                <text x="114" y="142" text-anchor="middle" fill="var(--la-ink-secondary)" font-size="11">处理组 (B)</text>
                <!-- Group C bar + points -->
                <rect x="214" y="${yPos(stats.m2)}" width="64" height="${124 - yPos(stats.m2)}" fill="var(--la-viz-2)" fill-opacity="0.22" stroke="var(--la-viz-2)" stroke-width="1.5" rx="2"/>
                ${state.s1.expRows.map((r, i) => `<circle cx="${234 + i * 12}" cy="${yPos(r.c)}" r="4" fill="var(--la-surface-paper)" stroke="var(--la-viz-2)" stroke-width="2"/>`).join('')}
                <text x="246" y="142" text-anchor="middle" fill="var(--la-ink-secondary)" font-size="11">对照组 (C)</text>
                <!-- Significance bracket -->
                <path d="M114 18V12H246V18" fill="none" stroke="var(--la-ink-secondary)" stroke-width="1.2"/>
                <text x="180" y="10" text-anchor="middle" fill="var(--la-ink-primary)" font-size="10.5" class="la-mono">t = ${stats.t.toFixed(4)}, P = ${stats.p.toFixed(5)}</text>
              </svg>
            </div>
          </div>
          `}
        </div>
      </section>
    `;

    const liveChipClass = state.sim.brokenLink ? 'is-broken' : state.sim.stale ? 'is-stale' : 'is-live';
    const liveChipPrefix = state.sim.brokenLink ? '✕ 断链' : state.sim.stale ? '⚠ 过期' : `● r${state.s1.revision}`;
    const docPane = `
      <section class="la-pane ${state.focusedPane === 'doc' ? 'is-focused' : ''}" data-pane="doc">
        ${paneHeaderHtml('doc', `
          <button class="la-tab is-active">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-a)"></span>
            <span>论文初稿.docx</span>
          </button>
        `, max === 'doc')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            <button class="la-btn la-btn-sm" id="btn-locate-source">双击字段定位源表</button>
            <button class="la-btn la-btn-sm" id="btn-toggle-paper">纸面：${state.darkPaper ? '护眼暗纸' : '印刷白底'}</button>
          </div>
          <div class="la-strip-group">
            <span class="la-pill la-pill-live">● 动态 1</span>
            <span class="la-pill la-pill-frozen">🔒 冻结 1</span>
          </div>
        </div>
        <div class="la-doc-viewport">
          <article class="la-paper-page ${state.darkPaper ? 'is-dark-paper' : ''}">
            <h2>3.2 处理组与对照组定量差异分析</h2>
            <p>
              对实验组与对照组读数执行双侧独立样本 t 检验（${state.s1.welch ? 'Welch 校正' : '等方差假设'}），
              当前动态联动统计结果为
              <span tabindex="0" role="button" class="la-field-chip ${liveChipClass} ${state.s1.selectedField === 'live-p' ? 'is-selected' : ''}" data-field="live-p" title="双击回跳 实验组/G1.xlsx · Raw!B2:C4">
                ${liveChipPrefix} · P = ${stats.p.toFixed(5)}
              </span>
              （处理组均值 ${stats.m1.toFixed(2)}，对照组均值 ${stats.m2.toFixed(2)}）。
            </p>
            <p>
              作为归档对照，首次确认归档的冻结副本保持为
              <span tabindex="0" role="button" class="la-field-chip is-frozen ${state.s1.selectedField === 'frozen-p' ? 'is-selected' : ''}" data-field="frozen-p" title="冻结快照：锁定 r${state.s1.frozenSnapshot.revision}，需在右侧检查器显式升级">
                🔒 冻结 r${state.s1.frozenSnapshot.revision} · P = ${state.s1.frozenSnapshot.p.toFixed(5)}
              </span>
              ，上游改数时不会静默覆盖该历史定稿。方法学依据参见文献
              <span tabindex="0" role="button" class="la-field-chip is-cite" data-jump-s4="1">${formatInTextCite(state.s4.inTextCites[0], 0)}</span>。
            </p>
          </article>
        </div>
      </section>
    `;

    if (max === 'grid') workspaceEl.innerHTML = gridPane;
    else if (max === 'prism') workspaceEl.innerHTML = prismPane;
    else if (max === 'doc') workspaceEl.innerHTML = docPane;
    else workspaceEl.innerHTML = gridPane + prismPane + docPane;
  }

  function renderS2Workspace() {
    const max = state.maximizedPane;
    workspaceEl.dataset.layout = max ? 'single' : (state.s2.showStripPane ? 's2' : 's2-analysis');
    const curStrip = wbStrips[state.s2.stripIndex];
    const curMean = measureWbRoi(state.s2.stripIndex, state.s2.roi);

    const stripPane = `
      <section class="la-pane ${state.focusedPane === 'wb-list' ? 'is-focused' : ''}" data-pane="wb-list">
        <div class="la-pane-header">
          <div class="la-tab-strip">
            <button class="la-tab is-active"><span>WB 条带清单 (4)</span></button>
          </div>
          <div class="la-pane-actions">
            <button class="la-btn la-btn-ghost la-btn-icon la-btn-sm" id="btn-close-wb-list" title="关闭条带窗格（不影响 ImageJ 与测量会话）">×</button>
          </div>
        </div>
        <div class="la-pane-content">
          <div class="la-strip-list">
            ${wbStrips.map((st, idx) => {
              const cnt = state.s2.rows.filter(r => r.strip === idx).length;
              return `
                <button class="la-strip-card ${idx === state.s2.stripIndex ? 'is-active' : ''}" data-wb-strip="${idx}">
                  <div style="display:flex;justify-content:space-between;align-items:center">
                    <strong class="la-mono" style="font-size:12px">${st.file}</strong>
                    <span class="la-pill ${cnt ? 'la-pill-live' : 'la-pill-readonly'}">${cnt ? '已测 ' + cnt : '未测'}</span>
                  </div>
                  <canvas class="la-strip-thumb" data-thumb-idx="${idx}" width="${WB_W}" height="${WB_H}"></canvas>
                </button>
              `;
            }).join('')}
          </div>
        </div>
      </section>
    `;

    const ijPane = `
      <section class="la-pane ${state.focusedPane === 'imagej' ? 'is-focused' : ''}" data-pane="imagej">
        ${paneHeaderHtml('imagej', `
          <button class="la-tab is-active">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-d)"></span>
            <span>ImageJ · ${curStrip.file}</span>
          </button>
        `, max === 'imagej')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            <button class="la-btn la-btn-primary la-btn-sm" id="btn-wb-measure">测量并追加 <span class="la-kbd" style="margin-left:4px">M</span></button>
            <button class="la-btn la-btn-sm" id="btn-wb-next">下一张 <span class="la-kbd" style="margin-left:4px">N</span></button>
            ${!state.s2.showStripPane ? '<button class="la-btn la-btn-sm" id="btn-reopen-wb-list">重开条带栏</button>' : ''}
          </div>
          <div class="la-strip-group">
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:11.5px;color:var(--la-ink-secondary)">
              仅调显示亮度
              <input type="range" id="wb-brightness" min="-50" max="50" value="${state.s2.brightness}" style="width:74px">
            </label>
            <span class="la-pill la-pill-info" title="显示调整不改变底层原始像素散列">原像素未变</span>
          </div>
        </div>
        <div class="la-pane-content">
          <div class="la-ij-stage-wrap">
            <div class="la-ij-canvas-box" id="ij-canvas-box" title="拖动或点击图像移动黄色 ROI 选框，按 M 追加，按 N 换图">
              <canvas id="ij-canvas" width="${WB_W}" height="${WB_H}"></canvas>
            </div>
            <div class="la-ij-meta">
              <span>${curStrip.file} · 480×144 px · 8-bit · ${curStrip.hash}</span>
              <span>ROI (${state.s2.roi.x}, ${state.s2.roi.y}) ${state.s2.roi.w}×${state.s2.roi.h}</span>
            </div>
          </div>
          <div class="la-prism-body">
            <div class="la-stat-kpis">
              <div class="la-kpi-card">
                <div class="la-kpi-label">选区原始平均灰度</div>
                <div class="la-kpi-val la-mono" style="color:var(--la-accent-text)">${curMean.toFixed(2)}</div>
              </div>
              <div class="la-kpi-card">
                <div class="la-kpi-label">物理面积 (px²)</div>
                <div class="la-kpi-val la-mono">${state.s2.roi.w * state.s2.roi.h}</div>
              </div>
              <div class="la-kpi-card">
                <div class="la-kpi-label">已累计追加记录</div>
                <div class="la-kpi-val la-mono">${state.s2.rows.length} 行</div>
              </div>
            </div>
          </div>
        </div>
      </section>
    `;

    const grouped = wbStrips.map((st, idx) => {
      const vals = state.s2.rows.filter(r => r.strip === idx).map(r => r.mean);
      const n = vals.length;
      return { idx, id: st.id, n, vals, avg: mean(vals), sd: n > 1 ? Math.sqrt(variance(vals)) : null };
    }).filter(g => g.n > 0);

    const rightPane = `
      <section class="la-pane ${state.focusedPane === 'wb-data' ? 'is-focused' : ''}" data-pane="wb-data">
        ${paneHeaderHtml('wb-data', `
          <button class="la-tab ${state.s2.rightTab === 'sheet' ? 'is-active' : ''}" data-s2-tab="sheet">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-a)"></span>
            <span>灰度记录.xlsx</span>
          </button>
          <button class="la-tab ${state.s2.rightTab === 'prism' ? 'is-active' : ''}" data-s2-tab="prism">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-c)"></span>
            <span>Prism 按图汇总</span>
          </button>
        `, max === 'wb-data')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            ${state.s2.rightTab === 'sheet'
              ? '<span style="font-size:12px;color:var(--la-ink-secondary)">点击任意行即可反查定位到原图与 ROI 选框</span>'
              : `<div class="la-segmented">
                  <button class="la-seg-btn ${state.s2.metric === 'scatter' ? 'is-active' : ''}" data-s2-metric="scatter">散点 + 均值</button>
                  <button class="la-seg-btn ${state.s2.metric === 'sd' ? 'is-active' : ''}" data-s2-metric="sd">均值 ± SD</button>
                </div>`}
          </div>
          <span class="la-pill la-pill-live">● 自动追加同步</span>
        </div>
        <div class="la-pane-content">
          ${state.s2.rightTab === 'sheet' ? `
            <div class="la-grid-wrap">
              <table class="la-grid-table">
                <thead><tr><th style="width:36px">#</th><th>图像</th><th>选区</th><th>平均灰度</th><th>面积</th></tr></thead>
                <tbody>
                  ${state.s2.rows.map((r, i) => `
                    <tr class="${i === state.s2.activeRow ? 'is-row-highlight' : ''}" data-wb-row="${i}" style="cursor:pointer">
                      <td class="la-row-num">${i + 2}</td>
                      <td class="la-cell-text la-mono">${wbStrips[r.strip].id}</td>
                      <td class="la-cell-text la-mono">0${r.seq}</td>
                      <td class="la-cell-num" style="font-weight:600;color:var(--la-accent-text)">${r.mean.toFixed(2)}</td>
                      <td class="la-cell-num">${r.roi.w * r.roi.h}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : `
            <div class="la-prism-body">
              <div class="la-chart-box">
                <svg viewBox="0 0 320 155" width="100%" height="150">
                  ${[0, 128, 255].map(v => {
                    const y = 130 - (v / 255) * 108;
                    return `<line x1="34" y1="${y}" x2="305" y2="${y}" stroke="var(--la-viz-gridline)" stroke-dasharray="${v ? '3 3' : 'none'}"/>
                            <text x="28" y="${y + 4}" text-anchor="end" fill="var(--la-viz-axis)" font-size="10" class="la-mono">${v}</text>`;
                  }).join('')}
                  ${grouped.map((g, gi) => {
                    const cx = 34 + (270 / grouped.length) * (gi + 0.5);
                    const yAvg = 130 - (g.avg / 255) * 108;
                    const color = `var(--la-viz-${(g.idx % 4) + 1})`;
                    let body = '';
                    if (state.s2.metric === 'sd') {
                      body += `<rect x="${cx - 22}" y="${yAvg}" width="44" height="${130 - yAvg}" fill="${color}" fill-opacity="0.22" stroke="${color}" stroke-width="1.5"/>`;
                      if (g.sd !== null) {
                        const yHi = 130 - (Math.min(255, g.avg + g.sd) / 255) * 108;
                        const yLo = 130 - (Math.max(0, g.avg - g.sd) / 255) * 108;
                        body += `<line x1="${cx}" y1="${yHi}" x2="${cx}" y2="${yLo}" stroke="${color}" stroke-width="1.8"/>`;
                      }
                    } else {
                      body += g.vals.map((v, vi) => `<circle cx="${cx + (vi - (g.n - 1) / 2) * 9}" cy="${130 - (v / 255) * 108}" r="3.8" fill="var(--la-surface-paper)" stroke="${color}" stroke-width="2"/>`).join('');
                      body += `<line x1="${cx - 18}" y1="${yAvg}" x2="${cx + 18}" y2="${yAvg}" stroke="${color}" stroke-width="2.6"/>`;
                    }
                    return `${body}<text x="${cx}" y="146" text-anchor="middle" fill="var(--la-ink-secondary)" font-size="10.5" class="la-mono">${g.id} (n=${g.n})</text>`;
                  }).join('')}
                </svg>
              </div>
              <table class="la-grid-table">
                <thead><tr><th>图像</th><th>n</th><th>均值</th><th>SD</th></tr></thead>
                <tbody>
                  ${grouped.map(g => `
                    <tr>
                      <td class="la-cell-text la-mono">${g.id}</td>
                      <td class="la-cell-num">${g.n}</td>
                      <td class="la-cell-num">${g.avg.toFixed(2)}</td>
                      <td class="la-cell-num">${g.sd === null ? '—' : g.sd.toFixed(2)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          `}
        </div>
      </section>
    `;

    if (max === 'imagej') workspaceEl.innerHTML = ijPane;
    else if (max === 'wb-data') workspaceEl.innerHTML = rightPane;
    else workspaceEl.innerHTML = (state.s2.showStripPane ? stripPane : '') + ijPane + rightPane;

    paintWbCanvases();
  }

  function paintWbCanvases() {
    document.querySelectorAll('canvas[data-thumb-idx]').forEach(cv => {
      const idx = Number(cv.dataset.thumbIdx);
      const ctx = cv.getContext('2d');
      const img = ctx.createImageData(WB_W, WB_H);
      const pix = wbStrips[idx].pix;
      for (let i = 0; i < pix.length; i++) {
        img.data[4 * i] = img.data[4 * i + 1] = img.data[4 * i + 2] = pix[i];
        img.data[4 * i + 3] = 255;
      }
      ctx.putImageData(img, 0, 0);
    });

    const mainCv = $('ij-canvas');
    if (!mainCv) return;
    const ctx = mainCv.getContext('2d');
    const img = ctx.createImageData(WB_W, WB_H);
    const pix = wbStrips[state.s2.stripIndex].pix;
    const shift = state.s2.brightness;
    for (let i = 0; i < pix.length; i++) {
      const v = clamp(pix[i] + shift, 0, 255);
      img.data[4 * i] = img.data[4 * i + 1] = img.data[4 * i + 2] = v;
      img.data[4 * i + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);

    // 绘制已记录 ROI（青色虚线）
    state.s2.rows.filter(r => r.strip === state.s2.stripIndex).forEach(r => {
      ctx.save();
      ctx.strokeStyle = '#5BC4E0';
      ctx.lineWidth = 1.6;
      ctx.setLineDash([4, 3]);
      ctx.strokeRect(r.roi.x, r.roi.y, r.roi.w, r.roi.h);
      ctx.restore();
    });

    // 绘制当前活动 ROI（双层高对比黄框）
    const r = state.s2.roi;
    ctx.strokeStyle = '#141412';
    ctx.lineWidth = 4;
    ctx.strokeRect(r.x, r.y, r.w, r.h);
    ctx.strokeStyle = '#FACC15';
    ctx.lineWidth = 2;
    ctx.strokeRect(r.x, r.y, r.w, r.h);
  }

  function renderS4Workspace() {
    const max = state.maximizedPane;
    workspaceEl.dataset.layout = max ? 'single' : 's4';
    const hasDup = state.s4.refs.some(r => r.id === 'ref-1-dup');
    const filtered = state.s4.refs.filter(r =>
      !state.s4.search || (r.title + r.authors + r.year).toLowerCase().includes(state.s4.search.toLowerCase())
    );

    const refPane = `
      <section class="la-pane ${state.focusedPane === 'refs' ? 'is-focused' : ''}" data-pane="refs">
        ${paneHeaderHtml('refs', `
          <button class="la-tab is-active">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-d)"></span>
            <span>文献库 · Zotero / EndNote 模式</span>
          </button>
        `, max === 'refs')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            <input class="la-formula-input" id="ref-search" placeholder="筛选作者、年份或题名..." value="${state.s4.search}" style="width:165px">
            <button class="la-btn la-btn-primary la-btn-sm" id="btn-merge-dup" ${!hasDup ? 'disabled' : ''}>
              ${hasDup ? '合并重复条目 (2→1)' : '已无重复条目'}
            </button>
          </div>
          <span class="la-pill la-pill-info">离线本地库</span>
        </div>
        <div class="la-pane-content">
          <div class="la-ref-list">
            ${filtered.map(ref => `
              <div class="la-ref-item ${ref.id === state.s4.selectedRefId ? 'is-selected' : ''}" data-ref-id="${ref.id}">
                <div class="la-ref-title">${ref.title}</div>
                <div class="la-ref-meta">
                  <span>${ref.authors} (${ref.year}${ref.suffix})</span>
                  <span>${ref.journal}, ${ref.pages}</span>
                  ${ref.dupGroup && hasDup ? '<span class="la-pill la-pill-draft">重复候选</span>' : ''}
                  ${ref.pdfOk ? `<span class="la-pill la-pill-live">PDF: ${ref.pdf}</span>` : '<span class="la-pill la-pill-danger">✕ 附件失联</span>'}
                  <button class="la-btn la-btn-sm" data-insert-cite="${ref.id}" style="margin-left:auto">插入引文</button>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      </section>
    `;

    const docS4Pane = `
      <section class="la-pane ${state.focusedPane === 'doc' ? 'is-focused' : ''}" data-pane="doc">
        ${paneHeaderHtml('doc', `
          <button class="la-tab is-active">
            <span class="la-asset-dot" style="background:var(--la-asset-tag-a)"></span>
            <span>论文初稿.docx（引文联动）</span>
          </button>
        `, max === 'doc')}
        <div class="la-pane-strip">
          <div class="la-strip-group">
            <span style="font-size:12px;color:var(--la-ink-secondary)">引文样式：</span>
            <div class="la-segmented">
              <button class="la-seg-btn ${state.s4.citeStyle === 'numeric' ? 'is-active' : ''}" data-cite-style="numeric">数字顺序制 [1]</button>
              <button class="la-seg-btn ${state.s4.citeStyle === 'author-year' ? 'is-active' : ''}" data-cite-style="author-year">作者年份制 (2025a/b)</button>
            </div>
          </div>
          <span class="la-pill la-pill-live">切换样式不改元数据</span>
        </div>
        <div class="la-doc-viewport">
          <article class="la-paper-page ${state.darkPaper ? 'is-dark-paper' : ''}">
            <h2>1. 引言与方法溯源</h2>
            <p>
              在免疫印迹定量流程中，条带灰度需结合原始像素与非破坏性标定进行分析
              ${state.s4.inTextCites.map((c, idx) => `<span tabindex="0" role="button" class="la-field-chip is-cite ${c.refId === state.s4.selectedRefId ? 'is-selected' : ''}" data-cite-click="${c.refId}">${formatInTextCite(c, idx)}</span>`).join(' ')}。
              点击任意引文芯片可双向定位至左侧文献条目与 PDF 批注页码。
            </p>
            <div class="la-bib-block">
              <strong>参考文献（自动同步排序与同年消歧）</strong>
              ${state.s4.inTextCites.map((c, idx) => {
                const r = state.s4.refs.find(item => item.id === c.refId);
                if (!r) return '';
                const label = state.s4.citeStyle === 'numeric' ? `[${idx + 1}] ` : '';
                return `<div class="la-bib-item" data-cite-click="${r.id}">${label}${r.authors}. (${r.year}${r.suffix}). ${r.title}. <em>${r.journal}</em>, ${r.pages}.</div>`;
              }).join('')}
            </div>
          </article>
        </div>
      </section>
    `;

    if (max === 'refs') workspaceEl.innerHTML = refPane;
    else if (max === 'doc') workspaceEl.innerHTML = docS4Pane;
    else workspaceEl.innerHTML = refPane + docS4Pane;
  }

  function renderSkeletonHtml() {
    return `
      <div style="padding:16px;display:flex;flex-direction:column;gap:10px">
        <div class="la-skeleton" style="width:45%"></div>
        <div class="la-skeleton" style="width:100%;height:28px"></div>
        <div class="la-skeleton" style="width:100%;height:28px"></div>
        <div class="la-skeleton" style="width:82%;height:28px"></div>
      </div>
    `;
  }

  // ---------------- 渲染右侧溯源与检查器抽屉 (L4) ----------------
  function renderInspector() {
    inspectorDrawerEl.classList.toggle('is-collapsed', !state.inspectorOpen);
    document.querySelectorAll('.la-inspector-tab').forEach(btn => {
      btn.classList.toggle('is-active', btn.dataset.insp === state.inspectorTab);
    });
    const stats = currentS1Stats();

    if (state.inspectorTab === 'lineage') {
      const isFrozen = state.s1.selectedField === 'frozen-p';
      const outdated = state.s1.revision > state.s1.frozenSnapshot.revision;
      inspectorBodyEl.innerHTML = `
        <div class="la-prop-section">
          <div class="la-prop-title">
            <span>选中对象溯源</span>
            <span class="la-pill ${isFrozen ? 'la-pill-frozen' : 'la-pill-live'}">${isFrozen ? '🔒 冻结快照' : '● 动态引用'}</span>
          </div>
          <dl class="la-kv">
            <dt>ObjectRef</dt><dd class="la-mono">asset-exp:Raw!B2:C4</dd>
            <dt>来源文件</dt><dd>实验组/G1.xlsx</dd>
            <dt>绑定版本</dt><dd class="la-mono">${isFrozen ? 'r' + state.s1.frozenSnapshot.revision + ' (已锁定)' : 'r' + state.s1.revision + ' (tx' + state.s1.tx + ')'}</dd>
            <dt>分析方法</dt><dd>独立双样本 t 检验 (${state.s1.welch ? 'Welch' : '等方差'})</dd>
            <dt>精确值</dt><dd class="la-mono">${isFrozen ? state.s1.frozenSnapshot.p.toFixed(11) : stats.p.toFixed(11)}</dd>
          </dl>
          <div style="display:flex;gap:6px;margin-top:10px;flex-wrap:wrap">
            <button class="la-btn la-btn-sm" id="btn-insp-locate">定位源表范围</button>
            ${isFrozen && outdated ? `<button class="la-btn la-btn-primary la-btn-sm" id="btn-upgrade-frozen">显式升级至 r${state.s1.revision}</button>` : ''}
          </div>
        </div>
        <div class="la-prop-section">
          <div class="la-prop-title">四种粘贴链接语义</div>
          <div style="font-size:11.5px;color:var(--la-ink-secondary);display:flex;flex-direction:column;gap:4px">
            <div><span class="la-pill la-pill-live">动态引用</span> 单向读取，目标只改显示样式</div>
            <div><span class="la-pill la-pill-frozen">冻结快照</span> 固定历史版本，必须显式升级</div>
            <div><span class="la-pill la-pill-info">共享编辑</span> 同一权威数据集，经版本锁校验</div>
            <div><span class="la-pill la-pill-readonly">普通复制</span> 独立副本，无依赖边</div>
          </div>
        </div>
      `;
    } else if (state.inspectorTab === 'props') {
      inspectorBodyEl.innerHTML = `
        <div class="la-prop-section">
          <div class="la-prop-title">当前聚焦窗格属性</div>
          <dl class="la-kv">
            <dt>聚焦窗格</dt><dd>${state.focusedPane}</dd>
            <dt>会话隔离键</dt><dd class="la-mono">${currentSessionKey()}</dd>
            <dt>数字排版</dt><dd class="la-mono">tabular-nums</dd>
            <dt>精度显示</dt><dd>保留 5 位小数（内部 64-bit 浮点）</dd>
            <dt>主题模式</dt><dd>${state.theme === 'light' ? '浅色 · 宣纸档案' : '深色 · 暗室显微'}</dd>
          </dl>
        </div>
      `;
    } else {
      const key = currentSessionKey();
      const undoList = state.s1.undoStacks[key] || [];
      inspectorBodyEl.innerHTML = `
        <div class="la-prop-section">
          <div class="la-prop-title">会话撤销栈：${sessionLabel(key)}</div>
          ${undoList.length === 0
            ? '<div style="font-size:12px;color:var(--la-ink-tertiary)">该会话暂无未撤销的历史步骤。修改其他文件不会混入此栈。</div>'
            : undoList.slice().reverse().map((op, i) => `
                <div style="padding:5px 0;border-bottom:1px solid var(--la-border-subtle);font-size:12px">
                  <span class="la-mono" style="color:var(--la-ink-tertiary)">#${undoList.length - i}</span> ${op.label}
                </div>
              `).join('')}
        </div>
      `;
    }
  }

  // ---------------- 渲染顶栏状态与底栏遥测 (L1 & L5) ----------------
  function renderChrome() {
    document.documentElement.dataset.theme = state.theme;
    document.documentElement.dataset.contrast = state.contrast;
    $('btn-theme').textContent = state.theme === 'light' ? '暗室' : '宣纸';
    $('btn-contrast').classList.toggle('is-active', state.contrast === 'high');

    document.querySelectorAll('.la-seg-btn[data-scenario]').forEach(btn => {
      const active = btn.dataset.scenario === state.scenario;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', String(active));
    });

    const key = currentSessionKey();
    $('btn-undo').disabled = !(state.s1.undoStacks[key] && state.s1.undoStacks[key].length);
    $('btn-redo').disabled = !(state.s1.redoStacks[key] && state.s1.redoStacks[key].length);

    const stage = effectiveSaveStage();
    savePillEl.dataset.stage = stage;
    const stageLabels = {
      clean: '● 原件已同步',
      draft_saved: `◐ 草稿已保存 (${Math.max(1, state.s1.dirtyCells.size)}) ▾`,
      project_confirmed: '◈ 项目已确认 · 原件未写 ▾',
      conflict: '! 外部冲突 · 需处理',
      readonly: '⊘ 只读工作区'
    };
    savePillTextEl.textContent = stageLabels[stage];

    const profileMap = {
      s1: state.focusedPane === 'grid' ? (state.s1.profile === 'excel' ? 'Excel 模式' : 'WPS 表格模式') : state.focusedPane === 'prism' ? 'Prism 模式' : 'Word 模式',
      s2: state.focusedPane === 'imagej' ? 'ImageJ 模式' : 'WB 工作区',
      s4: state.focusedPane === 'refs' ? 'Zotero/EndNote 模式' : 'Word 引文模式'
    };
    $('status-focus').textContent = `聚焦: ${sessionLabel(key)} [${profileMap[state.scenario]}]`;

    if (state.scenario === 's1') {
      const stats = currentS1Stats();
      $('status-selection').textContent = `选区 Raw!${['A', 'B', 'C'][state.s1.selectedCell.c]}${state.s1.selectedCell.r + 2} · 均值 B=${stats.m1.toFixed(2)} C=${stats.m2.toFixed(2)} · P=${stats.p.toFixed(5)}`;
    } else if (state.scenario === 's2') {
      const r = state.s2.roi;
      $('status-selection').textContent = `${wbStrips[state.s2.stripIndex].id} · ROI ${r.w}×${r.h} px · 均值 ${measureWbRoi(state.s2.stripIndex, r).toFixed(2)}`;
    } else {
      $('status-selection').textContent = `文献 ${state.s4.refs.length} 条 · 正文引文 ${state.s4.inTextCites.length} 处 · 样式 ${state.s4.citeStyle === 'numeric' ? '数字序' : '作者年份'}`;
    }

    $('status-ticker').textContent = `tx${state.s1.tx} · r${state.s1.revision} ${state.sim.stale ? '过期缓存' : '已同步(冻结r' + state.s1.frozenSnapshot.revision + '未变)'}`;
    $('status-ime').hidden = !(state.imeComposing || state.sim.imeMock);
    $('status-viewport').textContent = `${window.innerWidth}×${window.innerHeight}`;

    const running = state.workers.filter(w => w.status === 'running').length;
    $('worker-badge').hidden = running === 0;
    $('worker-badge').textContent = String(running);
  }

  function renderAll() {
    renderChrome();
    renderNavDrawer();
    renderWorkspace();
    renderInspector();
  }

  // ---------------- 命令面板 (⌘K) ----------------
  const commands = [
    { id: 's1-edit', label: 'S1：把 实验组/G1.xlsx Raw!B4 从 3 改为 6（触发动态联动）', hint: 'S1', run: () => { state.scenario = 's1'; state.s1.activeGridTab = 'exp'; editS1Cell('exp', 2, 'b', 6); } },
    { id: 's1-reset', label: 'S1：恢复 Raw!B4 为初始值 3', hint: 'S1', run: () => { state.scenario = 's1'; state.s1.activeGridTab = 'exp'; editS1Cell('exp', 2, 'b', 3); } },
    { id: 'go-s2', label: '切换到 场景 S2：WB 条带图像测量 → 表格 → Prism', hint: 'S2', run: () => { state.scenario = 's2'; state.focusedPane = 'imagej'; renderAll(); } },
    { id: 'go-s4', label: '切换到 场景 S4：文献引文插入、样式切换与去重合并', hint: 'S4', run: () => { state.scenario = 's4'; state.focusedPane = 'refs'; renderAll(); } },
    { id: 'commit', label: '打开 三阶段保存与原件写入确认抽屉', hint: '⌘S', run: () => openCommitModal() },
    { id: 'theme', label: '切换 浅色宣纸 / 深色暗室主题', hint: '外观', run: () => { state.theme = state.theme === 'light' ? 'dark' : 'light'; renderAll(); } },
    { id: 'sim-conflict', label: '演练异常态：模拟外部文件冲突', hint: '状态', run: () => { state.sim.conflict = !state.sim.conflict; renderAll(); } },
    { id: 'sim-stale', label: '演练异常态：模拟上游变更过期缓存', hint: '状态', run: () => { state.sim.stale = !state.sim.stale; renderAll(); } }
  ];

  function openPalette() {
    lastTriggerEl = document.activeElement;
    paletteBackdrop.hidden = false;
    paletteInput.value = '';
    renderPaletteItems('');
    paletteInput.focus();
  }
  function closePalette() {
    paletteBackdrop.hidden = true;
    lastTriggerEl?.focus();
  }
  function renderPaletteItems(q) {
    const list = commands.filter(c => c.label.toLowerCase().includes(q.toLowerCase()));
    paletteList.innerHTML = list.length ? list.map((c, idx) => `
      <button class="la-palette-item ${idx === 0 ? 'is-active' : ''}" data-cmd-id="${c.id}">
        <span>${c.label}</span>
        <span class="la-kbd">${c.hint}</span>
      </button>
    `).join('') : '<div style="padding:14px;text-align:center;color:var(--la-ink-tertiary)">未找到匹配命令</div>';
  }

  // ---------------- 三阶段保存与冲突处理对话框 ----------------
  function openCommitModal() {
    lastTriggerEl = document.activeElement;
    const stage = effectiveSaveStage();
    const body = $('commit-body');
    const foot = $('commit-foot');
    if (stage === 'conflict') {
      body.innerHTML = `
        <div class="la-banner la-banner-danger" style="border-radius:5px">
          检测到磁盘原件 <strong>实验组/G1.xlsx</strong> 已被外部软件修改，系统已阻止直接覆盖。
        </div>
        <div style="font-size:12.5px;color:var(--la-ink-secondary)">
          请从以下三条安全路径中选择其一：
        </div>
        <div style="display:flex;flex-direction:column;gap:8px">
          <button class="la-btn" id="btn-conflict-diff">1. 查看版本差异对比（保留双方副本）</button>
          <button class="la-btn" id="btn-conflict-reload">2. 重载磁盘原件（放弃当前草稿）</button>
          <button class="la-btn la-btn-primary" id="btn-conflict-copy">3. 另存为安全副本（不触碰原件）</button>
        </div>
      `;
      foot.innerHTML = `<button class="la-btn" id="btn-commit-cancel">关闭</button>`;
    } else {
      body.innerHTML = `
        <div style="font-size:12.5px;color:var(--la-ink-secondary)">
          工作站采用三阶段事务保存：<strong>① 会话草稿</strong> → <strong>② 项目已确认版本</strong> → <strong>③ 平台协调更新磁盘原件</strong>。
        </div>
        <div class="la-prop-section">
          <div class="la-prop-title">本次受影响范围预览</div>
          <label style="display:flex;justify-content:space-between;padding:4px 0;font-size:12.5px">
            <span><input type="checkbox" checked> 实验组/G1.xlsx (Raw!B4)</span>
            <span class="la-pill la-pill-draft">r${state.s1.revision}</span>
          </label>
          <label style="display:flex;justify-content:space-between;padding:4px 0;font-size:12.5px">
            <span><input type="checkbox" checked> t检验-S1.prism & 论文初稿.docx（动态字段）</span>
            <span class="la-pill la-pill-live">联动刷新</span>
          </label>
          <div style="display:flex;justify-content:space-between;padding:4px 0;font-size:12px;color:var(--la-ink-tertiary)">
            <span>对照组/G1.xlsx 与 冻结副本 (r${state.s1.frozenSnapshot.revision})</span>
            <span class="la-pill la-pill-frozen">不受影响</span>
          </div>
        </div>
      `;
      foot.innerHTML = `
        <button class="la-btn" id="btn-commit-cancel">取消</button>
        <button class="la-btn" id="btn-stage-confirm">仅项目确认（原件不动）</button>
        <button class="la-btn la-btn-primary" id="btn-stage-original">确认并更新原件</button>
      `;
    }
    commitBackdrop.hidden = false;
  }
  function closeCommitModal() {
    commitBackdrop.hidden = true;
    lastTriggerEl?.focus();
  }

  // ---------------- 事件委派与键盘/IME保护 ----------------
  document.addEventListener('compositionstart', () => { state.imeComposing = true; renderChrome(); });
  document.addEventListener('compositionend', () => { setTimeout(() => { state.imeComposing = false; renderChrome(); }, 0); });

  document.addEventListener('keydown', e => {
    if (e.isComposing || e.keyCode === 229 || state.imeComposing || state.sim.imeMock) return;

    if (e.key === 'Escape') {
      if (!contextMenu.hidden) { contextMenu.hidden = true; return; }
      if (!paletteBackdrop.hidden) { closePalette(); return; }
      if (!commitBackdrop.hidden) { closeCommitModal(); return; }
      if (state.maximizedPane) { state.maximizedPane = null; renderAll(); return; }
      return;
    }

    const mod = e.metaKey || e.ctrlKey;
    const k = e.key.toLowerCase();
    if (mod && k === 'k') { e.preventDefault(); openPalette(); return; }
    if (mod && k === 'b') { e.preventDefault(); state.navOpen = !state.navOpen; renderAll(); return; }
    if (mod && e.altKey && k === 'i') { e.preventDefault(); state.inspectorOpen = !state.inspectorOpen; renderAll(); return; }
    if (mod && k === 's') { e.preventDefault(); openCommitModal(); return; }
    if (mod && k === 'z') { e.preventDefault(); e.shiftKey ? performRedo() : performUndo(); return; }

    // S2 ImageJ 快捷键 M / N（仅在非输入控件中生效）
    const inInput = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);
    if (!inInput && !mod && state.scenario === 's2') {
      if (k === 'm') { e.preventDefault(); measureAndAppendWb(); }
      else if (k === 'n') {
        e.preventDefault();
        state.s2.stripIndex = (state.s2.stripIndex + 1) % wbStrips.length;
        toast(`已切至 ${wbStrips[state.s2.stripIndex].file}（保留目标表与 ROI 尺寸）`, 'info');
        renderAll();
      }
    }
  });

  document.addEventListener('click', e => {
    if (!contextMenu.contains(e.target)) contextMenu.hidden = true;

    const paneEl = e.target.closest?.('[data-pane]');
    if (paneEl && paneEl.dataset.pane !== state.focusedPane) {
      state.focusedPane = paneEl.dataset.pane;
      renderAll();
    }

    const seg = e.target.closest?.('[data-scenario]');
    if (seg) {
      state.scenario = seg.dataset.scenario;
      state.maximizedPane = null;
      state.focusedPane = state.scenario === 's1' ? 'grid' : state.scenario === 's2' ? 'imagej' : 'refs';
      renderAll();
      return;
    }

    const navBtn = e.target.closest?.('.la-activity-btn');
    if (navBtn) {
      if (state.navTab === navBtn.dataset.nav && state.navOpen) state.navOpen = false;
      else { state.navTab = navBtn.dataset.nav; state.navOpen = true; }
      renderAll();
      return;
    }

    const inspBtn = e.target.closest?.('.la-inspector-tab');
    if (inspBtn) { state.inspectorTab = inspBtn.dataset.insp; renderInspector(); return; }

    const openFile = e.target.closest?.('[data-open-file]');
    if (openFile) {
      const f = openFile.dataset.openFile;
      state.sim.empty = false;
      if (f === 'exp' || f === 'ctrl') { state.scenario = 's1'; state.s1.activeGridTab = f; state.focusedPane = 'grid'; }
      else if (f === 'prism') { state.scenario = 's1'; state.focusedPane = 'prism'; }
      else if (f === 'doc') { state.scenario = 's1'; state.focusedPane = 'doc'; }
      else if (f === 'wb') { state.scenario = 's2'; state.focusedPane = 'imagej'; }
      else if (f === 'refs') { state.scenario = 's4'; state.focusedPane = 'refs'; }
      renderAll();
      return;
    }

    const gridTab = e.target.closest?.('[data-grid-tab]');
    if (gridTab) { state.s1.activeGridTab = gridTab.dataset.gridTab; state.focusedPane = 'grid'; renderAll(); return; }

    const cell = e.target.closest?.('[data-cell]');
    if (cell) {
      const [r, c] = cell.dataset.cell.split('-').map(Number);
      state.s1.selectedCell = { r, c };
      state.focusedPane = 'grid';
      renderAll();
      return;
    }

    const paneMax = e.target.closest?.('[data-pane-max]');
    if (paneMax) {
      const id = paneMax.dataset.paneMax;
      state.maximizedPane = state.maximizedPane === id ? null : id;
      renderAll();
      return;
    }

    const welchBtn = e.target.closest?.('[data-welch]');
    if (welchBtn) { state.s1.welch = welchBtn.dataset.welch === '1'; renderAll(); return; }

    const fieldChip = e.target.closest?.('[data-field]');
    if (fieldChip) {
      state.s1.selectedField = fieldChip.dataset.field;
      state.inspectorTab = 'lineage';
      state.inspectorOpen = true;
      renderAll();
      return;
    }

    if (e.target.closest?.('[data-jump-s4]')) { state.scenario = 's4'; state.focusedPane = 'refs'; renderAll(); return; }

    const wbStripBtn = e.target.closest?.('[data-wb-strip]');
    if (wbStripBtn) { state.s2.stripIndex = Number(wbStripBtn.dataset.wbStrip); state.focusedPane = 'imagej'; renderAll(); return; }

    const s2Tab = e.target.closest?.('[data-s2-tab]');
    if (s2Tab) { state.s2.rightTab = s2Tab.dataset.s2Tab; state.focusedPane = 'wb-data'; renderAll(); return; }

    const s2Metric = e.target.closest?.('[data-s2-metric]');
    if (s2Metric) { state.s2.metric = s2Metric.dataset.s2Metric; renderWorkspace(); return; }

    const wbRow = e.target.closest?.('[data-wb-row]');
    if (wbRow) {
      const idx = Number(wbRow.dataset.wbRow);
      const row = state.s2.rows[idx];
      if (row) {
        state.s2.activeRow = idx;
        state.s2.stripIndex = row.strip;
        state.s2.roi = { ...row.roi };
        toast(`已反查定位：${wbStrips[row.strip].file} 选区 0${row.seq}`, 'info');
        renderAll();
      }
      return;
    }

    const refInsert = e.target.closest?.('[data-insert-cite]');
    if (refInsert) { e.stopPropagation(); insertCitation(refInsert.dataset.insertCite); return; }

    const refItem = e.target.closest?.('[data-ref-id]');
    if (refItem) { state.s4.selectedRefId = refItem.dataset.refId; renderAll(); return; }

    const citeStyle = e.target.closest?.('[data-cite-style]');
    if (citeStyle) { state.s4.citeStyle = citeStyle.dataset.citeStyle; toast('引文样式已切换，文献元数据未变', 'live'); renderAll(); return; }

    const citeClick = e.target.closest?.('[data-cite-click]');
    if (citeClick) { state.s4.selectedRefId = citeClick.dataset.citeClick; toast('已双向定位至对应文献条目与附件', 'info'); renderAll(); return; }

    const cmdBtn = e.target.closest?.('[data-cmd-id]');
    if (cmdBtn) {
      const cmd = commands.find(c => c.id === cmdBtn.dataset.cmdId);
      closePalette();
      cmd?.run();
      return;
    }

    const cancelW = e.target.closest?.('[data-cancel-worker]');
    if (cancelW) {
      const w = state.workers.find(x => x.id === cancelW.dataset.cancelWorker);
      if (w) { w.status = 'cancelled'; w.detail = '用户已取消 · 未写入半完成结果'; toast('已停止后台任务并清理临时副本', 'draft'); renderAll(); }
      return;
    }

    // 具名按钮处理
    const id = e.target.closest?.('button')?.id;
    if (id === 'btn-toggle-nav' || id === 'btn-close-nav') { state.navOpen = id === 'btn-toggle-nav' ? !state.navOpen : false; renderAll(); }
    else if (id === 'btn-toggle-inspector') { state.inspectorOpen = !state.inspectorOpen; renderAll(); }
    else if (id === 'btn-theme') { state.theme = state.theme === 'light' ? 'dark' : 'light'; renderAll(); }
    else if (id === 'btn-contrast') { state.contrast = state.contrast === 'high' ? 'normal' : 'high'; renderAll(); }
    else if (id === 'btn-cmd-palette' || id === 'btn-empty-cmd') { openPalette(); }
    else if (id === 'btn-undo') { performUndo(); }
    else if (id === 'btn-redo') { performRedo(); }
    else if (id === 'btn-save-pill' || id === 'btn-open-conflict') { openCommitModal(); }
    else if (id === 'btn-close-commit' || id === 'btn-commit-cancel') { closeCommitModal(); }
    else if (id === 'btn-stage-confirm') { state.s1.saveStage = 'project_confirmed'; closeCommitModal(); toast('项目版本库已确认，磁盘原件暂未覆盖', 'info'); renderAll(); }
    else if (id === 'btn-stage-original') { state.s1.saveStage = 'clean'; state.s1.dirtyCells.clear(); closeCommitModal(); toast('已通过平台协调原子替换磁盘原件并保留备份', 'live'); renderAll(); }
    else if (id === 'btn-conflict-reload') { state.sim.conflict = false; state.s1.saveStage = 'clean'; closeCommitModal(); toast('已重载磁盘原件版本', 'info'); renderAll(); }
    else if (id === 'btn-conflict-copy') { state.sim.conflict = false; state.s1.saveStage = 'clean'; closeCommitModal(); toast('已另存为 G1_副本.xlsx，原件未受影响', 'live'); renderAll(); }
    else if (id === 'btn-conflict-diff') { toast('已打开只读差异对照视图（保留双方版本）', 'info'); }
    else if (id === 'btn-s1-demo-edit') { editS1Cell('exp', 2, 'b', state.s1.expRows[2].b === 3 ? 6 : 3); }
    else if (id === 'btn-toggle-profile') { state.s1.profile = state.s1.profile === 'excel' ? 'wps' : 'excel'; renderAll(); }
    else if (id === 'btn-apply-cell') {
      const inp = $('formula-input');
      if (inp && state.s1.selectedCell.c > 0) {
        editS1Cell(state.s1.activeGridTab, state.s1.selectedCell.r, state.s1.selectedCell.c === 1 ? 'b' : 'c', inp.value);
      }
    }
    else if (id === 'btn-toggle-paper') { state.darkPaper = !state.darkPaper; renderWorkspace(); }
    else if (id === 'btn-locate-source' || id === 'btn-insp-locate') {
      state.scenario = 's1'; state.s1.activeGridTab = 'exp'; state.s1.highlightLinked = true;
      state.s1.selectedCell = { r: 2, c: 1 }; state.focusedPane = 'grid';
      toast('已定位到唯一源范围：实验组/G1.xlsx · Raw!B2:C4', 'live');
      renderAll();
    }
    else if (id === 'btn-upgrade-frozen') {
      const st = currentS1Stats();
      state.s1.frozenSnapshot = { revision: state.s1.revision, m1: st.m1, m2: st.m2, t: st.t, df: st.df, p: st.p };
      toast(`已显式将冻结副本升级至 r${state.s1.revision}`, 'live');
      renderAll();
    }
    else if (id === 'btn-wb-measure') { measureAndAppendWb(); }
    else if (id === 'btn-wb-next') {
      state.s2.stripIndex = (state.s2.stripIndex + 1) % wbStrips.length;
      renderAll();
    }
    else if (id === 'btn-close-wb-list') { state.s2.showStripPane = false; toast('已关闭条带窗格，ImageJ 与表格会话继续保持', 'info'); renderAll(); }
    else if (id === 'btn-reopen-wb-list') { state.s2.showStripPane = true; renderAll(); }
    else if (id === 'btn-merge-dup') { executeRefMerge(false); }
    else if (id === 'btn-exit-empty') { state.sim.empty = false; renderAll(); }
    else if (id === 'btn-sim-reset') { Object.keys(state.sim).forEach(k => { state.sim[k] = false; }); renderAll(); }
    else if (id === 'btn-spawn-worker') {
      const wid = 'run-' + (state.workers.length + 8);
      state.workers.unshift({ id: wid, name: '非线性曲线拟合 (10 万行分块)', status: 'running', progress: 38, detail: '独立计算进程运行中 · 可随时取消' });
      toast('已启动后台计算任务，主界面保持可编辑', 'info');
      renderAll();
    }
  });

  // 双击正文动态/冻结字段定位源表
  document.addEventListener('dblclick', e => {
    const chip = e.target.closest?.('[data-field]');
    if (chip) {
      state.s1.activeGridTab = 'exp';
      state.s1.highlightLinked = true;
      state.s1.selectedCell = { r: 2, c: 1 };
      state.focusedPane = 'grid';
      toast('双击溯源成功：已聚焦 实验组/G1.xlsx · Raw!B2:C4', 'live');
      renderAll();
    }
  });

  // 右键菜单演示
  document.addEventListener('contextmenu', e => {
    const target = e.target.closest?.('[data-cell],[data-field],[data-wb-row]');
    if (!target) return;
    e.preventDefault();
    contextMenu.innerHTML = `
      <button class="la-ctx-item" data-ctx="locate"><span>定位源对象与依赖边</span><span class="la-kbd">溯源</span></button>
      <button class="la-ctx-item" data-ctx="copy-live"><span>复制为动态引用</span><span class="la-pill la-pill-live">动态</span></button>
      <button class="la-ctx-item" data-ctx="copy-frozen"><span>复制为冻结快照</span><span class="la-pill la-pill-frozen">冻结</span></button>
    `;
    contextMenu.style.left = Math.min(window.innerWidth - 220, e.clientX) + 'px';
    contextMenu.style.top = Math.min(window.innerHeight - 120, e.clientY) + 'px';
    contextMenu.hidden = false;
  });
  contextMenu.addEventListener('click', e => {
    const item = e.target.closest?.('[data-ctx]');
    if (!item) return;
    contextMenu.hidden = true;
    if (item.dataset.ctx === 'locate') { state.inspectorTab = 'lineage'; state.inspectorOpen = true; state.s1.highlightLinked = true; renderAll(); }
    else if (item.dataset.ctx === 'copy-live') toast('已复制为动态引用对象（粘贴至文档或演示将随源同步）', 'live');
    else if (item.dataset.ctx === 'copy-frozen') toast('已复制为冻结快照（锁定当前版本号）', 'info');
  });

  // 复选框、滑杆与输入框监听
  document.addEventListener('change', e => {
    if (e.target.dataset?.sim) {
      state.sim[e.target.dataset.sim] = e.target.checked;
      renderAll();
    }
  });
  document.addEventListener('input', e => {
    if (e.target.id === 'wb-brightness') {
      state.s2.brightness = Number(e.target.value);
      paintWbCanvases();
    } else if (e.target.id === 'ref-search') {
      state.s4.search = e.target.value;
      renderWorkspace();
      $('ref-search')?.focus();
    } else if (e.target.id === 'palette-input') {
      renderPaletteItems(e.target.value);
    }
  });

  // S2 ImageJ 画布点击平移 ROI
  document.addEventListener('pointerdown', e => {
    const box = e.target.closest?.('#ij-canvas-box');
    if (!box) return;
    const rect = box.getBoundingClientRect();
    const px = Math.round(((e.clientX - rect.left) / rect.width) * WB_W);
    const py = Math.round(((e.clientY - rect.top) / rect.height) * WB_H);
    const r = state.s2.roi;
    state.s2.roi = {
      ...r,
      x: clamp(Math.round(px - r.w / 2), 0, WB_W - r.w),
      y: clamp(Math.round(py - r.h / 2), 0, WB_H - r.h)
    };
    renderAll();
  });

  // 公式栏与命令面板回车提交（遵守 IME 保护）
  document.addEventListener('keydown', e => {
    if (e.isComposing || e.keyCode === 229 || state.imeComposing || state.sim.imeMock) return;
    if (e.target.id === 'formula-input' && e.key === 'Enter' && state.s1.selectedCell.c > 0) {
      e.preventDefault();
      editS1Cell(state.s1.activeGridTab, state.s1.selectedCell.r, state.s1.selectedCell.c === 1 ? 'b' : 'c', e.target.value);
    } else if (e.target.id === 'palette-input' && e.key === 'Enter') {
      e.preventDefault();
      const first = paletteList.querySelector('.la-palette-item');
      first?.click();
    }
  });

  paletteBackdrop.addEventListener('click', e => { if (e.target === paletteBackdrop) closePalette(); });
  commitBackdrop.addEventListener('click', e => { if (e.target === commitBackdrop) closeCommitModal(); });
  window.addEventListener('resize', () => {
    if (window.innerWidth < 1200) { state.navOpen = false; state.inspectorOpen = false; }
    renderChrome();
  });

  // 初始启动
  if (window.innerWidth < 1200) { state.navOpen = false; state.inspectorOpen = false; }
  renderAll();
})();
