/* V0.8.0 CCK-8 Multi-Source & 96-Well Plate Dedicated Experiment Controller */
(function () {
  const ROWS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
  const COLS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  const PALETTE_POOL = ['#2563EB', '#0D9488', '#E11D48', '#D97706', '#7C3AED', '#059669', '#DB2777', '#4F46E5'];

  const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  const fmtNum = (v, d = 3) => (v == null || !Number.isFinite(Number(v))) ? '—' : Number(v).toFixed(d);
  const fmtP = p => {
    if (p == null || !Number.isFinite(Number(p))) return '—';
    const n = Number(p);
    if (n < 0.0001) return 'P < 0.0001';
    return 'P = ' + (n < 0.01 ? n.toFixed(4) : n.toFixed(3));
  };

  window.createCck8Controller = function createCck8Controller(ctx) {
    const ui = {
      session: null,
      computed: null,
      brushId: 'ctrl',
      loading: false,
      sending: false,
      painting: false,
      paintValue: null,
      error: '',
    };

    function currentWells() {
      const s = ui.session;
      if (!s) return {};
      if (s.shareLayout !== false) return s.sharedWells || {};
      return (s.perSourceWells && s.activeSourceId && s.perSourceWells[s.activeSourceId]) || {};
    }

    function activeSource() {
      const s = ui.session;
      if (!s || !Array.isArray(s.sources) || !s.sources.length) return null;
      return s.sources.find(x => x.sourceId === s.activeSourceId) || s.sources[0];
    }

    function activeSheet(src) {
      if (!src || !Array.isArray(src.sheets) || !src.sheets.length) return null;
      return src.sheets.find(sh => sh.name === src.activeSheet) || src.sheets[0];
    }

    async function load() {
      ui.loading = true;
      ui.error = '';
      try {
        const res = await ctx.call('cck8.state');
        ui.session = res.session;
        ui.computed = res.computed;
        if (ui.session?.groups?.length && !ui.session.groups.some(g => g.id === ui.brushId) && ui.brushId !== '__erase__') {
          ui.brushId = ui.session.groups.find(g => g.role === 'control')?.id || ui.session.groups[0].id;
        }
      } catch (err) {
        ui.error = err?.message || '读取 CCK-8 状态失败';
      } finally {
        ui.loading = false;
      }
      ctx.render();
    }

    async function patch(params) {
      ui.error = '';
      const res = await ctx.call('cck8.update', params);
      ui.session = res.session;
      ui.computed = res.computed;
      ctx.render();
      return res;
    }

    async function importViaNative() {
      if (ctx.isNative && ctx.isNative()) {
        try {
          const out = await ctx.request('host.importDataFiles', { addToCck8: true, expandSheets: true });
          if (out?.cck8) {
            ui.session = out.cck8.session;
            ui.computed = out.cck8.computed;
            if (out.project) ctx.onProjectUpdated?.(out.project);
            ctx.render();
            ctx.toast(`已导入 ${out.sources?.length || 0} 份酶标仪数据源`);
          }
          return;
        } catch (err) {
          if (err?.reason === 'user_cancelled') return;
          ctx.showError?.(err);
          return;
        }
      }
      const inp = document.getElementById('cck8-file-input');
      if (inp) {
        inp.value = '';
        inp.click();
      }
    }

    async function importFileObjects(fileList) {
      const files = Array.from(fileList || []);
      if (!files.length) return;
      const encoded = [];
      for (const f of files) {
        const buf = await f.arrayBuffer();
        const bytes = new Uint8Array(buf);
        let bin = '';
        const chunk = 0x8000;
        for (let i = 0; i < bytes.length; i += chunk) {
          bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
        }
        encoded.push({ name: f.name, contentBase64: btoa(bin) });
      }
      const out = await ctx.call('data.import_files', { files: encoded, addToCck8: true, expandSheets: true });
      if (out?.cck8) {
        ui.session = out.cck8.session;
        ui.computed = out.cck8.computed;
      }
      if (out?.project) ctx.onProjectUpdated?.(out.project);
      ctx.render();
      ctx.toast(`已导入 ${out?.sources?.length || encoded.length} 份数据源`);
    }

    async function handleDroppedData(resp) {
      if (!resp?.ok || !resp.result?.sources?.length) return;
      const res = await patch({ addSources: resp.result.sources });
      if (resp.result.project) ctx.onProjectUpdated?.(resp.result.project);
      ctx.toast(`已拖入 ${resp.result.sources.length} 份 CCK-8 数据源`);
      return res;
    }

    function applyWellsLocal(wellIds, targetBrush) {
      const s = ui.session;
      if (!s) return;
      const map = Object.assign({}, currentWells());
      for (const wid of wellIds) {
        if (!targetBrush || targetBrush === '__erase__') delete map[wid];
        else map[wid] = targetBrush;
      }
      if (s.shareLayout !== false) {
        s.sharedWells = map;
      } else if (s.activeSourceId) {
        s.perSourceWells = Object.assign({}, s.perSourceWells, { [s.activeSourceId]: map });
      }
    }

    async function commitWells() {
      const s = ui.session;
      if (!s) return;
      if (s.shareLayout !== false) {
        await patch({ sharedWells: s.sharedWells || {} });
      } else {
        await patch({ perSourceWells: s.perSourceWells || {} });
      }
    }

    async function applyQuickPreset(kind) {
      const s = ui.session;
      if (!s) return;
      const groups = s.groups || [];
      const wells = {};
      if (kind === 'by_row') {
        groups.forEach((g, idx) => {
          if (idx >= ROWS.length) return;
          const r = ROWS[idx];
          for (const c of COLS.slice(0, 6)) wells[`${r}${c}`] = g.id;
        });
      } else if (kind === 'by_col') {
        groups.forEach((g, idx) => {
          const c = idx + 1;
          if (c > 12) return;
          for (const r of ROWS.slice(0, 6)) wells[`${r}${c}`] = g.id;
        });
      }
      if (s.shareLayout !== false) await patch({ sharedWells: wells });
      else if (s.activeSourceId) await patch({ perSourceWells: Object.assign({}, s.perSourceWells, { [s.activeSourceId]: wells }) });
      ctx.toast(kind === 'by_row' ? '已按行快速分配 96 孔板分组' : '已按列快速分配 96 孔板分组');
    }

    async function addGroup() {
      const s = ui.session;
      if (!s) return;
      const groups = (s.groups || []).map(g => Object.assign({}, g));
      const treatCount = groups.filter(g => g.role === 'treatment').length;
      const color = PALETTE_POOL[treatCount % PALETTE_POOL.length];
      const nextDose = treatCount === 0 ? 1 : Number((Math.pow(10, Math.min(4, treatCount))).toPrecision(2));
      const newG = {
        id: `grp-${Date.now().toString(36).slice(-4)}${treatCount + 1}`,
        name: `实验组 ${treatCount + 1}`,
        role: 'treatment',
        color,
        dose: nextDose,
      };
      groups.push(newG);
      ui.brushId = newG.id;
      await patch({ groups });
    }

    async function sendToPrism() {
      if (ui.sending) return;
      ui.sending = true;
      ctx.render();
      try {
        const out = await ctx.call('cck8.send_to_prism', { chartStyle: ui.session?.chartStyle || 'line' });
        await ctx.openPrismResult(out);
      } catch (err) {
        ctx.showError?.(err);
      } finally {
        ui.sending = false;
        ctx.render();
      }
    }

    function renderHtml() {
      const s = ui.session;
      const comp = ui.computed;
      if (!s) {
        return `<div class="work-content cck8-stage"><section class="work-card" style="padding:28px;text-align:center"><p class="work-muted">${ui.loading ? '正在加载 CCK-8 工作台…' : esc(ui.error || '正在初始化…')}</p></section></div>`;
      }
      const sources = s.sources || [];
      const curSrc = activeSource();
      const curSheet = activeSheet(curSrc);
      const wellsMap = currentWells();
      const groups = s.groups || [];
      const groupById = Object.fromEntries(groups.map(g => [g.id, g]));
      const plateSumById = Object.fromEntries((comp?.plateSummaries || []).map(p => [p.sourceId, p]));

      const modeTabs = [
        { id: 'viability', label: '细胞活力 %' },
        { id: 'proliferation', label: '多时间点增殖' },
        { id: 'ic50', label: 'IC50 药敏' },
      ].map(m => `<button type="button" class="mode-btn ${s.mode === m.id ? 'is-active' : ''}" data-cck8-mode="${m.id}">${m.label}</button>`).join('');

      const sourceStrip = sources.length ? `<div class="cck8-sources-strip" id="cck8-sources-strip">
        ${sources.map(src => {
          const isAct = curSrc && src.sourceId === curSrc.sourceId;
          const ps = plateSumById[src.sourceId];
          const multiSheets = Array.isArray(src.sheets) && src.sheets.length > 1;
          return `<div class="cck8-src-card ${isAct ? 'is-active' : ''}" data-cck8-select-src="${esc(src.sourceId)}">
            <div class="cck8-src-row1">
              <span class="cck8-src-name" title="${esc(src.filename)}">${esc(src.filename)}</span>
              <button type="button" class="cck8-src-rm" data-cck8-rm-src="${esc(src.sourceId)}" title="移除此数据源">×</button>
            </div>
            <div class="cck8-src-row2">
              <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="cck8-tp-input" data-cck8-tp-src="${esc(src.sourceId)}" value="${esc(src.timepoint || '')}" placeholder="时间点如 24h" aria-label="时间点标签">
              <span class="cck8-src-kind">${src.detectedKind === 'plate96' ? '96孔板' : '表格'}</span>
              ${ps && ps.blankN > 0 ? `<span class="cck8-src-blank" title="本板空白孔均值">B=${fmtNum(ps.blankMean, 3)}</span>` : ''}
            </div>
            ${multiSheets ? `<select class="cck8-sheet-sel" data-cck8-sheet-src="${esc(src.sourceId)}" aria-label="选择工作表">${src.sheets.map(sh => `<option value="${esc(sh.name)}" ${sh.name === src.activeSheet ? 'selected' : ''}>${esc(sh.name)}</option>`).join('')}</select>` : ''}
          </div>`;
        }).join('')}
      </div>` : '';

      let mainVisual = '';
      if (!curSrc) {
        mainVisual = `<div class="cck8-empty-drop" id="cck8-empty-drop">
          <div class="cck8-empty-icon">🧪</div>
          <h3>导入一个或多个 CCK-8 酶标仪 Excel / CSV 文件</h3>
          <p class="work-muted">支持一次选中多时间点文件（如 <code>CCK8_0h.xlsx</code>、<code>24h.xlsx</code>、<code>48h.xlsx</code>、<code>72h.xlsx</code>）或单文件多工作表，自动识别 96 孔板矩阵并跳过仪器表头；原文件全程只读。</p>
          <div class="cck8-empty-actions">
            <button type="button" class="btn btn-primary" data-cck8-import="1">＋ 批量导入 Excel / CSV…</button>
          </div>
        </div>`;
      } else if (curSheet?.detectedKind === 'plate96' && curSheet.plate96) {
        const g96 = curSheet.plate96.grid96 || [];
        const brushBar = `<div class="cck8-brush-bar">
          <div class="cck8-brush-chips">
            ${groups.map(g => {
              const active = ui.brushId === g.id;
              const doseInput = s.mode === 'ic50' && g.role === 'treatment'
                ? `<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="cck8-dose-in" data-cck8-dose-grp="${esc(g.id)}" value="${esc(g.dose ?? '')}" placeholder="μM" title="浓度 (μM)" aria-label="${esc(g.name)} 浓度">`
                : '';
              return `<div class="cck8-brush-wrap ${active ? 'is-active' : ''}">
                <button type="button" class="cck8-brush-btn ${active ? 'is-active' : ''}" data-cck8-brush="${esc(g.id)}">
                  <span class="cck8-swatch" style="background:${esc(g.color)}"></span>
                  <span>${esc(g.name)}</span>
                </button>${doseInput}
              </div>`;
            }).join('')}
            <button type="button" class="btn btn-ghost btn-xs" data-cck8-add-grp="1">＋ 加组</button>
            <button type="button" class="cck8-brush-btn ${ui.brushId === '__erase__' ? 'is-active' : ''}" data-cck8-brush="__erase__">清除孔</button>
          </div>
          <div class="cck8-plate-tools">
            <label class="cck8-share-toggle"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="cck8-share-layout" ${s.shareLayout !== false ? 'checked' : ''}><span>排板套用到全部时间点</span></label>
            <button type="button" class="btn btn-ghost btn-xs" data-cck8-preset="by_row">按行分组</button>
            <button type="button" class="btn btn-ghost btn-xs" data-cck8-preset="by_col">按列分组</button>
            <button type="button" class="btn btn-ghost btn-xs" data-cck8-reset-wells="1">清空排板</button>
          </div>
        </div>`;

        const headerCols = `<tr><th class="cck8-corner">96</th>${COLS.map(c => `<th class="cck8-col-hd" data-cck8-paint-col="${c}" title="点击整列刷为当前分组">${c}</th>`).join('')}</tr>`;
        const bodyRows = ROWS.map((rLetter, ri) => {
          const tds = COLS.map((cNum, ci) => {
            const wid = `${rLetter}${cNum}`;
            const rawV = g96[ri] ? g96[ri][ci] : null;
            const gid = wellsMap[wid];
            const grp = gid ? groupById[gid] : null;
            const bgStyle = grp ? `background:${grp.color}22;border-color:${grp.color};` : '';
            const valStr = rawV == null ? '' : Number(rawV).toFixed(3);
            return `<td class="cck8-well-td"><button type="button" class="cck8-well ${grp ? 'is-assigned' : ''} ${rawV == null ? 'is-empty' : ''}" data-well="${wid}" style="${bgStyle}" title="${wid}${rawV != null ? ' · OD=' + valStr : ' · 空孔'}${grp ? ' · ' + grp.name : ''}">
              <span class="cck8-well-od">${valStr || '·'}</span>
              ${grp ? `<span class="cck8-well-tag" style="background:${grp.color}"></span>` : ''}
            </button></td>`;
          }).join('');
          return `<tr><th class="cck8-row-hd" data-cck8-paint-row="${rLetter}" title="点击整行刷为当前分组">${rLetter}</th>${tds}</tr>`;
        }).join('');

        mainVisual = `${brushBar}
          <div class="cck8-plate-wrap">
            <table class="cck8-plate-table" id="cck8-plate-grid"><thead>${headerCols}</thead><tbody>${bodyRows}</tbody></table>
          </div>
          <div class="cck8-plate-foot">
            <span>当前预览：<strong>${esc(curSrc.filename)}</strong>${curSrc.activeSheet ? ` · ${esc(curSrc.activeSheet)}` : ''}（有效孔 ${curSheet.plate96.validWellCount}/96，OD 范围 ${fmtNum(curSheet.plate96.minVal, 3)}–${fmtNum(curSheet.plate96.maxVal, 3)}）</span>
            <span>点击或拖选孔位，也可点 A–H / 1–12 整行整列排板</span>
          </div>`;
      } else {
        const tab = curSheet?.table || { headers: [], rows: [] };
        const previewRows = (tab.rows || []).slice(0, 14);
        mainVisual = `<div class="cck8-table-preview">
          <div class="cck8-plate-foot" style="margin-bottom:8px">
            <span><strong>表格模式</strong>：${esc(curSrc.filename)}（${tab.rowCount || 0} 行 × ${tab.colCount || 0} 列，自动识别空白/分组列）</span>
          </div>
          <div class="work-table-wrap"><table class="work-table">
            <thead><tr>${(tab.headers || []).map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead>
            <tbody>${previewRows.map(r => `<tr>${(tab.headers || []).map((_, i) => `<td class="mono">${esc(r[i] ?? '')}</td>`).join('')}</tr>`).join('')}</tbody>
          </table></div>
        </div>`;
      }

      // Right computation & results card
      const metricSelector = s.mode === 'proliferation' ? `<div class="cck8-metric-row">
        <label class="cck8-metric-label" for="cck8-metric-sel">计算指标</label>
        <select class="work-select" id="cck8-metric-sel" data-cck8-metric-sel="1">
          <option value="net_od" ${s.metric === 'net_od' ? 'selected' : ''}>扣空白净 OD450</option>
          <option value="fold_0h" ${s.metric === 'fold_0h' ? 'selected' : ''}>相对 0h 增殖倍数</option>
          <option value="viability_pct" ${s.metric === 'viability_pct' ? 'selected' : ''}>相对对照组活力 %</option>
        </select>
      </div>
      <div class="cck8-metric-row">
        <label class="cck8-metric-label" for="cck8-chart-style-sel">图表样式</label>
        <select class="work-select" id="cck8-chart-style-sel" data-cck8-chart-style-sel="1">
          <option value="line" ${(s.chartStyle || 'line') === 'line' ? 'selected' : ''}>折线图（均值 ± SD 增殖曲线，推荐）</option>
          <option value="bar" ${s.chartStyle === 'bar' ? 'selected' : ''}>分组柱状图</option>
        </select>
      </div>` : '';

      const warningsHtml = (comp?.warnings || []).length
        ? `<div class="cck8-warn-box">${comp.warnings.slice(0, 3).map(w => `<div>⚠ ${esc(w)}</div>`).join('')}</div>` : '';

      let resultBody = '';
      if (comp?.ready && comp.groups?.length) {
        const tps = comp.timepoints || [];
        const rowsHtml = comp.groups.map(g => {
          const cells = tps.map(tp => {
            const cell = comp.matrix?.[g.id]?.[tp];
            if (!cell) return '<td class="work-muted">—</td>';
            const dec = comp.unit === '%' ? 1 : 3;
            return `<td class="mono cck8-val-cell" title="n=${cell.n} · Mean=${fmtNum(cell.mean, 4)} ± SD=${fmtNum(cell.sd, 4)}"><div class="cck8-mean">${fmtNum(cell.mean, dec)}</div><div class="cck8-sd">±${fmtNum(cell.sd, dec)}</div></td>`;
          }).join('');
          return `<tr><th><span class="cck8-dot" style="background:${esc(g.color || '#2563EB')}"></span>${esc(g.name)}</th>${cells}</tr>`;
        }).join('');

        const statsPill = comp.ic50Fit
          ? `<div class="cck8-stat-card"><strong>SciPy 4PL IC50</strong><span class="mono">IC50 = ${fmtNum(comp.ic50Fit.ic50, 3)} · R² = ${fmtNum(comp.ic50Fit.rSquared, 4)} · Hill = ${fmtNum(comp.ic50Fit.hillSlope, 2)}</span></div>`
          : (comp.stats ? `<div class="cck8-stat-card"><strong>${esc(comp.stats.method)}</strong><span class="mono">${fmtP(comp.stats.pValue)}</span></div>` : '');

        const blankStrip = (comp.plateSummaries || []).length
          ? `<div class="cck8-blank-strip">${comp.plateSummaries.map(p => `<span class="cck8-blank-pill">${esc(p.timepoint)}: Blank ${fmtNum(p.blankMean, 3)} (n=${p.blankN})</span>`).join('')}</div>` : '';

        resultBody = `${blankStrip}
          <div class="work-table-wrap cck8-res-table-wrap"><table class="work-table cck8-res-table">
            <thead><tr><th>分组 (${esc(comp.unit)})</th>${tps.map(tp => `<th>${esc(tp)}</th>`).join('')}</tr></thead>
            <tbody>${rowsHtml}</tbody>
          </table></div>${statsPill}`;
      } else {
        resultBody = `<p class="work-muted" style="margin:8px 0">导入酶标仪 Excel/CSV 并在左侧 96 孔板上刷选「空白 / 对照 / 实验组」孔位后，此处实时计算 Mean ± SD、活力% / 增殖倍数 / IC50。</p>`;
      }

      const canSend = Boolean(comp?.ready && comp.groups?.length && !ui.sending);
      return `<div class="work-content cck8-stage" id="cck8-workspace">
        <div class="cck8-top-bar">
          <div class="cck8-top-left">
            <button type="button" class="btn btn-ghost btn-sm" data-scene-go="hub">← 实验大厅</button>
            <h2 class="cck8-title">CCK-8 细胞增殖与毒性</h2>
            <span class="pill p-info">openpyxl + SciPy · 多源酶标仪</span>
          </div>
          <div class="cck8-top-right">
            <div class="mode-seg" role="tablist" aria-label="CCK-8 分析模式">${modeTabs}</div>
            <button type="button" class="btn btn-primary btn-sm" id="btn-cck8-import" data-cck8-import="1">＋ 导入多个 Excel / CSV…</button>
            <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="file" id="cck8-file-input" multiple accept=".xlsx,.xls,.csv,.tsv,.txt" hidden>
          </div>
        </div>
        ${sourceStrip}
        <div class="cck8-split">
          <section class="work-card cck8-plate-card">${mainVisual}</section>
          <aside class="work-card cck8-result-card">
            <div class="cck8-res-hd">
              <h3 class="work-title" style="margin:0;font-size:13.5px">权威计算结果</h3>
              <span class="work-muted" style="font-size:11px">${sources.length} 个数据源</span>
            </div>
            ${metricSelector}
            ${warningsHtml}
            ${resultBody}
            <div class="cck8-res-ft">
              <div class="cck8-prov">引擎溯源：${esc(comp?.engineProvenance?.parser || 'openpyxl')} · ${esc(comp?.engineProvenance?.compute || 'NumPy + SciPy')}</div>
              <button type="button" class="btn btn-primary cck8-send-btn" id="btn-cck8-send-prism" data-cck8-send="1" ${canSend ? '' : 'disabled'}>${ui.sending ? '正在生成 Prism 图表…' : '一键生成 Prism 数据表与科研图 →'}</button>
            </div>
          </aside>
        </div>
      </div>`;
    }

    function bind(stageEl) {
      if (!stageEl || stageEl.__cck8Bound) return;
      stageEl.__cck8Bound = true;

      stageEl.addEventListener('click', async e => {
        const t = e.target;
        if (!t || !t.closest('#cck8-workspace')) return;
        const imp = t.closest('[data-cck8-import]');
        if (imp) { e.preventDefault(); await importViaNative(); return; }

        const modeBtn = t.closest('[data-cck8-mode]');
        if (modeBtn) {
          const nextMode = modeBtn.dataset.cck8Mode;
          const nextMetric = nextMode === 'viability' || nextMode === 'ic50' ? 'viability_pct' : 'net_od';
          await patch({ mode: nextMode, metric: nextMetric });
          return;
        }
        const rmBtn = t.closest('[data-cck8-rm-src]');
        if (rmBtn) {
          e.stopPropagation();
          await patch({ removeSourceId: rmBtn.dataset.cck8RmSrc });
          return;
        }
        const srcCard = t.closest('[data-cck8-select-src]');
        if (srcCard && !t.closest('input,select,button')) {
          await patch({ activeSourceId: srcCard.dataset.cck8SelectSrc });
          return;
        }
        const brushBtn = t.closest('[data-cck8-brush]');
        if (brushBtn) {
          ui.brushId = brushBtn.dataset.cck8Brush;
          ctx.render();
          return;
        }
        if (t.closest('[data-cck8-add-grp]')) { await addGroup(); return; }
        const preset = t.closest('[data-cck8-preset]');
        if (preset) { await applyQuickPreset(preset.dataset.cck8Preset); return; }
        if (t.closest('[data-cck8-reset-wells]')) { await patch({ resetWells: true }); return; }
        if (t.closest('[data-cck8-send]')) { await sendToPrism(); return; }

        const colHd = t.closest('[data-cck8-paint-col]');
        if (colHd) {
          const col = Number(colHd.dataset.cck8PaintCol);
          applyWellsLocal(ROWS.map(r => `${r}${col}`), ui.brushId);
          await commitWells();
          return;
        }
        const rowHd = t.closest('[data-cck8-paint-row]');
        if (rowHd) {
          const r = rowHd.dataset.cck8PaintRow;
          applyWellsLocal(COLS.map(c => `${r}${c}`), ui.brushId);
          await commitWells();
          return;
        }
      });

      stageEl.addEventListener('pointerdown', e => {
        const well = e.target?.closest?.('[data-well]');
        if (!well || !well.closest('#cck8-workspace')) return;
        e.preventDefault();
        ui.painting = true;
        ui.paintValue = ui.brushId;
        applyWellsLocal([well.dataset.well], ui.paintValue);
        const grp = (ui.session?.groups || []).find(g => g.id === ui.paintValue);
        well.classList.toggle('is-assigned', Boolean(grp));
        well.style.background = grp ? `${grp.color}22` : '';
        well.style.borderColor = grp ? grp.color : '';
      });

      stageEl.addEventListener('pointerover', e => {
        if (!ui.painting) return;
        const well = e.target?.closest?.('[data-well]');
        if (!well || !well.closest('#cck8-workspace')) return;
        applyWellsLocal([well.dataset.well], ui.paintValue);
        const grp = (ui.session?.groups || []).find(g => g.id === ui.paintValue);
        well.classList.toggle('is-assigned', Boolean(grp));
        well.style.background = grp ? `${grp.color}22` : '';
        well.style.borderColor = grp ? grp.color : '';
      });

      if (typeof window !== 'undefined') {
        window.addEventListener('pointerup', async () => {
          if (!ui.painting) return;
          ui.painting = false;
          await commitWells();
        });
      }

      stageEl.addEventListener('change', async e => {
        const t = e.target;
        if (!t || !t.closest('#cck8-workspace')) return;
        if (t.id === 'cck8-file-input') {
          await importFileObjects(t.files);
          return;
        }
        if (t.id === 'cck8-share-layout') {
          await patch({ shareLayout: !!t.checked });
          return;
        }
        if (t.dataset.cck8MetricSel) {
          await patch({ metric: t.value });
          return;
        }
        if (t.dataset.cck8ChartStyleSel) {
          await patch({ chartStyle: t.value });
          return;
        }
        if (t.dataset.cck8TpSrc) {
          await patch({ updateSource: { sourceId: t.dataset.cck8TpSrc, timepoint: t.value } });
          return;
        }
        if (t.dataset.cck8SheetSrc) {
          await patch({ updateSource: { sourceId: t.dataset.cck8SheetSrc, activeSheet: t.value } });
          return;
        }
        if (t.dataset.cck8DoseGrp) {
          const gid = t.dataset.cck8DoseGrp;
          const v = Number(t.value);
          const groups = (ui.session?.groups || []).map(g => g.id === gid ? Object.assign({}, g, { dose: Number.isFinite(v) ? v : null }) : g);
          await patch({ groups });
        }
      });
    }

    return {
      load,
      patch,
      renderHtml,
      bind,
      importViaNative,
      importFileObjects,
      handleDroppedData,
      sendToPrism,
      getState: () => ({ session: ui.session, computed: ui.computed }),
      reset: () => { ui.session = null; ui.computed = null; ui.error = ''; },
    };
  };
})();
