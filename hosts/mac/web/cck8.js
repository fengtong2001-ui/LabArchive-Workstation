/* V0.8.0 CCK-8 Multi-Source & 96-Well Plate Dedicated Experiment Controller */
(function () {
  const ROWS = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
  const COLS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  const PALETTE_POOL = ['#2563EB', '#0D9488', '#E11D48', '#D97706', '#7C3AED', '#059669', '#DB2777', '#4F46E5'];

  const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  const safeColor = c => {
    const s = String(c ?? '').trim();
    return /^#[0-9a-fA-F]{6}$/.test(s) ? s : '#2563EB';
  };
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
      paintPointerId: null,
      paintValue: null,
      paintBeforeSnap: null,
      paintDirty: false,
      justPaintedWell: null,
      undoStack: [],
      redoStack: [],
      error: '',
    };
    const UNDO_LIMIT = 40;
    let writes=Promise.resolve(), failed=null;
    async function flushDrafts(){
      if(ui.locked)return;
      const retry=failed;
      const field=document.activeElement;
      if(field?.closest?.('#cck8-workspace') && field.tagName==='INPUT')field.blur?.();
      await stopPainting();
      if(retry && retry===failed)await patch(retry.params,retry.opts);
      await writes;
      if(failed)throw failed.error;
    }

    function cloneJson(v) {
      return v == null ? v : JSON.parse(JSON.stringify(v));
    }

    function snapshotSession(s) {
      if (!s) return null;
      return {
        mode: s.mode || 'proliferation',
        metric: s.metric || 'net_od',
        chartStyle: s.chartStyle || 'line',
        ic50Timepoint: s.ic50Timepoint ?? null,
        shareLayout: s.shareLayout !== false,
        groups: cloneJson(s.groups || []),
        independentWells:s.independentWells===true, wellSamples:cloneJson(s.wellSamples||{}),
        sharedWells: cloneJson(s.sharedWells || {}),
        perSourceWells: cloneJson(s.perSourceWells || {}),
        tableMapping: cloneJson(s.tableMapping || {}),
      };
    }

    function pushUndoSnapshot(prevSnap) {
      if (!prevSnap) return;
      const prevKey = JSON.stringify(prevSnap);
      const curKey = JSON.stringify(snapshotSession(ui.session));
      if (prevKey === curKey) return;
      const top = ui.undoStack[ui.undoStack.length - 1];
      if (!top || JSON.stringify(top) !== prevKey) {
        ui.undoStack.push(prevSnap);
        if (ui.undoStack.length > UNDO_LIMIT) ui.undoStack.shift();
      }
      ui.redoStack = [];
    }

    function canUndo() { return !ui.locked && ui.undoStack.length > 0; }
    function canRedo() { return !ui.locked && ui.redoStack.length > 0; }

    async function undo() {
      if (ui.locked || !ui.undoStack.length || !ui.session) return false;
      const curSnap = snapshotSession(ui.session);
      const prevSnap = ui.undoStack.pop();
      if (curSnap) ui.redoStack.push(curSnap);
      await patch(prevSnap, { skipUndo: true });
      return true;
    }

    async function redo() {
      if (ui.locked || !ui.redoStack.length || !ui.session) return false;
      const curSnap = snapshotSession(ui.session);
      const nextSnap = ui.redoStack.pop();
      if (curSnap) ui.undoStack.push(curSnap);
      await patch(nextSnap, { skipUndo: true });
      return true;
    }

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

    function currentProjectKey() {
      return ctx.getProjectKey ? String(ctx.getProjectKey() || '') : '';
    }

    function currentProjectId() {
      return ctx.getProjectId ? (ctx.getProjectId() || undefined) : undefined;
    }

    function captureUiState() {
      if (typeof document === 'undefined') return null;
      const ws = document.getElementById('cck8-workspace');
      if (!ws) return null;
      const strip = document.getElementById('cck8-sources-strip');
      const stage = document.getElementById('stage');
      const resWrap = ws.querySelector('.cck8-res-table-wrap');
      const ae = document.activeElement;
      let focusSelector = null;
      let selStart = null, selEnd = null;
      if (ae && ws.contains(ae)) {
        if (ae.dataset?.well) focusSelector = `[data-well="${CSS.escape(ae.dataset.well)}"]`;
        else if (ae.dataset?.cck8TpSrc) focusSelector = `[data-cck8-tp-src="${CSS.escape(ae.dataset.cck8TpSrc)}"]`;
        else if (ae.dataset?.cck8SheetSrc) focusSelector = `[data-cck8-sheet-src="${CSS.escape(ae.dataset.cck8SheetSrc)}"]`;
        else if (ae.dataset?.cck8DoseGrp) focusSelector = `[data-cck8-dose-grp="${CSS.escape(ae.dataset.cck8DoseGrp)}"]`;
        else if (ae.dataset?.cck8Brush) focusSelector = `[data-cck8-brush="${CSS.escape(ae.dataset.cck8Brush)}"]`;
        else if (ae.dataset?.cck8Mode) focusSelector = `[data-cck8-mode="${CSS.escape(ae.dataset.cck8Mode)}"]`;
        else if (ae.id) focusSelector = `#${CSS.escape(ae.id)}`;
        if (typeof ae.selectionStart === 'number') {
          selStart = ae.selectionStart;
          selEnd = ae.selectionEnd;
        }
      }
      return {
        stripScrollLeft: strip ? strip.scrollLeft : 0,
        wsScrollTop: ws.scrollTop || 0,
        stageScrollTop: stage ? stage.scrollTop : 0,
        resScrollTop: resWrap ? resWrap.scrollTop : 0,
        focusSelector,
        selStart,
        selEnd,
      };
    }

    function restoreUiState(snap) {
      if (!snap || typeof document === 'undefined') return;
      const ws = document.getElementById('cck8-workspace');
      if (!ws) return;
      const strip = document.getElementById('cck8-sources-strip');
      if (strip && snap.stripScrollLeft) strip.scrollLeft = snap.stripScrollLeft;
      if (snap.wsScrollTop) ws.scrollTop = snap.wsScrollTop;
      const stage = document.getElementById('stage');
      if (stage && snap.stageScrollTop) stage.scrollTop = snap.stageScrollTop;
      const resWrap = ws.querySelector('.cck8-res-table-wrap');
      if (resWrap && snap.resScrollTop) resWrap.scrollTop = snap.resScrollTop;
      if (snap.focusSelector) {
        const el = ws.querySelector(snap.focusSelector);
        if (el && typeof el.focus === 'function') {
          try { el.focus({ preventScroll: true }); } catch (_) { el.focus(); }
          if (snap.selStart != null && typeof el.setSelectionRange === 'function') {
            try { el.setSelectionRange(snap.selStart, snap.selEnd ?? snap.selStart); } catch (_) {}
          }
        }
      }
    }

    function renderPreservingUi() {
      const snap = captureUiState();
      ctx.render();
      restoreUiState(snap);
    }

    async function load() {
      const projKey = currentProjectKey();
      const projectId = currentProjectId();
      ui.loading = true;
      ui.error = '';
      try {
        const res = await ctx.call('cck8.state', projectId ? { projectId } : {});
        if (projKey && currentProjectKey() !== projKey) return;
        if(ui.locked && !res.warningCode){failed=null;ui.undoStack=[];ui.redoStack=[];}
        ui.locked=res.warningCode==='cck8_session_corrupt';
        ui.backupFailed=!!res.backupFailed;
        ui.session = res.session;
        ui.computed = res.computed;
        if (res.warning && !ui.locked) ctx.toast?.(res.warning);
        if (ui.session?.groups?.length && !ui.session.groups.some(g => g.id === ui.brushId) && ui.brushId !== '__erase__') {
          ui.brushId = ui.session.groups.find(g => g.role === 'control')?.id || ui.session.groups[0].id;
        }
      } catch (err) {
        if (projKey && currentProjectKey() !== projKey) return;
        ui.error = err?.message || '读取 CCK-8 状态失败';
      } finally {
        if (!projKey || currentProjectKey() === projKey) ui.loading = false;
      }
      if (projKey && currentProjectKey() !== projKey) return;
      renderPreservingUi();
    }

    function patch(params, opts = {}) {
      const key=currentProjectKey();
      if(ui.locked && !params.resetAll)return Promise.reject(Error('损坏会话已锁定'));
      const next=writes.then(async()=>{
        if(key!==currentProjectKey())throw Error('项目会话已结束');
        try {
          const res=await applyPatch(params,opts);
          if(key===currentProjectKey())failed=null;
          return res;
        } catch(error) {
          if(key===currentProjectKey()){
            failed={params,opts,error};
            ctx.toast?.('孔板未保存 · '+error.message);
          }
          throw error;
        }
      });
      writes=next.catch(()=>{});
      return next;
    }

    async function applyPatch(params, opts) {
      const projKey = currentProjectKey();
      const projectId = currentProjectId();
      ui.error = '';
      const beforeSnap = (!opts.skipUndo && ui.session) ? snapshotSession(ui.session) : null;
      const reqParams = projectId ? Object.assign({}, params, { projectId }) : params;
      const res = await ctx.call('cck8.update', reqParams);
      if (projKey && currentProjectKey() !== projKey) return res;
      if(res.saved===false || res.warningCode==='cck8_session_corrupt'){
        ui.locked=true;ui.backupFailed=!!res.backupFailed;
        renderPreservingUi();
        throw Error('原会话尚未恢复，已锁定编辑');
      }
      if(res.recovered){ui.locked=false;ui.undoStack=[];ui.redoStack=[];opts={...opts,skipUndo:true};}
      ui.session = res.session;
      ui.computed = res.computed;
      if (beforeSnap && !opts.skipUndo) {
        pushUndoSnapshot(beforeSnap);
      }
      renderPreservingUi();
      return res;
    }

    async function importViaNative() {
      const projKey = currentProjectKey();
      if (ctx.isNative && ctx.isNative()) {
        try {
          const out = await ctx.request('host.importDataFiles', { addToCck8: true, expandSheets: true });
          if (projKey && currentProjectKey() !== projKey) return;
          if (out?.cck8) {
            ui.session = out.cck8.session;
            ui.computed = out.cck8.computed;
            if (out.project) ctx.onProjectUpdated?.(out.project);
            renderPreservingUi();
            ctx.toast(out.duplicatesSkipped?`同批次已跳过 ${out.duplicatesSkipped} 份重复来源`:`已导入 ${out.sources?.length || 0} 份酶标仪数据源`);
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
      const projKey = currentProjectKey();
      const projectId = currentProjectId();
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
      if (projKey!==currentProjectKey() || ui.locked) return;
      const reqPayload = { files: encoded, addToCck8: true, expandSheets: true };
      if (projectId) reqPayload.projectId = projectId;
      const out = await ctx.call('data.import_files', reqPayload);
      if (projKey && currentProjectKey() !== projKey) return;
      if (out?.cck8) {
        ui.session = out.cck8.session;
        ui.computed = out.cck8.computed;
      }
      if (out?.project) ctx.onProjectUpdated?.(out.project);
      renderPreservingUi();
      ctx.toast(out.duplicatesSkipped?`同批次已跳过 ${out.duplicatesSkipped} 份重复来源`:`已导入 ${out?.sources?.length || encoded.length} 份数据源`);
    }

    async function handleDroppedData(resp) {
      const projKey = currentProjectKey();
      if (!resp?.ok || !resp.result?.sources?.length) return;
      const res = await patch({ addSources: resp.result.sources });
      if (projKey && currentProjectKey() !== projKey) return res;
      if (resp.result.project) ctx.onProjectUpdated?.(resp.result.project);
      ctx.toast(`已按批次判重 · 当前 ${ui.session.sources.length} 份 CCK-8 数据源`);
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

    async function commitWells(beforeSnap = null) {
      const s = ui.session;
      if (!s) return;
      const payload = s.shareLayout !== false
        ? { sharedWells: s.sharedWells || {} }
        : { perSourceWells: s.perSourceWells || {} };
      if (beforeSnap) {
        const res = await patch(payload, { skipUndo: true });
        pushUndoSnapshot(beforeSnap);
        renderPreservingUi();
        return res;
      }
      return await patch(payload);
    }

    async function stopPainting({ commit = true } = {}) {
      if (!ui.painting) return;
      const wasDirty = ui.paintDirty;
      const beforeSnap = ui.paintBeforeSnap;
      ui.painting = false;
      ui.paintPointerId = null;
      ui.paintBeforeSnap = null;
      ui.paintDirty = false;
      if (commit && wasDirty) {
        await commitWells(beforeSnap);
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

    async function sendToPrism(policy) {
      if (ui.sending || ui.locked) return;
      const projKey = currentProjectKey();
      await flushDrafts();
      if (projKey!==currentProjectKey())return;
      const projectId = currentProjectId();
      ui.sending = true;
      renderPreservingUi();
      try {
        const reqPayload = { chartStyle: ui.session?.chartStyle || 'line', duplicatePolicy:policy, saveAsNew:policy==='snapshot' };
        if (projectId) reqPayload.projectId = projectId;
        const out = await ctx.call('cck8.send_to_prism', reqPayload);
        if (projKey && currentProjectKey() !== projKey) return;
        await ctx.openPrismResult(out);

      } catch (err) {
        if (!projKey || currentProjectKey() === projKey) ctx.showError?.(err);
      } finally {
        ui.sending = false;
        if (!projKey || currentProjectKey() === projKey) renderPreservingUi();
      }
    }

    function renderHtml() {
      const s = ui.session;
      const comp = ui.computed;
      if (!s) {
        return `<div class="work-content cck8-stage"><section class="work-card" style="padding:28px;text-align:center"><p class="work-muted">${ui.loading ? '正在加载 CCK-8 工作台…' : esc(ui.error || '正在初始化…')}</p></section></div>`;
      }
      if(ui.locked)return `<div class="work-content cck8-stage" id="cck8-workspace">
        <div class="cck8-top-bar"><button class="btn btn-sm" data-scene-go="hub">← 实验大厅</button>
        <h2 class="cck8-title">CCK-8 孔板</h2><strong role="alert">会话损坏 · 编辑已锁定</strong></div>
        <section class="work-card" style="padding:32px;max-width:680px;margin:8vh auto;line-height:1.8">
        <h2>无法读取孔板会话</h2><p>原文件保持不变。分组、孔位、统计和送表均已暂停。</p>
        <p>${ui.backupFailed?'备份失败。请检查剩余空间与目录写权限后重试。':'已保留原文件的逐字节备份。可恢复有效文件后重新读取，或从空孔板重新开始。'}</p>
        <button class="btn" data-cck8-reload>重新读取</button>
        <button class="btn btn-primary" data-cck8-recover ${ui.backupFailed?'disabled':''}>保留备份并重建空孔板</button></section></div>`;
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

      const sourceStrip = sources.length ? `<div class="cck8-sources-strip cck8-source-rail" id="cck8-sources-strip">
        ${sources.map(src => {
          const isAct = curSrc && src.sourceId === curSrc.sourceId;
          const ps = plateSumById[src.sourceId];
          const multiSheets = Array.isArray(src.sheets) && src.sheets.length > 1;
          return `<div class="cck8-src-card ${isAct ? 'is-active' : ''}" data-cck8-select-src="${esc(src.sourceId)}">
            <div class="cck8-src-row1">
              <span class="cck8-src-name" title="${esc(src.filename)}">${esc(src.filename)}</span>
              ${isAct ? '<span class="cck8-src-active-badge">当前板</span>' : ''}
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
                ? `<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="cck8-dose-in" style="width:74px" placeholder="药物名" title="药物或处理名称，同名剂量共同拟合" data-cck8-drug="${esc(g.id)}" value="${esc(g.drug||'')}"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="cck8-dose-in" data-cck8-dose-grp="${esc(g.id)}" value="${esc(g.dose ?? '')}" placeholder="μM" title="浓度 (μM)" aria-label="${esc(g.name)} 浓度">`
                : '';
              return `<div class="cck8-brush-wrap ${active ? 'is-active' : ''}">
                <button type="button" class="cck8-brush-btn ${active ? 'is-active' : ''}" data-cck8-brush="${esc(g.id)}">
                  <span class="cck8-swatch" style="background:${safeColor(g.color)}"></span>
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
            const grpCol = grp ? safeColor(grp.color) : '';
            const bgStyle = grp ? `background:${grpCol}22;border-color:${grpCol};` : '';
            const valStr = rawV == null ? '' : Number(rawV).toFixed(3);
            return `<td class="cck8-well-td"><button type="button" class="cck8-well ${grp ? 'is-assigned' : ''} ${rawV == null ? 'is-empty' : ''}" data-well="${wid}" style="${bgStyle}" title="${wid}${rawV != null ? ' · OD=' + valStr : ' · 空孔'}${grp ? ' · ' + grp.name : ''}">
              <span class="cck8-well-od">${valStr || '·'}</span>
              ${grp ? `<span class="cck8-well-tag" style="background:${grpCol}"></span>` : ''}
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
      const availTps = Array.isArray(comp?.availableTimepoints) ? comp.availableTimepoints : [];
      const metricSelector = s.mode === 'proliferation' ? `<div class="cck8-metric-row">
        <label class="cck8-metric-label" for="cck8-metric-sel">计算指标</label>
        <select class="work-select" id="cck8-metric-sel" data-cck8-metric-sel="1">
          <option value="net_od" ${s.metric === 'net_od' ? 'selected' : ''}>扣空白净 OD450</option>
          <option value="fold_0h" ${s.metric === 'fold_0h' ? 'selected' : ''}>相对基线增殖倍数</option>
          <option value="viability_pct" ${s.metric === 'viability_pct' ? 'selected' : ''}>相对对照组活力 %</option>
        </select>
      </div>
      <div class="cck8-metric-row">
        <label class="cck8-metric-label" for="cck8-chart-style-sel">图表样式</label>
        <select class="work-select" id="cck8-chart-style-sel" data-cck8-chart-style-sel="1">
          <option value="line" ${(s.chartStyle || 'line') === 'line' ? 'selected' : ''}>折线图（均值 ± SD 增殖曲线，推荐）</option>
          <option value="bar" ${s.chartStyle === 'bar' ? 'selected' : ''}>分组柱状图</option>
        </select>
      </div>` : (s.mode === 'ic50' && availTps.length > 1 ? `<div class="cck8-metric-row">
        <label class="cck8-metric-label" for="cck8-ic50-tp-sel">IC50 时间点</label>
        <select class="work-select" id="cck8-ic50-tp-sel" data-cck8-ic50-tp-sel="1">
          ${availTps.map(tp => `<option value="${esc(tp)}" ${(comp?.ic50Timepoint || s.ic50Timepoint) === tp ? 'selected' : ''}>${esc(tp)}（仅拟合此时间点）</option>`).join('')}
        </select>
      </div>` : '');

      const blockers = Array.isArray(comp?.blockingWarnings) ? comp.blockingWarnings : [];
      const blockerSet = new Set(blockers);
      const nonBlockers = (comp?.warnings || []).filter(w => !blockerSet.has(w));
      const blockingHtml = blockers.length
        ? `<div class="cck8-warn-box is-blocking" role="alert" data-cck8-blocking-warnings="1" style="border-color:rgba(220,38,38,0.55);background:rgba(220,38,38,0.09);color:#b91c1c">${blockers.map(w => `<div>⛔ ${esc(w)}</div>`).join('')}</div>` : '';
      const warningsHtml = blockingHtml + (nonBlockers.length
        ? `<div class="cck8-warn-box">${nonBlockers.slice(0, 5).map(w => `<div>⚠ ${esc(w)}</div>`).join('')}</div>` : '');

      let resultBody = '';
      if (comp?.groups?.length && (comp.ready || Object.values(comp.matrix || {}).some(m => Object.keys(m || {}).length))) {
        const tps = comp.timepoints || [];
        const rowsHtml = comp.groups.map(g => {
          const cells = tps.map(tp => {
            const cell = comp.matrix?.[g.id]?.[tp];
            if (!cell || cell.mean == null) {
              const reasonTip = cell?.invalidReason ? `无法计算 (${cell.invalidReason})` : '无数据';
              return `<td class="work-muted" title="${esc(reasonTip)}">—</td>`;
            }
            const dec = comp.unit === '%' ? 1 : 3;
            const sdDisp = cell.sd == null ? '± —' : `± ${fmtNum(cell.sd, dec)}`;
            const sdTip = cell.sd == null ? '— (n<2)' : fmtNum(cell.sd, 4);
            return `<td class="mono cck8-val-cell" title="n=${cell.n} · Mean=${fmtNum(cell.mean, 4)} ± SD=${sdTip}"><div class="cck8-mean">${fmtNum(cell.mean, dec)}</div><div class="cck8-sd">${sdDisp}</div></td>`;
          }).join('');
          return `<tr><th><span class="cck8-dot" style="background:${safeColor(g.color)}"></span>${esc(g.name)}</th>${cells}</tr>`;
        }).join('');

        let statsPill = '';
        if (s.mode==='ic50' && comp.ic50Fits?.length>1) {
          statsPill=comp.ic50Fits.map(f=>`<div class="cck8-stat-card"><strong>${esc(f.drug)} · ${esc(f.timepoint)} · SciPy 4PL</strong><span>${f.ok?'IC50 = '+fmtNum(f.ic50,3)+' '+esc(f.doseUnit)+' · R² = '+fmtNum(f.rSquared,4):esc(f.message)}</span></div>`).join('');
        } else if (s.mode === 'ic50' && comp.ic50Fit) {
          if (comp.ic50Fit.ok) {
            const extrap = comp.ic50Fit.extrapolated ? ' · ⚠ 外推' : '';
            statsPill = `<div class="cck8-stat-card"><strong>SciPy 4PL IC50 (${esc(comp.ic50Timepoint || '')})</strong><span class="mono">IC50 = ${fmtNum(comp.ic50Fit.ic50, 3)} · R² = ${fmtNum(comp.ic50Fit.rSquared, 4)} · Hill = ${fmtNum(comp.ic50Fit.hillSlope, 2)}${extrap}</span></div>`;
          } else {
            statsPill = `<div class="cck8-stat-card is-error" data-cck8-ic50-rejected="1" style="border-color:rgba(220,38,38,0.55);background:rgba(220,38,38,0.08);color:#b91c1c"><strong>4PL IC50 拟合未通过</strong><span>${esc(comp.ic50Fit.message || '响应平坦或参数不可识别')}</span></div>`;
          }
        } else if (comp.stats) {
          statsPill = `<div class="cck8-stat-card"><strong>${esc(comp.stats.method)}</strong><span class="mono">${fmtP(comp.stats.pValue)}</span></div>`;
        }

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

      const canSend = Boolean(comp?.ready && !blockers.length && comp.groups?.length && !ui.sending);
      const sendDisabledTitle = !canSend && blockers.length ? blockers[0] : '';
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
            <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="file" id="cck8-file-input" multiple accept=".xlsx,.xlsm,.csv,.tsv,.txt" hidden>
          </div>
        </div>
        ${sourceStrip}
        <div class="cck8-split">
          <section class="work-card cck8-plate-card">${mainVisual}</section>
          <aside class="work-card cck8-result-card">
            <div class="cck8-res-hd">
              <h3 class="work-title" style="margin:0;font-size:13.5px">权威计算结果</h3>
              <span class="work-muted" style="font-size:11px">${sources.length} 个数据源${s.duplicatesSkipped?` · 同内容已跳过 ${s.duplicatesSkipped} 次`: ''}</span>
            </div>
            ${metricSelector}
            ${curSheet?.plate96?`<div style="padding:6px 12px;font-size:12px"><label><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="cck8-independent" ${s.independentWells?'checked':''}> 确认各孔为独立样本</label>
              ${s.independentWells?'':`<details><summary>按样本汇总复孔 · 设置本板样本编号</summary>
              <label>每孔一个编号，同编号取均值。例 B1=S1 B2=S1 B3=S2
              <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" style="width:100%" id="cck8-samples" value="${esc(Object.entries(s.wellSamples?.[curSrc.sourceId]||{}).map(([k,v])=>k+'='+v).join(' '))}"></label></details>`}</div>`:''}
            ${warningsHtml}
            ${resultBody}
            <div class="cck8-res-ft">
              <div class="cck8-prov">引擎溯源：${esc(comp?.engineProvenance?.parser || 'openpyxl')} · ${esc(comp?.engineProvenance?.compute || 'NumPy + SciPy')}</div>
              <label class="cck8-prov">同批次 · 同内容自动判重
                <select id="cck8-send-policy" class="work-select"><option value="update">原位更新 · 手改保留副本</option><option value="skip">跳过重复</option><option value="snapshot">另存独立快照</option></select></label>
              <button type="button" class="btn btn-primary cck8-send-btn" id="btn-cck8-send-prism" data-cck8-send="1" title="${esc(sendDisabledTitle)}" ${canSend ? '' : 'disabled'}>${ui.sending ? '正在生成 Prism 图表…' : '一键生成 Prism 数据表与科研图 →'}</button>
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
        if(t.closest('[data-cck8-reload]'))return load();
        if(t.closest('[data-cck8-recover]'))return patch({resetAll:true},{skipUndo:true}).catch(()=>{});
        if(ui.locked)return;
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
          renderPreservingUi();
          return;
        }
        if (t.closest('[data-cck8-add-grp]')) { await addGroup(); return; }
        const preset = t.closest('[data-cck8-preset]');
        if (preset) { await applyQuickPreset(preset.dataset.cck8Preset); return; }
        if (t.closest('[data-cck8-reset-wells]')) { await patch({ resetWells: true }); return; }
        if (t.closest('[data-cck8-send]')) { await sendToPrism(document.getElementById('cck8-send-policy')?.value); return; }

        const colHd = t.closest('[data-cck8-paint-col]');
        if (colHd) {
          const beforeSnap = snapshotSession(ui.session);
          const col = Number(colHd.dataset.cck8PaintCol);
          applyWellsLocal(ROWS.map(r => `${r}${col}`), ui.brushId);
          await commitWells(beforeSnap);
          return;
        }
        const rowHd = t.closest('[data-cck8-paint-row]');
        if (rowHd) {
          const beforeSnap = snapshotSession(ui.session);
          const r = rowHd.dataset.cck8PaintRow;
          applyWellsLocal(COLS.map(c => `${r}${c}`), ui.brushId);
          await commitWells(beforeSnap);
          return;
        }
        const wellBtn = t.closest('[data-well]');
        if (wellBtn) {
          const wid = wellBtn.dataset.well;
          if (ui.justPaintedWell === wid) {
            ui.justPaintedWell = null;
            return;
          }
          const beforeSnap = snapshotSession(ui.session);
          applyWellsLocal([wid], ui.brushId);
          await commitWells(beforeSnap);
          return;
        }
      });

      stageEl.addEventListener('pointerdown', e => {
        const well = e.target?.closest?.('[data-well]');
        if (!well || !well.closest('#cck8-workspace')) return;
        if (typeof e.button === 'number' && e.button !== 0) return;
        e.preventDefault();
        ui.painting = true;
        ui.paintPointerId = e.pointerId ?? null;
        ui.paintValue = ui.brushId;
        ui.paintBeforeSnap = snapshotSession(ui.session);
        ui.paintDirty = true;
        ui.justPaintedWell = well.dataset.well;
        applyWellsLocal([well.dataset.well], ui.paintValue);
        const grp = (ui.session?.groups || []).find(g => g.id === ui.paintValue);
        const grpCol = grp ? safeColor(grp.color) : '';
        well.classList.toggle('is-assigned', Boolean(grp));
        well.style.background = grp ? `${grpCol}22` : '';
        well.style.borderColor = grp ? grpCol : '';
      });

      const handlePaintHover = e => {
        if (!ui.painting) return;
        if (ui.paintPointerId != null && e.pointerId != null && e.pointerId !== ui.paintPointerId) return;
        if (typeof e.buttons === 'number' && !(e.buttons & 1)) {
          stopPainting({ commit: true }).catch(() => {});
          return;
        }
        const well = e.target?.closest?.('[data-well]');
        if (!well || !well.closest('#cck8-workspace')) return;
        ui.paintDirty = true;
        applyWellsLocal([well.dataset.well], ui.paintValue);
        const grp = (ui.session?.groups || []).find(g => g.id === ui.paintValue);
        const grpCol = grp ? safeColor(grp.color) : '';
        well.classList.toggle('is-assigned', Boolean(grp));
        well.style.background = grp ? `${grpCol}22` : '';
        well.style.borderColor = grp ? grpCol : '';
      };
      stageEl.addEventListener('pointerover', handlePaintHover);
      stageEl.addEventListener('pointermove', handlePaintHover);

      if (typeof window !== 'undefined') {
        window.addEventListener('pointerup', async e => {
          if (!ui.painting) return;
          if (ui.paintPointerId != null && e.pointerId != null && e.pointerId !== ui.paintPointerId) return;
          await stopPainting({ commit: true });
        });
        window.addEventListener('pointercancel', async e => {
          if (!ui.painting) return;
          if (ui.paintPointerId != null && e.pointerId != null && e.pointerId !== ui.paintPointerId) return;
          await stopPainting({ commit: true });
        });
        window.addEventListener('blur', async () => {
          if (!ui.painting) return;
          await stopPainting({ commit: true });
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
        if (t.dataset.cck8Ic50TpSel) {
          await patch({ ic50Timepoint: t.value });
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
        if(t.id==='cck8-independent')return patch({independentWells:t.checked});
        if(t.id==='cck8-samples'){
          const samples={};
          for(const item of t.value.trim().split(/\s+/).filter(Boolean)){
            const match=item.match(/^([A-H](?:[1-9]|1[0-2]))=([^=]+)$/i);
            if(!match)return ctx.toast('请按 B1=S1 B2=S1 填写样本编号');
            samples[match[1].toUpperCase()]=match[2];
          }
          return patch({wellSamples:{...ui.session.wellSamples,[activeSource().sourceId]:samples}});
        }
        if(t.dataset.cck8Drug)return patch({groups:ui.session.groups.map(g=>g.id===t.dataset.cck8Drug?{...g,drug:t.value.trim()}:g)});
        if (t.dataset.cck8DoseGrp) {
          const gid = t.dataset.cck8DoseGrp;
          const v = Number(t.value);
          const groups = (ui.session?.groups || []).map(g => g.id === gid ? Object.assign({}, g, { dose: Number.isFinite(v) ? v : null }) : g);
          await patch({ groups });
        }
      });
    }

    return {
      load, flushDrafts,
      patch,
      renderHtml,
      bind,
      importViaNative,
      importFileObjects,
      handleDroppedData,
      sendToPrism,
      undo,
      redo,
      canUndo,
      canRedo,
      historyHint: () => ({ undo: ui.undoStack.length, redo: ui.redoStack.length }),
      getState: () => ({ session: ui.session, computed: ui.computed, locked:ui.locked }),
      reset: () => {
        ui.locked=false; failed=null;
        ui.session = null; ui.computed = null; ui.error = '';
        ui.undoStack = []; ui.redoStack = [];
        ui.painting = false; ui.paintPointerId = null; ui.paintBeforeSnap = null; ui.paintDirty = false;
      },
    };
  };
})();
