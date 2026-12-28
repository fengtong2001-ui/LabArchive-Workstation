'use strict';
window.createPrism = ({state,beginDrag,call,confirmWoundMigration,esc,$,render,showError,errorText=e=>e.message,configureStats,toast,onShellChange}) => {
  const TREE = {table:['数据表','tables'],analysis:['统计分析','analyses'],graph:['科研图表','graphs'],figure:['多图拼版','figures']};
  const KINDS = {column:'单因素列',contingency:'列联表',grouped:'分组重复',xy:'XY 曲线'};
  const KIND_BADGE = {grouped:'G',xy:'XY',contingency:'χ²'};
  const CHARTS = {bar_scatter:'柱状 + 散点',bar_only:'纯柱状图',scatter_mean:'散点 + 均值',box_whisker:'箱线图',violin:'小提琴图',before_after:'前后配对图',grouped_line:'分组折线图',grouped_bar_scatter:'分组柱 + 散点',contingency_bar:'列联柱状图',xy_line_fit:'XY 折线 + 拟合'};
  const PATTERNS = {none:'无图案',hatch_right:'右斜线 ╱',hatch_left:'左斜线 ╲',crosshatch:'交叉网 ╳',horizontal:'横线 ═',vertical:'竖线 ║',dots:'圆点 ⋯'};
  const FRAME_STYLES = {open_L:'经典 L 形（无外框）',closed_box:'封闭四边框',offset_xy:'分离 XY 轴',left_only:'仅左侧 Y 轴',none:'无坐标轴'};
  const TICK_DIRS = {out:'朝外',in:'朝内',both:'双向',none:'无刻度'};
  const FONT_FAMS = {
    'Arial':'Arial · 无衬线',
    'Helvetica':'Helvetica · 经典',
    'Times New Roman':'Times New Roman · 衬线',
    'Georgia':'Georgia · 衬线',
    'Courier New':'Courier New · 等宽',
    'PingFang SC':'苹方 · 中文无衬线',
    'Songti SC':'宋体 · 中文衬线',
    'Heiti SC':'黑体 · 中文演示',
    'Kaiti SC':'楷体 · 中文',
    'Arial, Songti SC':'Arial + 宋体',
    'Times New Roman, Songti SC':'Times + 宋体',
  };
  const LEGEND_POS_OPTS = {
    top_right:'右上（默认）',
    top:'顶部横排',
    bottom:'底部横排',
    right:'右侧居中',
    inside:'图内拖放',
  };
  const fontSelectHtml=(key,current,idOverride=null)=>{
    const cur=current==='Helvetica Neue'?'Helvetica':(FONT_FAMS[current]?current:'Arial');
    const idAttr=idOverride?`id="${esc(idOverride)}" data-pfield="${esc(key)}"`:bind(key);
    return `<select class="ps4-font-select" ${idAttr} style="font-family:${esc(cur)}">${Object.entries(FONT_FAMS).map(([v,l])=>`<option value="${esc(v)}" style="font-family:${esc(v)}" ${v===cur?'selected':''}>${esc(l)}</option>`).join('')}</select>`;
  };
  const legSelectHtml=(key,current,idOverride=null)=>{
    const cur=LEGEND_POS_OPTS[current]?current:'top_right';
    const idAttr=idOverride?`id="${esc(idOverride)}" data-pfield="${esc(key)}"`:bind(key);
    return `<select ${idAttr}>${Object.entries(LEGEND_POS_OPTS).map(([v,l])=>`<option value="${esc(v)}" ${v===cur?'selected':''}>${esc(l)}</option>`).join('')}</select>`;
  };
  let fitObserver=null,fitRaf=0,lastFitKey='';
  let gridObserver;
  function stopFitObserver(){
    gridObserver?.disconnect();gridObserver=null;closePrismPop(false);if(fitObserver){try{fitObserver.disconnect();}catch(_){}fitObserver=null;}if(fitRaf&&typeof cancelAnimationFrame==='function'){cancelAnimationFrame(fitRaf);fitRaf=0;}lastFitKey='';}
  function applyCanvasScale(scale){
    const vp=$('stage')?.querySelector?.('.prism-canvas-viewport');
    const canvas=vp?.querySelector?.('.prism-paper-canvas');
    const svg=canvas?.querySelector?.('svg');
    if(!vp||!canvas||!svg)return false;
    const vb=(svg.getAttribute?.('viewBox')||'').trim().split(/[\s,]+/).map(Number);
    if(vb.length!==4||!(vb[2]>0)||!(vb[3]>0))return false;
    const pcs=typeof getComputedStyle==='function'?getComputedStyle(canvas):null;
    const padL=parseFloat(pcs?.paddingLeft)||0,padR=parseFloat(pcs?.paddingRight)||0;
    const sw=Math.round(vb[2]*scale),sh=Math.round(vb[3]*scale);
    svg.style.width=sw+'px';svg.style.height=sh+'px';
    canvas.style.width=Math.round(sw+padL+padR)+'px';
    vp.classList?.toggle?.('is-zoomed',ui.zoomMode==='manual');
    const pct=$('p-zoom-pct');if(pct)pct.textContent=Math.round(scale*100)+'%';
    const fitBtn=$('p-zoom-fit');if(fitBtn?.classList)fitBtn.classList.toggle('is-active',ui.zoomMode==='fit');
    return true;
  }
  function applyAutoFit(){
    if(state.scene!=='data'||ui.group!=='graph')return;
    const vp=$('stage')?.querySelector?.('.prism-canvas-viewport');
    const canvas=vp?.querySelector?.('.prism-paper-canvas');
    const svg=canvas?.querySelector?.('svg');
    if(!vp||!canvas||!svg)return;
    if(ui.zoomMode==='manual'){
      lastFitKey='';
      applyCanvasScale(clampNum(ui.zoom||1,0.25,4.0));
      syncDirectOverlay();
      return;
    }
    const vb=(svg.getAttribute?.('viewBox')||'').trim().split(/[\s,]+/).map(Number);
    if(vb.length!==4||!(vb[2]>0)||!(vb[3]>0))return;
    const vcs=typeof getComputedStyle==='function'?getComputedStyle(vp):null;
    const vpPadX=(parseFloat(vcs?.paddingLeft)||22)+(parseFloat(vcs?.paddingRight)||22);
    const vpPadY=(parseFloat(vcs?.paddingTop)||18)+(parseFloat(vcs?.paddingBottom)||18);
    const pcs=typeof getComputedStyle==='function'?getComputedStyle(canvas):null;
    const cPadX=(parseFloat(pcs?.paddingLeft)||0)+(parseFloat(pcs?.paddingRight)||0);
    const cPadY=(parseFloat(pcs?.paddingTop)||0)+(parseFloat(pcs?.paddingBottom)||0);
    const availW=Math.max(120,(vp.clientWidth||720)-vpPadX-cPadX-8);
    const availH=Math.max(120,(vp.clientHeight||520)-vpPadY-cPadY-8);
    const ratio=clampNum(Math.min(availW/vb[2],availH/vb[3]),0.35,1.05);
    const fitKey=`${Math.round(availW)}x${Math.round(availH)}:${vb[2]}x${vb[3]}:${Math.round(ratio*200)}`;
    if(fitKey===lastFitKey&&svg.style.width&&svg.style.height&&$('p-zoom-fit')?.classList?.contains('is-active'))return;
    lastFitKey=fitKey;
    ui.fitScale=ratio;
    ui.zoom=ratio;
    applyCanvasScale(ratio);
    syncDirectOverlay();
  }
  function scheduleAutoFit(){
    if(fitRaf&&typeof cancelAnimationFrame==='function')cancelAnimationFrame(fitRaf);
    if(typeof requestAnimationFrame==='function'){
      fitRaf=requestAnimationFrame(()=>{fitRaf=0;applyAutoFit();applyCanvasEditHidden(ui.canvasEdit);});
    }else{
      applyAutoFit();
    }
  }
  function attachFitObserver(){
    stopFitObserver();
    if(ui.group!=='graph'||typeof ResizeObserver!=='function')return;
    const vp=$('stage')?.querySelector?.('.prism-canvas-viewport');
    if(!vp)return;
    fitObserver=new ResizeObserver(()=>{if(ui.zoomMode==='fit')scheduleAutoFit();});
    fitObserver.observe(vp);
  }
  const ACAD_SYMBOLS = ['α','β','γ','δ','μ','±','≤','≥','°'];
  const SCI_BW_PRESET = {
    palette:'sci_bw',
    chartType:'bar_only',
    controlWhiteBar:true,
    barFillOpacity:1.0,
    barBorderColor:'#000000',
    barStrokeWidth:1.2,
    barBorderStyle:'solid',
    barWidthPct:60,
    barPattern:'none',
    axisLineColor:'#000000',
    axisColor:'#000000',
    titleColor:'#000000',
    axisLineWidth:2.5,
    tickLength:8,
    tickDirection:'out',
    tickBold:true,
    axisLabelBold:true,
    legendBold:false,
    fontFamily:'Times New Roman',
    titleVisible:false,
    tickFontSize:14,
    groupLabelFontSize:14.5,
    axisLabelFontSize:17,
    xAxis:{labelAngle:45},
    yAxis:{tickDecimals:'auto'},
    legendOn:true,
    legendPosition:'top_right',
    legendSwatchShape:'rect',
    errorBars:'sd',
    errorBarColor:'#000000',
    errorBarWidth:1.8,
    errorBarCapWidth:16,
    errorBarDirection:'up',
    sigLayout:'above_bar',
    bracketStyle:'stars',
    aspectPreset:'compact_sci',
    plotWidth:null,
    plotHeight:null,
    sigOffsetY:0.0,
    showGrid:false,
  };
  const STYLE_WAND_SKIP = new Set(['title','xLabel','yLabel','significanceVisibility','sigOverrides','groupOrder','hiddenGroups','groupDividers','seriesOverrides','plotStyles','chartType']);
  const TYPE_GLYPHS = {
    bar_scatter:'<rect x="3" y="8" width="5" height="8" fill="#fff" stroke="currentColor" stroke-width="1.2"/><rect x="10" y="4" width="5" height="12" fill="currentColor" opacity=".8"/><rect x="17" y="6" width="5" height="10" fill="currentColor" opacity=".45"/><circle cx="5.5" cy="6" r="1.2" fill="currentColor"/><circle cx="12.5" cy="2.5" r="1.2" fill="currentColor"/>',
    bar_only:'<rect x="3" y="8" width="5" height="8" fill="#fff" stroke="currentColor" stroke-width="1.2"/><rect x="10" y="4" width="5" height="12" fill="currentColor" opacity=".8"/><rect x="17" y="6" width="5" height="10" fill="currentColor" opacity=".45"/>',
    scatter_mean:'<line x1="3" y1="10" x2="9" y2="10" stroke="currentColor" stroke-width="1.5"/><circle cx="6" cy="7" r="1.5" fill="currentColor"/><circle cx="6" cy="13" r="1.5" fill="currentColor"/><line x1="14" y1="6" x2="20" y2="6" stroke="currentColor" stroke-width="1.5"/><circle cx="17" cy="4" r="1.5" fill="currentColor"/><circle cx="17" cy="9" r="1.5" fill="currentColor"/>',
    box_whisker:'<line x1="6" y1="3" x2="6" y2="15" stroke="currentColor" stroke-width="1.1"/><rect x="3" y="6" width="6" height="6" fill="#fff" stroke="currentColor" stroke-width="1.2"/><line x1="3" y1="9" x2="9" y2="9" stroke="currentColor" stroke-width="1.5"/><line x1="17" y1="2" x2="17" y2="14" stroke="currentColor" stroke-width="1.1"/><rect x="14" y="4" width="6" height="7" fill="currentColor" opacity=".35" stroke="currentColor" stroke-width="1.2"/>',
    violin:'<path d="M6,2 C9,5 10,8 6,16 C2,8 3,5 6,2 Z" fill="#fff" stroke="currentColor" stroke-width="1.2"/><path d="M17,2 C21,6 20,11 17,16 C14,11 13,6 17,2 Z" fill="currentColor" opacity=".35" stroke="currentColor" stroke-width="1.2"/>',
    before_after:'<line x1="6" y1="12" x2="18" y2="6" stroke="currentColor" stroke-width="1"/><line x1="6" y1="9" x2="18" y2="4" stroke="currentColor" stroke-width="1"/><circle cx="6" cy="12" r="2" fill="#fff" stroke="currentColor" stroke-width="1.1"/><circle cx="18" cy="6" r="2" fill="currentColor"/><circle cx="6" cy="9" r="2" fill="#fff" stroke="currentColor" stroke-width="1.1"/><circle cx="18" cy="4" r="2" fill="currentColor"/>',
    grouped_line:'<polyline points="2,14 9,10 16,6 22,3" fill="none" stroke="currentColor" stroke-width="1.4"/><polyline points="2,15 9,13 16,11 22,9" fill="none" stroke="currentColor" stroke-width="1.2" opacity=".55"/><circle cx="2" cy="14" r="1.4" fill="currentColor"/><circle cx="9" cy="10" r="1.4" fill="currentColor"/><circle cx="16" cy="6" r="1.4" fill="currentColor"/><circle cx="22" cy="3" r="1.4" fill="currentColor"/>',
    grouped_bar_scatter:'<rect x="2" y="9" width="3.5" height="7" fill="#fff" stroke="currentColor" stroke-width="1"/><rect x="6" y="5" width="3.5" height="11" fill="currentColor" opacity=".8"/><rect x="13" y="7" width="3.5" height="9" fill="#fff" stroke="currentColor" stroke-width="1"/><rect x="17" y="3" width="3.5" height="13" fill="currentColor" opacity=".8"/>',
    contingency_bar:'<rect x="3" y="9" width="6" height="7" fill="#fff" stroke="currentColor" stroke-width="1.1"/><rect x="3" y="3" width="6" height="6" fill="currentColor" opacity=".85"/><rect x="14" y="6" width="6" height="10" fill="#fff" stroke="currentColor" stroke-width="1.1"/><rect x="14" y="3" width="6" height="3" fill="currentColor" opacity=".85"/>',
    xy_line_fit:'<polyline points="2,14 8,10 14,7 22,3" fill="none" stroke="currentColor" stroke-width="1.4"/><circle cx="2" cy="14" r="1.4" fill="currentColor"/><circle cx="8" cy="10" r="1.4" fill="currentColor"/><circle cx="14" cy="7" r="1.4" fill="currentColor"/><circle cx="22" cy="3" r="1.4" fill="currentColor"/>',
  };
  function mergeStylePatch(base, patch){
    const out={...(base||{})};
    for(const [k,v] of Object.entries(patch||{})){
      if((k==='xAxis'||k==='yAxis'||k==='significanceVisibility')&&v&&typeof v==='object'&&!Array.isArray(v)){
        out[k]={...(out[k]||{}),...v};
      }else if((k==='seriesOverrides'||k==='plotStyles'||k==='sigOverrides')&&v&&typeof v==='object'&&!Array.isArray(v)){
        const cur={...(out[k]||{})};
        for(const [gk,ov] of Object.entries(v)){
          if(ov===null){cur[gk]=null;continue;}
          if(ov&&typeof ov==='object'){
            const gcur={...(cur[gk]||{})};
            for(const [ok,ovar] of Object.entries(ov)){
              gcur[ok]=ovar;
            }
            if(Object.keys(gcur).length)cur[gk]=gcur;else delete cur[gk];
          }
        }
        out[k]=cur;
      }else{
        out[k]=v;
      }
    }
    return out;
  }
  const isDarkPreviewTheme = st => st?.previewTheme === 'dark' || st?.previewTheme === 'dark_preview';
  const MODE_LABELS = {wb:'WB',wound:'划痕',transwell:'Transwell',if_ihc:'IF / IHC'};
  const METRIC_LABELS = {
    peakAUC:'WB 波峰定量',netIntDen:'WB 灰度积分',ratio:'WB 相对比值',
    normRatio:'WB 内参比值（目的/内参）',foldChange:'WB 相对表达量（对照组归 1）',
    healingRatePct:'划痕愈合率',woundArea:'划痕面积',areaUm2:'区域面积',areaPx:'区域面积',
    cellCount:'Transwell 细胞计数',netCount:'Transwell 细胞计数',positiveAreaPct:'阳性面积占比',
    meanIntensity:'平均荧光强度',mean:'灰度均值'
  };
  const METRIC_HINTS = {
    peakAUC:'2D 净积分光密度（与 ImageJ Net IntDen 同量级）',netIntDen:'单框扣背景积分密度',ratio:'相对比值',
    normRatio:'跨条带目的蛋白 ÷ 内参原始比值',foldChange:'跨条带目的/内参并按对照组归 1',
    healingRatePct:'划痕面积愈合百分比',cellCount:'视野净细胞计数',
    positiveAreaPct:'阳性阈值面积占比'
  };
  const METHOD_LABELS = {
    one_way_anova_fixed_samples:'单因素方差分析',one_way_anova:'单因素方差分析',
    welch_anova:'Welch 方差分析',shapiro_wilk:'Shapiro–Wilk 正态性（多组）',
    contingency_test:'卡方 / Fisher 精确检验',fisher:'Fisher 精确检验',chi2:'卡方检验',
    two_way_anova_balanced:'双因素方差分析',two_way_anova:'双因素方差分析',
    ttest_independent_two_sample:'独立双样本 t 检验',ttest_independent:'独立双样本 t 检验',
    ttest_welch:'Welch t 检验',ttest_paired:'配对 t 检验',
    mann_whitney:'Mann–Whitney U 检验',kruskal_wallis:'Kruskal–Wallis 检验',
    linear_regression:'线性回归',four_pl:'4PL 剂量曲线拟合',
    shapiro:'Shapiro–Wilk 正态性',levene:'Levene 方差齐性',bartlett:'Bartlett 方差齐性',
    pearson:'Pearson 相关',spearman:'Spearman 相关',wilcoxon:'Wilcoxon 符号秩',
    tukey:'Tukey 校正',dunnett:'Dunnett 校正',holm:'Holm 校正',
    bonferroni:'Bonferroni 校正',sidak:'Šídák 校正',holm_sidak:'Holm-Šídák 校正',
    fdr_bh:'FDR (BH) 校正',dunn:'Dunn 校正',none:'未校正',
    'dunn holm':'Dunn-Holm 校正','dunn bonferroni':'Dunn-Bonferroni 校正',
    'dunn · holm':'Dunn-Holm 校正','dunn · bonferroni':'Dunn-Bonferroni 校正',
    multiple_comparisons_holm:'ANOVA + Holm 多重比较',
    multiple_comparisons_bonferroni:'ANOVA + Bonferroni 多重比较',
    multiple_comparisons_tukey:'ANOVA + Tukey 多重比较',
    multiple_comparisons_dunnett:'ANOVA + Dunnett 多重比较'
  };
  const NUMERIC_COL_KEYS = new Set(['ss','df','ms','stat','pValue','effectSize','difference','rawPValue','adjustedPValue','n','excludedN','mean','sd','sem','median','ci95Low','ci95High','slope','intercept']);
  const HISTORY_ACTION_LABELS = {
    rename_row:'行标题修改',rename_table:'表格重命名',rename_group:'组名修改',
    rename_subcolumn:'子列重命名',rename_y_series:'系列重命名',rename:'重命名',
    'prism.table.edit':'表格编辑','prism.table.paste':'表格粘贴',
    'prism.table.exclude':'异常值排除/恢复','prism.table.structure':'表格结构修改',
    'prism.cleanup.apply':'批量清理','prism.table.create':'新建数据表','prism.table.import_image':'图像定量同步',
    'prism.analysis.run':'统计分析','prism.analysis.select_for_paper':'分析绑定',
    contingency_test:'列联表检验',welch_anova:'Welch 方差分析',shapiro_wilk:'正态性检验',
    'prism.graph.update_style':'图表样式','prism.graph.render':'科研图表',
    'prism.figure.create':'多图拼版','prism.figure.update':'拼版修改',
    add_rows:'新增行',insert_row:'插入行',remove_row:'删除行',
    add_group:'新增组',remove_group:'删除组',add_y_series:'新增系列',remove_y_series:'删除系列',
    add_subcolumn:'新增子列',remove_subcolumn:'删除子列',
    reorder_groups:'调整组顺序',reorder_subcolumns:'调整子列顺序',
    duplicate:'复制项目',duplicate_table:'复制数据表',duplicate_figure:'复制拼版',
    delete:'删除项目',delete_table:'删除数据表',delete_figure:'删除拼版',
    assign_slot:'拼版放置',clear_slot:'清空拼版槽',swap_slots:'交换拼版槽',set_preset:'拼版布局',
    update_meta:'拼版设置'
  };
  const humanHistoryAction=raw=>{
    const s=String(raw||'').trim();
    if(!s)return '上一步操作';
    if(HISTORY_ACTION_LABELS[s])return HISTORY_ACTION_LABELS[s];
    if(/[\u4e00-\u9fa5]/.test(s))return s;
    return s;
  };
  const CTRL_NAME_RE=/^(对照组|control|ctrl|vehicle|wt|nc|mock|sham)$/i;
  function currentPalette(st){
    if(st.palette==='local'&&Array.isArray(st.localColors)&&st.localColors.length&&st.localColors.every(c=>/^#[0-9a-f]{6}$/i.test(c)))return {label:'本图自定义',colors:st.localColors};
    const pals=w?.capabilities?.palettes||{};
    return pals[st.palette]||pals.nature||{label:'Nature',colors:['#2B4C7E']};
  }
  function paletteSequence(type,pal){
    if(type.includes('bar'))return pal.colors;
    if(type==='box_whisker'||type==='violin')return pal.distributionColors||pal.colors;
    return pal.lineColors||pal.colors;
  }
  function quickColors(st){
    return [...new Set([...paletteSequence(st.chartType,currentPalette(st)),'#FFFFFF','#000000'])];
  }
  function paletteName(type,key,pal){
    if(key==='okabe_ito')return 'Okabe-Ito · 色盲友好';
    if(type.includes('bar'))return pal.label;
    return ({journal_bw_print:'黑白印刷',journal_control_white:'经典配色',sci_bw:'SCI 黑白发表'})[key]||pal.label;
  }
  function palettePreview(type,pal,summary=false){
    const colors=paletteSequence(type,pal);
    if(type.includes('bar')){
      return '<span class="prism-swatch-strip">'+colors.slice(0,6).map((c,i)=>
        `<i class="prism-swatch-dot ${pal.patterns?.[i]&&pal.patterns[i]!=='none'?'p59-hatch':''}" style="background-color:${c}"></i>`).join('')+'</span>';
    }
    const dist=type==='box_whisker'||type==='violin',print=!!pal.lineColors;
    const dash=['','5 3','7 3 2 3','2 2.5'];
    const symbols=['<circle r="3.1"/>','<rect x="-3" y="-3" width="6" height="6"/>',
      '<path d="M0 -4L3.6 3H-3.6Z"/>','<path d="M0 -4L3.4 0 0 4 -3.4 0Z"/>'];
    const samples=Array.from({length:4},(_,i)=>{
      const c=colors[i%colors.length],ink=c==='#FFFFFF'?'#172033':c;
      const x=i*28+14;
      if(dist){
        const body=type==='violin'?'<path d="M0 -9C-1 -6 -11 1 -6 6Q0 11 6 6C11 1 1 -6 0 -9Z"/>':
          '<path d="M0 -9V-5M0 5V9M-4 -9H4M-4 9H4"/><rect x="-7" y="-5" width="14" height="10"/><path d="M-7 0H7"/>';
        return `<g transform="translate(${x} 11)" fill="${c}" fill-opacity="${print?1:.36}" stroke="${print?'#000':outlineColor(c)}" stroke-width="1.4">${body}</g>`;
      }
      const y=type==='before_after'?(i%2?6:15):11;
      const d=type==='before_after'?(i===3?'':`M0 0l28 ${i%2?9:-9}`):'M-12 0H12';
      const path=d?`<path d="${d}" fill="none" stroke-width="1.8" ${print&&i?`stroke-dasharray="${dash[i]}"`:''}/>`:'';
      return `<g transform="translate(${x} ${y})" fill="${print&&i%2?'white':ink}" stroke="${ink}" stroke-width="1.4">${path}${summary?'<path d="M0 -8V8M-4 -8H4M-4 8H4" fill="none"/>':symbols[i]}</g>`;
    });
    return `<svg class="p59-sample" data-preview="${type}" viewBox="0 0 112 22" aria-hidden="true">${samples.join('')}</svg>`;
  }
  function outlineColor(c){
    return '#'+[1,3,5].map(i=>Math.round(parseInt(c.slice(i,i+2),16)*.73).toString(16).padStart(2,'0')).join('').toUpperCase();
  }
  function resolveSeriesColors(st,palIdx,groupKey,groupName,isFirstOrig){
    const pal=currentPalette(st);
    const pColors=paletteSequence(st.chartType||"bar_scatter",pal);
    const ov=st?.seriesOverrides?.[groupKey]||{};
    const chartType=st?.chartType||'bar_scatter';
    const isBarLike=chartType.includes('bar')||chartType==='box_whisker'||chartType==='violin';
    const groupedMode=chartType==='grouped_bar_scatter'||chartType==='contingency_bar';
    const isCtrl=chartType.startsWith('bar_')&&(st?.controlWhiteBar!==false)&&!groupedMode&&(isFirstOrig||CTRL_NAME_RE.test(String(groupName||'').trim()));
    let baseFill=isCtrl?'#FFFFFF':pColors[palIdx%pColors.length];
    if(!isBarLike&&String(baseFill).toUpperCase()==='#FFFFFF')baseFill='#172033';
    const fillColor=String(ov.fillColor||baseFill).toUpperCase();
    const rawBc=ov.borderColor??st?.barBorderColor??'#172033';
    let borderColor=rawBc==='match_fill'?fillColor:rawBc;
    if(String(borderColor).toUpperCase()==='#FFFFFF'&&fillColor==='#FFFFFF'&&!('borderColor' in ov))borderColor='#172033';
    const rawPfc='pointFillColor' in ov?ov.pointFillColor:st?.pointFillColor;
    let pointFillColor;
    if(rawPfc==null){
      pointFillColor=isBarLike?(fillColor==='#FFFFFF'?'#172033':fillColor):fillColor;
    }else if(rawPfc==='match_bar'){
      pointFillColor=fillColor==='#FFFFFF'?'#172033':fillColor;
    }else{
      pointFillColor=rawPfc;
    }
    const rawLc=ov.lineColor??ov.borderColor??fillColor;
    const lineColor=rawLc==='match_fill'?fillColor:(String(rawLc).toUpperCase()==='#FFFFFF'?'#172033':rawLc);
    if(!chartType.includes('bar')){
      const dist=chartType==='box_whisker'||chartType==='violin';
      if(dist&&!ov.borderColor)borderColor=pal.lineColors?'#000000':outlineColor(fillColor);
      if(chartType==='grouped_line'&&!rawPfc)pointFillColor=lineColor;
      if(dist&&pal.lineColors&&!rawPfc)pointFillColor=pal.distributionColors.indexOf(fillColor)>=3?'#FFFFFF':'#000000';
    }
    return {fillColor,borderColor,pointFillColor,lineColor,isCtrl,palColors:pColors};
  }
  const METHODS = {
    shapiro:['Shapiro–Wilk 正态性','column'],levene:['Levene 方差齐性','column'],bartlett:['Bartlett 方差齐性','column'],
    pearson:['Pearson 相关','column xy'],spearman:['Spearman 相关','column xy'],wilcoxon:['Wilcoxon 符号秩','column grouped xy'],
    ttest_independent:['独立 t · 等方差','column'],ttest_welch:['Welch t','column'],
    ttest_paired:['配对 t','column grouped xy'],mann_whitney:['Mann–Whitney U','column'],
    shapiro_wilk:['Shapiro–Wilk 正态性（多组）','column'],
    one_way_anova:['单因素方差分析','column'],
    welch_anova:['Welch 方差分析','column'],
    ...Object.fromEntries(['Holm','Bonferroni','Tukey','Dunnett'].map(x=>['multiple_comparisons_'+x.toLowerCase(),['方差分析 + '+x,'column']])),
    kruskal_wallis:['Kruskal–Wallis + Dunn','column'],two_way_anova:['双因素方差分析','grouped'],
    contingency_test:['卡方 / Fisher 精确检验','contingency'],
    linear_regression:['线性回归','xy'],four_pl:['4PL 剂量曲线','xy']
  };
  const PRESETS = ['1x2','2x1','1x3','2x2','2x3'];
  const SCI_SWATCHES = [
    '#2B4C7E','#B84231','#0E7C6B','#D97706','#6D3FA8','#1E3A5F','#7C2D12','#14532D','#4C1D95',
    '#E64B35','#4DBBD5','#00A087','#3C5488','#F39B7F','#8491B4','#91D1C2','#DC0000','#7E6148',
    '#0072B2','#D55E00','#009E73','#CC79A7','#E69F00','#56B4E9','#F0E442','#3B82F6','#10B981',
    '#111827','#334155','#64748B','#94A3B8','#CBD5E1','#E2E8F0','#475569','#BE185D','#0F766E'
  ];
  let w,ui,epoch=0,queue=Promise.resolve(),drag=null,cpDrag=null,gridDrag=null,colDrag=null,fillDrag=null,directDrag=null,legendDrag=null,barCtxTarget=null,sigCtxTarget=null,popTriggerId=null,suppressFocusEdit=false,liveTimer=null,livePatch={},liveExtra={},liveGraphId=null,figTimer=null,figLiveId=null,figLiveTitle=null;
  const clampNum=(v,lo,hi)=>Math.max(lo,Math.min(hi,Number(v)||0));
  function computeCanvasEditPos(rect,role,vw=1360,vh=900){
    const r=rect||{left:vw/2-80,top:vh/3,width:160,height:24};
    const pad=16,maxW=Math.max(220,Math.min(560,vw-pad*2));
    const isY=role==='y-axis-title';
    const isCompact=role==='group-label'||role==='y-tick-max';
    const baseW=isY?Math.max(240,Math.min(340,maxW)):(isCompact?Math.max((Number(r.width)||0)+28,88):Math.max((Number(r.width)||0)+64,240));
    const width=Math.round(clampNum(baseW,isCompact?76:220,maxW));
    const centerX=(Number(r.left)||0)+(Number(r.width)||0)/2;
    const centerY=(Number(r.top)||0)+(Number(r.height)||0)/2;
    const left=Math.round(clampNum(centerX-width/2,pad,Math.max(pad,vw-width-pad)));
    const top=Math.round(clampNum(isY?centerY-18:(Number(r.top)||0)-4,8,Math.max(8,vh-44)));
    return {left,top,width};
  }
  function findCanvasEditNode(ce){
    if(!ce)return null;
    const svg=$('stage')?.querySelector?.('.prism-paper-canvas svg');
    if(!svg)return null;
    if(ce.role==='group-label'&&ce.groupId){
      return svg.querySelector?.(`[data-role="group-label"][data-group-id="${ce.groupId}"]`)||null;
    }
    return svg.querySelector?.(`[data-role="${ce.role}"]`)||null;
  }
  function restoreCanvasEditNode(ce){
    try{
      if(ce?.hiddenNode?.style)ce.hiddenNode.style.visibility='';
      const n=findCanvasEditNode(ce);
      if(n?.style)n.style.visibility='';
    }catch(_){}
  }
  function applyCanvasEditHidden(ce){
    if(!ce)return;
    const n=findCanvasEditNode(ce);
    if(n?.style){n.style.visibility='hidden';ce.hiddenNode=n;}
  }
  function computeSvgTextStyle(node,role){
    try{
      const cs=typeof getComputedStyle==='function'&&node?getComputedStyle(node):null;
      const svg=node?.closest?.('svg');
      const vb=(svg?.getAttribute?.('viewBox')||'').trim().split(/\s+/).map(Number);
      const sr=svg?.getBoundingClientRect?.();
      const scale=(vb.length===4&&vb[2]>0&&sr?.width>0)?(sr.width/vb[2]):1;
      const rawFs=Number(node?.getAttribute?.('font-size')||parseFloat(cs?.fontSize)||14);
      const fontSize=Math.max(11,Math.min(34,Math.round(rawFs*scale*10)/10));
      const fontFamily=cs?.fontFamily||'Helvetica, Arial, sans-serif';
      const fontWeight=node?.getAttribute?.('font-weight')||cs?.fontWeight||'600';
      const fill=cs?.fill||node?.getAttribute?.('fill')||'';
      const color=fill&&fill!=='none'&&fill!=='transparent'?fill:'var(--ink)';
      const align=role==='y-tick-max'?'right':'center';
      return {fontFamily,fontSize,fontWeight,color,align};
    }catch(_){
      return {fontFamily:'Helvetica, Arial, sans-serif',fontSize:14,fontWeight:'600',color:'var(--ink)',align:'center'};
    }
  }
  function openCanvasEditorForNode(roleNode){
    if(!roleNode||ui.group!=='graph'||!selected())return false;
    const role=roleNode.dataset?.role;
    const obj=selected();
    let fieldName='',origValue='',extra={};
    if(role==='chart-title'){fieldName='title';origValue=obj.style.title||'';}
    else if(role==='x-axis-title'){fieldName='xLabel';origValue=obj.style.xLabel||'';}
    else if(role==='y-axis-title'){fieldName='yLabel';origValue=obj.style.yLabel||'';}
    else if(role==='group-label'){
      fieldName='groupLabel';origValue=roleNode.textContent||'';
      extra={groupId:roleNode.dataset.groupId||'',groupIndex:Number(roleNode.dataset.groupIndex||0)};
    }else if(role==='y-tick-max'){
      fieldName='yMax';
      const curAxis=obj.style?.yAxis||{};
      origValue=curAxis.mode==='manual'&&curAxis.max!=null?String(curAxis.max):String((roleNode.textContent||'').trim());
    }else return false;
    if(ui.canvasEdit)restoreCanvasEditNode(ui.canvasEdit);
    const vw=typeof window!=='undefined'&&window.innerWidth>0?window.innerWidth:1360;
    const vh=typeof window!=='undefined'&&window.innerHeight>0?window.innerHeight:900;
    const rect=roleNode.getBoundingClientRect?.()||{left:vw/2-80,top:vh/3,width:160,height:24};
    const typ=computeSvgTextStyle(roleNode,role);
    const basePos=computeCanvasEditPos(rect,role,vw,vh);
    const needW=role==='y-axis-title'?basePos.width:Math.round(clampNum(Math.max(basePos.width,String(origValue||'').length*typ.fontSize*0.86+36),basePos.width,Math.min(640,vw-32)));
    const pos={...basePos,width:needW,left:Math.round(clampNum((rect.left+rect.width/2)-needW/2,16,Math.max(16,vw-needW-16)))};
    if(roleNode.style)roleNode.style.visibility='hidden';
    ui.canvasEdit={role,field:fieldName,value:origValue,origValue,pos,typ,hiddenNode:roleNode,...extra};
    syncCanvasEditorPortal();
    const ce=$('p-canvas-edit');
    if(ce){suppressFocusEdit=true;try{ce.focus();ce.select?.();}finally{suppressFocusEdit=false;}}
    return true;
  }
  function removeCanvasEditorPortal(){
    const host=typeof document!=='undefined'?document.getElementById?.('p-canvas-edit-host'):null;
    if(host){host.innerHTML='';host.remove?.();}
    const ab=typeof document!=='undefined'?document.getElementById?.('p-acad-bar'):null;
    ab?.remove?.();
  }
  function syncCanvasEditorPortal(){
    const ce=ui?.canvasEdit;
    if(!ce)return removeCanvasEditorPortal();
    if(state.scene!=='data'||ui.group!=='graph'||!selected()){
      restoreCanvasEditNode(ce);
      ui.canvasEdit=null;
      removeCanvasEditorPortal();
      return;
    }
    applyCanvasEditHidden(ce);
    if(typeof document==='undefined'||!document.body?.appendChild||!document.createElement)return;
    let host=document.getElementById?.('p-canvas-edit-host');
    if(!host){
      host=document.createElement('div');
      host.id='p-canvas-edit-host';
      host.className='prism-canvas-edit-host';
      document.body.appendChild(host);
    }else if(!host.parentNode&&!host.parent){
      document.body.appendChild(host);
    }
    const p=ce.pos||computeCanvasEditPos(null,ce.role);
    const t=ce.typ||{fontFamily:'Helvetica, Arial, sans-serif',fontSize:14,fontWeight:'600',color:'var(--ink)',align:'center'};
    const css=`left:${p.left}px;top:${p.top}px;width:${p.width}px;font-family:${t.fontFamily.replace(/"/g,"'")};font-size:${t.fontSize}px;font-weight:${t.fontWeight};color:${t.color};text-align:${t.align}`;
    host.innerHTML=`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-canvas-inline-edit" id="p-canvas-edit" data-pcanvasedit="${esc(ce.field)}" value="${esc(ce.value)}" style="${esc(css)}" aria-label="编辑图表文字">`;
    if(ce.field!=='yMax'){
      const vw=typeof window!=='undefined'&&window.innerWidth>0?window.innerWidth:1360;
      const barTop=Math.max(8,p.top-34);
      const barLeft=Math.round(clampNum(p.left,8,Math.max(8,vw-320)));
      const symBtns=ACAD_SYMBOLS.map(s=>`<button type="button" class="ps4-acad-btn" data-pacad="ins:${esc(s)}" title="插入 ${esc(s)}">${esc(s)}</button>`).join('');
      const canBold=['title','xLabel','yLabel'].includes(ce.field);
      const isBold=ce.field==='title'?selected().style.titleBold!==false:selected().style.axisLabelBold!==false;
      const barHtml=`<div class="ps4-acad-bar" id="p-acad-bar" style="left:${barLeft}px;top:${barTop}px">
        ${canBold?`<button type="button" class="ps4-acad-btn ${isBold?'is-on':''}" data-pacad="bold" title="加粗"><strong>B</strong></button><span class="ps4-acad-sep"></span>`:''}
        <button type="button" class="ps4-acad-btn" data-pacad="sup" title="上标 ^{}">X²</button>
        <button type="button" class="ps4-acad-btn" data-pacad="sub" title="下标 _{}">X₂</button>
        <span class="ps4-acad-sep"></span>${symBtns}</div>`;
      host.innerHTML+=barHtml;
    }
  }
  function insertAcadToken(kind,sym=''){
    const inp=$('p-canvas-edit');
    if(!inp||!ui?.canvasEdit)return;
    if(kind==='bold'){
      const field=ui.canvasEdit.field==='title'?'titleBold':'axisLabelBold';
      const next=selected()?.style?.[field]===false;
      if(selected()){selected().style[field]=next;}
      inp.style.fontWeight=next?'700':'400';
      scheduleGraphSync(ui.id,{[field]:next});
      return;
    }
    const v=String(inp.value??'');
    const s=Number.isInteger(inp.selectionStart)?inp.selectionStart:v.length;
    const e=Number.isInteger(inp.selectionEnd)?inp.selectionEnd:v.length;
    const sel=v.slice(s,e);
    let ins=sym,caret=s+sym.length;
    if(kind==='sup'){ins=`^{${sel||'2'}}`;caret=s+2+(sel?sel.length+1:1);}
    else if(kind==='sub'){ins=`_{${sel||'1'}}`;caret=s+2+(sel?sel.length+1:1);}
    inp.value=v.slice(0,s)+ins+v.slice(e);
    ui.canvasEdit.value=inp.value;
    try{inp.focus();inp.setSelectionRange?.(sel?s+ins.length:caret,sel?s+ins.length:caret);}catch(_){}
  }
  function _wideCanvasEditPos(rect,role,origValue,typ,vw,vh){
    const basePos=computeCanvasEditPos(rect,role,vw,vh);
    if(role==='y-axis-title')return basePos;
    const fs=typ?.fontSize||14;
    const needW=Math.round(clampNum(Math.max(basePos.width,String(origValue||'').length*fs*0.92+44),basePos.width,Math.min(680,vw-32)));
    return {...basePos,width:needW,left:Math.round(clampNum(((rect?.left||0)+(rect?.width||0)/2)-needW/2,16,Math.max(16,vw-needW-16)))};
  }
  function repositionCanvasEditor(){
    const ce=ui?.canvasEdit;
    if(!ce)return;
    const el=$('p-canvas-edit');
    const node=findCanvasEditNode(ce)||ce.hiddenNode;
    if(!el||!node?.getBoundingClientRect)return;
    const vw=typeof window!=='undefined'&&window.innerWidth>0?window.innerWidth:1360;
    const vh=typeof window!=='undefined'&&window.innerHeight>0?window.innerHeight:900;
    const pos=_wideCanvasEditPos(node.getBoundingClientRect(),ce.role,el.value??ce.value,ce.typ,vw,vh);
    ce.pos=pos;
    el.style.left=pos.left+'px';el.style.top=pos.top+'px';el.style.width=pos.width+'px';
    const ab=$('p-acad-bar');
    if(ab){ab.style.left=Math.round(clampNum(pos.left,8,Math.max(8,vw-320)))+'px';ab.style.top=Math.max(8,pos.top-34)+'px';}
  }
  function closeCanvasEdit(commitChange,opts={}){
    const ce=ui?.canvasEdit;
    if(!ce)return;
    const liveEl=$('p-canvas-edit');
    const valNow=liveEl&&liveEl.value!==undefined?liveEl.value:ce.value;
    ui.canvasEdit=null;
    restoreCanvasEditNode(ce);
    removeCanvasEditorPortal();
    if(!commitChange)return;
    const obj=selected();
    if(ce.field==='groupLabel'){
      const clean=String(valNow||'').trim();
      if(!clean||clean===String(ce.origValue??'').trim())return;
      const t=table();
      if(!t||!ce.groupId)return;
      return enqueue(async()=>{
        await mutate('prism.table.structure',{tableId:t.tableId,op:'rename_group',payload:{id:ce.groupId,groupId:ce.groupId,name:clean}},true);
        const rr=await call('prism.graph.render',{graphId:ui.id});
        if(rr?.svg)ui.svg=rr.svg;
        render();
      });
    }
    if(ce.field==='yMax'){
      const raw=String(valNow??'').trim();
      if(raw===String(ce.origValue??'').trim())return;
      if(raw===''){
        return enqueue(()=>style({yAxis:{mode:'auto',min:null,max:null,step:null}}));
      }
      const nextMax=Number(raw);
      if(!Number.isFinite(nextMax)){toast('Y 轴上限需为数字，留空可恢复自动');return;}
      const curAx=obj?.style?.yAxis||{};
      if(curAx.mode==='manual'&&curAx.max!=null&&Number(curAx.max)===nextMax)return;
      let curMin=curAx.mode==='manual'&&curAx.min!=null?Number(curAx.min):0;
      if(curAx.mode!=='manual'){
        const svg=$('stage')?.querySelector?.('.prism-paper-canvas svg');
        const tickNums=Array.from(svg?.querySelectorAll?.('text[text-anchor="end"]')||[]).map(n=>Number((n.textContent||'').trim())).filter(Number.isFinite);
        if(tickNums.length)curMin=Math.min(...tickNums);
      }
      if(nextMax<=curMin){toast(`Y 轴上限需大于下限（${curMin}）`);return;}
      return enqueue(()=>style({yAxis:{mode:'manual',min:curMin,max:nextMax,step:null}}));
    }
    if(obj&&valNow!==ce.origValue){
      obj.style[ce.field]=valNow;
      return enqueue(()=>style({[ce.field]:valNow}));
    }
    if(!opts.silent)render();
  }
  const clamp01=v=>Math.max(0,Math.min(1,Number(v)||0));
  function hexToHsv(hex){
    const m=String(hex||'').trim().match(/^#?([0-9a-f]{6})$/i);
    const s=m?m[1]:'2B4C7E';
    const r=parseInt(s.slice(0,2),16)/255,g=parseInt(s.slice(2,4),16)/255,b=parseInt(s.slice(4,6),16)/255;
    const mx=Math.max(r,g,b),mn=Math.min(r,g,b),d=mx-mn;
    let h=0;
    if(d>1e-6){
      if(mx===r)h=((g-b)/d+(g<b?6:0))*60;
      else if(mx===g)h=((b-r)/d+2)*60;
      else h=((r-g)/d+4)*60;
    }
    return {h,s:mx>1e-6?d/mx:0,v:mx};
  }
  function hsvToHex(h,s,v){
    const hh=((Number(h)||0)%360+360)%360,ss=clamp01(s),vv=clamp01(v);
    const c=vv*ss,x=c*(1-Math.abs((hh/60)%2-1)),m=vv-c;
    const [r,g,b]=hh<60?[c,x,0]:hh<120?[x,c,0]:hh<180?[0,c,x]:hh<240?[0,x,c]:hh<300?[x,0,c]:[c,0,x];
    const h2=n=>Math.round((n+m)*255).toString(16).padStart(2,'0').toUpperCase();
    return `#${h2(r)}${h2(g)}${h2(b)}`;
  }
  function computePopoverPos(rect,popW=248,popH=304,vw=1360,vh=900){
    const r=rect||{left:200,top:200,right:230,bottom:224};
    let left=Math.round(r.left);
    let top=Math.round(r.bottom+6);
    if(top+popH>vh-12)top=Math.max(12,Math.round(r.top-popH-6));
    if(left+popW>vw-12)left=Math.max(12,Math.round(vw-popW-12));
    if(left<12)left=12;
    return {left,top};
  }
  function colorPopoverHtml(){
    const cp=ui.colorPicker;
    if(!cp||!ui.paletteDraft)return '';
    const hex=ui.paletteDraft.colors[cp.idx]||'#2B4C7E';
    const vw=typeof window!=='undefined'&&window.innerWidth>0?window.innerWidth:1360;
    const vh=typeof window!=='undefined'&&window.innerHeight>0?window.innerHeight:900;
    const {left,top}=computePopoverPos(cp.rect,248,304,vw,vh);
    const chips=[...new Set([...quickColors(selected().style),...SCI_SWATCHES])].slice(0,36).map(c=>`<button type="button" class="prism-cp-chip" data-pcmd="pickSwatch" data-arg="${c}" style="background:${c}" title="${c}" aria-label="选择 ${c}"></button>`).join('');
    const hPct=(cp.h/360*100).toFixed(2),sPct=(cp.s*100).toFixed(2),vPct=((1-cp.v)*100).toFixed(2);
    return `<div class="prism-color-popover" id="p-color-popover" data-cp-idx="${cp.idx}" style="left:${left}px;top:${top}px">
      <div class="prism-cp-grid">${chips}</div>
      <div class="prism-cp-sv" data-cp-sv="1" style="background:linear-gradient(to top,#000,transparent),linear-gradient(to right,#fff,hsl(${cp.h.toFixed(0)},100%,50%))">
        <span class="prism-cp-sv-thumb" style="left:${sPct}%;top:${vPct}%"></span>
      </div>
      <div class="prism-cp-hue" data-cp-hue="1"><span class="prism-cp-hue-thumb" style="left:${hPct}%"></span></div>
      <div class="prism-cp-ft">
        <span class="prism-cp-preview" id="p-cp-preview" style="background:${esc(hex)}"></span>
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-cp-hex" id="p-cp-hex" data-pfield="palHex:${cp.idx}" type="text" value="${esc(hex)}" maxlength="7" aria-label="十六进制色值">
        ${cp.quickBar?pbtn('pickApplyBar','应用','primary'):pbtn('pickClose','完成','secondary')}
      </div>
    </div>`;
  }
  function updateColorLiveDom(){
    const cp=ui.colorPicker;
    if(!cp||!ui.paletteDraft)return;
    const hex=hsvToHex(cp.h,cp.s,cp.v);
    ui.paletteDraft.colors[cp.idx]=hex;
    if(cp.quickBar&&!cp.plotProp){
      const svg=$('stage')?.querySelector?.('.prism-paper-canvas svg');
      const role=cp.targetRole||'fill';
      if(svg){
        const selStr=cp.groupId?`[data-${table()?.kind==='contingency'?'outcome':'group'}-id="${cp.groupId}"]`:`[data-palette-index="${cp.idx}"]`;
        if(role==='fill'){
          for(const b of svg.querySelectorAll?.(`rect[data-role="bar"]${selStr},rect[data-role="box"]${selStr},path[data-role="violin"]${selStr}`)||[]){
            b.setAttribute('fill',hex);
          }
        }else if(role==='border'){
          for(const b of svg.querySelectorAll?.(`rect[data-role="bar"]${selStr},rect[data-role="box"]${selStr},path[data-role="violin"]${selStr}`)||[]){
            b.setAttribute('stroke',hex);
          }
        }else if(role==='pointFill'){
          for(const pt of svg.querySelectorAll?.(`[data-role="point"]${cp.groupId?`[data-group-id="${cp.groupId}"]`:''}`)||[]){
            pt.setAttribute('fill',hex);
          }
        }else if(role==='pointBorder'){
          for(const pt of svg.querySelectorAll?.(`[data-role="point"]${cp.groupId?`[data-group-id="${cp.groupId}"]`:''}`)||[]){
            pt.setAttribute('stroke',hex);
          }
        }
      }
    }
    const pop=$('p-color-popover');
    if(pop){
      const sv=pop.querySelector?.('.prism-cp-sv'),svT=pop.querySelector?.('.prism-cp-sv-thumb');
      const hueT=pop.querySelector?.('.prism-cp-hue-thumb'),prev=$('p-cp-preview'),hexIn=$('p-cp-hex');
      if(sv)sv.style.background=`linear-gradient(to top,#000,transparent),linear-gradient(to right,#fff,hsl(${cp.h.toFixed(0)},100%,50%))`;
      if(svT){svT.style.left=`${(cp.s*100).toFixed(2)}%`;svT.style.top=`${((1-cp.v)*100).toFixed(2)}%`;}
      if(hueT)hueT.style.left=`${(cp.h/360*100).toFixed(2)}%`;
      if(prev)prev.style.background=hex;
      if(hexIn&&document.activeElement!==hexIn)hexIn.value=hex;
    }
    const sw=$('p-swatch-'+cp.idx);if(sw)sw.style.background=hex;
    const rowIn=document.querySelector?.(`[data-pfield="palHex:${cp.idx}"]:not(#p-cp-hex)`);
    if(rowIn&&document.activeElement!==rowIn)rowIn.value=hex;
  }
  let graphFlush, figureFlush, pendingSync = Promise.resolve(), syncError;
  const failedDrafts = new Map();
  async function flushDrafts(){
    const priorError=syncError;
    if(ui.canvasEdit) await closeCanvasEdit(true);
    const cell=document.activeElement;
    if(cell?.dataset?.pcell && cell.dataset.committed!==cell.value && state.scene==='data') await commit(cell);
    if(cell?.dataset?.prename && ui.renaming) cell.blur?.();
    if(priorError && failedDrafts.size){
      syncError=null;
      for(const [key,job] of failedDrafts) submitSync(key,job);
    }
    for(;;){
      const pending=queue;
      await pending;
      await flushExportStyle();
      if(pending===queue && !failedDrafts.size) break;
      if(failedDrafts.size)throw syncError||Error('表格编辑尚未保存');
    }
  }
  function reset() {
    epoch++; syncError=null;failedDrafts.clear();
    if(liveTimer){clearTimeout(liveTimer);liveTimer=null;}
    if(figTimer){clearTimeout(figTimer);figTimer=null;}
    if(ui?.canvasEdit)closeCanvasEdit(false,{silent:true});
    removeCanvasEditorPortal();
    livePatch={};liveExtra={};liveGraphId=null;figLiveId=null;figLiveTitle=null;
    w=null;
    stopFitObserver();
    ui={group:'table',id:null,table:null,row:1,col:0,sel:{anchor:{r:1,c:0},focus:{r:1,c:0},editing:false},internalClipboard:'',
        css:{},widths:{},mode:null,modal:null,zoom:0,zoomMode:'fit',fitScale:1,width:85,svgWidthPx:640,printWidthMm:85,dpi:300,lastExport:null,colorPicker:null,
        inspectorTarget:'chart',inspectorTab:'overview',selectedGroupId:null,selectedGroupName:'',seriesScope:'single',groupFoldOpen:false,
        inspAutoCollapsed:false,assumpExpanded:false,sigFilter:'all',
        styleClipboard:null,wandTargets:[],treeQuery:'',confirmDelete:null,
        methodsReport:null,methodsLang:'en',tplNameDraft:'',
        legacy:false,legacyOpen:false,outlierOpen:false,ctx:null,renaming:null,syncSelected:null,
        syncTab:'metric',pairTargets:[],pairInternal:'',pairNormMode:'fold_change_per_blot',pairCtrl:'',pairBlots:[],
        paletteDraft:null,canvasEdit:null,svg:'',thumbs:{},path:'',params:{},test:null,error:'',dark:false,
        grayscalePreview:false,refDraft:{axis:'y',value:'1.0',style:'dashed',color:'#64748B',label:''}};
  }
  reset();
  const active=()=>!!w&&!ui.legacy;
  const get=(kind,id)=>w?.[TREE[kind][1]].find(x=>x[kind+'Id']===id);
  const selected=()=>get(ui.group,ui.id);
  const table=()=>get('table',ui.table)||w?.tables[0];
  const metricLabel=m=>METRIC_LABELS[m]||w?.imageSourceMeta?.metricLabels?.[m]||m;
  const methodLabel=code=>{
    if(!code)return '统计检验';
    const raw=String(code).trim();
    return METHOD_LABELS[raw]||METHOD_LABELS[raw.toLowerCase()]||METHODS[raw]?.[0]||raw||'统计检验';
  };
  const trimNum=s=>s.includes('.')?s.replace(/\.?0+$/,''):s;
  function fmtCell(v,unit=''){
    if(v==null||v==='')return '';
    if(typeof v==='boolean')return v?'true':'false';
    const n=Number(v);
    if(typeof v==='string'&&(!v.trim()||!Number.isFinite(n)))return v;
    if(!Number.isFinite(n))return String(v);
    if(n===0)return '0';
    const abs=Math.abs(n);
    if(abs<1e12&&Math.abs(n-Math.round(n))<1e-12)return String(Math.round(n));
    if(unit==='%')return trimNum(n.toFixed(2));
    if(abs>=1e9||abs<1e-3)return n.toExponential(2);
    if(abs>=100)return trimNum(n.toFixed(2));
    if(abs>=1)return trimNum(n.toFixed(3));
    return trimNum(String(Number(n.toPrecision(4))));
  }
  function fmtP(p){
    if(p==null||!Number.isFinite(Number(p)))return '—';
    const n=Number(p);
    return n<0.0001?'< 0.0001':n.toFixed(4);
  }
  function fmtStat(v,key='',rowLabel=''){
    if(v==null)return '—';
    if(typeof v!=='number'||!Number.isFinite(v))return String(v);
    if(/pValue/i.test(key)||rowLabel==='pValue')return fmtP(v);
    if(key==='df'){return Math.abs(v-Math.round(v))<1e-9?String(Math.round(v)):v.toFixed(2);}
    if(v!==0&&Math.abs(v)<0.001){
      return Math.abs(v)<1e-4?v.toExponential(2):trimNum(v.toPrecision(3));
    }
    if(['stat','effectSize','difference','F'].includes(key))return trimNum(v.toFixed(3));
    return fmtCell(v);
  }
  function humanSummaryRow(raw,groupNames=[]){
    const g1=groupNames[0]?`（${groupNames[0]}）`:'';
    const g2=groupNames[1]?`（${groupNames[1]}）`:'';
    const map={
      mean1:`组 1 均值${g1}`,mean2:`组 2 均值${g2}`,
      variance1:`组 1 方差${g1}`,variance2:`组 2 方差${g2}`,
      sd1:`组 1 标准差${g1}`,sd2:`组 2 标准差${g2}`,
      n1:`组 1 样本数${g1}`,n2:`组 2 样本数${g2}`,
      difference:'组间均值差（Δ）',t:'t 统计量',df:'自由度（df）',
      pValue:'P 值',ciLow:'95% 置信区间下限',ciHigh:'95% 置信区间上限',
      tCritical:'临界 t 值',f:'F 统计量',F:'F 统计量',
      h:'H 统计量',H:'H 统计量',u:'U 统计量',U:'U 统计量',
      w:'W 统计量',W:'W 统计量',r:'相关系数',rho:'相关系数',
      r2:'决定系数（R²）',rSquared:'决定系数（R²）',slope:'斜率',intercept:'截距',
      Between:'组间（Between）',Within:'组内（Within）',Total:'总计（Total）',
      A:'因素 A（组别）',B:'因素 B（行 / 时间点）',AB:'交互作用（A×B）',Error:'误差（Error）',
      U2:'U₂ 统计量',hodgesLehmann:'Hodges–Lehmann 中位差',tieCorrection:'结修正系数',
      chi2:'卡方统计量（χ²）',chi2PValue:'卡方 P 值',pearsonChi2:'Pearson χ²',pearsonPValue:'Pearson P 值',
      fisherPValue:'Fisher 精确 P 值',minExpected:'最小期望频数',oddsRatio:'比值比（OR）',
      ci95Low:'OR 95% 下限',ci95High:'OR 95% 上限',cramerV:"Cramér's V",yates:'Yates 校正',
      completePairs:'完整配对数',skippedPairs:'已跳过不完整对',method:'检验方法',
      dfBetween:'组间自由度 (df₁)',dfWithin:'组内自由度 (df₂)',k:'组数 (k)',N:'总样本数 (N)',
    };
    return map[raw]||raw;
  }
  function clampRC(t,r,c){
    return {r:Math.max(1,Math.min(t?.rowCount||1,Math.round(Number(r)||1))),c:Math.max(0,Math.min((t?.columns?.length||1)-1,Math.round(Number(c)||0)))};
  }
  function selRange(t=table()){
    if(!t)return {rMin:1,rMax:1,cMin:0,cMax:0,multi:false};
    const a=clampRC(t,ui.sel?.anchor?.r??ui.row,ui.sel?.anchor?.c??ui.col);
    const f=clampRC(t,ui.sel?.focus?.r??a.r,ui.sel?.focus?.c??a.c);
    const rMin=Math.min(a.r,f.r),rMax=Math.max(a.r,f.r),cMin=Math.min(a.c,f.c),cMax=Math.max(a.c,f.c);
    return {rMin,rMax,cMin,cMax,anchor:a,focus:f,multi:rMin!==rMax||cMin!==cMax};
  }
  function cellAt(t,r,c){
    const col=t?.columns?.[c];
    return col?t.layout.cells[col[0]]?.[r]:undefined;
  }
  function selectionToTsv(t,range=selRange(t)){
    if(!t)return '';
    const rows=[];
    for(let r=range.rMin;r<=range.rMax;r++){
      const line=[];
      for(let c=range.cMin;c<=range.cMax;c++){
        const cell=cellAt(t,r,c);
        line.push(cell?.value==null?'':String(cell.value));
      }
      rows.push(line.join('\t'));
    }
    return rows.join('\n');
  }
  function parseTabular(text){
    const norm=String(text??'').replace(/\r\n/g,'\n').replace(/\r/g,'\n').replace(/\n$/,'');
    if(!norm)return [];
    const sep=norm.includes('\t')?'\t':',';
    return norm.split('\n').map(line=>line.split(sep).map(v=>v.trim()));
  }
  function computeFillEdits(t,src,target){
    const edits=[];
    const cleanNum=n=>Number.isFinite(n)?Number(n.toPrecision(12)):n;
    const buildSeq=(vals,count)=>{
      const k=vals.length;
      if(!k)return Array(count).fill('');
      const nums=vals.map(v=>v!==''&&v!=null&&Number.isFinite(Number(v))?Number(v):NaN);
      if(k>=2&&nums.every(Number.isFinite)){
        const step=(nums[k-1]-nums[0])/(k-1);
        const linear=nums.every((v,i)=>Math.abs(v-(nums[0]+step*i))<=Math.max(1e-9,Math.abs(step)*1e-6));
        if(linear)return Array.from({length:count},(_,i)=>cleanNum(nums[k-1]+step*(i+1)));
      }
      return Array.from({length:count},(_,i)=>vals[i%k]);
    };
    if(target.rMax>src.rMax||target.rMin<src.rMin){
      const down=target.rMax>src.rMax;
      const startR=down?src.rMax+1:target.rMin,endR=down?target.rMax:src.rMin-1,len=endR-startR+1;
      for(let c=src.cMin;c<=src.cMax;c++){
        const cid=t.columns[c][0],vals=[];
        for(let r=src.rMin;r<=src.rMax;r++)vals.push(cellAt(t,r,c)?.value??'');
        const seq=buildSeq(down?vals:[...vals].reverse(),len);
        const ordered=down?seq:[...seq].reverse();
        for(let i=0;i<len;i++)edits.push({row:startR+i,columnId:cid,value:ordered[i]});
      }
    }else if(target.cMax>src.cMax||target.cMin<src.cMin){
      const right=target.cMax>src.cMax;
      const startC=right?src.cMax+1:target.cMin,endC=right?target.cMax:src.cMin-1,len=endC-startC+1;
      for(let r=src.rMin;r<=src.rMax;r++){
        const vals=[];
        for(let c=src.cMin;c<=src.cMax;c++)vals.push(cellAt(t,r,c)?.value??'');
        const seq=buildSeq(right?vals:[...vals].reverse(),len);
        const ordered=right?seq:[...seq].reverse();
        for(let i=0;i<len;i++)edits.push({row:r,columnId:t.columns[startC+i][0],value:ordered[i]});
      }
    }
    return edits;
  }
  let selectionJob;
  function selectionValues(t,range){
    const values=[];
    for(let r=range.rMin;r<=range.rMax;r++){
      for(let c=range.cMin;c<=range.cMax;c++){
        const cell=cellAt(t,r,c);
        if(cell&&!cell.excluded&&Number.isFinite(cell.value))values.push(cell.value);
      }
    }
    return values;
  }
  function computeSelectionStats(t,range=selRange(t)){
    return call('prism.selection_stats',{values:selectionValues(t,range)});
  }
  function selectionStatsHtml(t,range=selRange(t)){
    const values=selectionValues(t,range);
    if(values.length<2){selectionJob=null;return '';}
    const key=JSON.stringify([t.tableId,t.documentVersion,range,values]);
    if(selectionJob?.key!==key){
      const job=selectionJob={key};
      call('prism.selection_stats',{values}).then(st=>{
        if(job!==selectionJob)return;
        job.result=st;
        const wrap=$('p-sel-stats-wrap');
        if(wrap)wrap.innerHTML=selectionStatsHtml(t,range);
        onShellChange?.();
      }).catch(()=>{if(job===selectionJob)selectionJob=null;});
    }
    const st=selectionJob.result;
    if(!st)return '';
    if(st.count<2)return '';
    const unit=t?.source?.unit||'';
    const meanTxt=fmtCell(st.mean,unit),sumTxt=fmtCell(st.sum,unit);
    return `<span class="prism-sel-stats" id="p-sel-stats" title="精确均值：${esc(st.mean.toPrecision(12))} · 精确求和：${esc(st.sum.toPrecision(12))}">计数: ${st.count} · 均值: ${esc(meanTxt)} · 求和: ${esc(sumTxt)}</span>`;
  }
  function syncSelToLegacy(){
    const t=table();if(!t)return;
    const a=clampRC(t,ui.sel.anchor.r,ui.sel.anchor.c),f=clampRC(t,ui.sel.focus.r,ui.sel.focus.c);
    ui.sel.anchor=a;ui.sel.focus=f;ui.row=a.r;ui.col=a.c;
  }
  function paintSelectionClasses(){
    const t=table();if(!t||ui.group!=='table')return;
    syncSelToLegacy();
    const rg=selRange(t);
    const oldHandles=document.querySelectorAll?.('.prism-fill-handle')||[];
    for(const h of oldHandles)h.remove?.();
    for(const r of visibleRows(t)){
      for(let c=0;c<t.columns.length;c++){
        const td=$('pctd-'+r+':'+c),inp=$('pc-'+r+':'+c);
        const inRange=r>=rg.rMin&&r<=rg.rMax&&c>=rg.cMin&&c<=rg.cMax;
        const isActive=r===rg.anchor.r&&c===rg.anchor.c;
        const isEdit=isActive&&ui.sel.editing;
        if(td?.classList){
          td.classList.toggle('is-in-range',inRange);
          td.classList.toggle('is-selected',inRange);
          td.classList.toggle('sel-top',inRange&&r===rg.rMin);
          td.classList.toggle('sel-bottom',inRange&&r===rg.rMax);
          td.classList.toggle('sel-left',inRange&&c===rg.cMin);
          td.classList.toggle('sel-right',inRange&&c===rg.cMax);
          td.classList.toggle('is-active-cell',isActive&&rg.multi);
          td.classList.toggle('is-editing',isEdit);
        }
        if(inp)inp.readOnly=!isEdit;
      }
    }
    const brTd=$('pctd-'+rg.rMax+':'+rg.cMax);
    if(brTd?.appendChild&&document.createElement&&!ui.sel.editing){
      const fh=document.createElement('span');
      fh.className='prism-fill-handle';
      if(fh.dataset)fh.dataset.pfillHandle='1';
      fh.setAttribute?.('data-pfill-handle','1');
      fh.title='拖动以自动填充';
      brTd.appendChild(fh);
    }
    const wrap=$('p-sel-stats-wrap');
    if(wrap)wrap.innerHTML=selectionStatsHtml(t,rg);
    onShellChange?.();
  }
  function clearFillPreview(){
    const t=table();if(!t)return;
    for(const r of visibleRows(t))for(let c=0;c<t.columns.length;c++)$('pctd-'+r+':'+c)?.classList?.toggle('is-fill-preview',false);
  }
  function paintFillPreview(src,target){
    clearFillPreview();
    if(!target)return;
    for(let r=target.rMin;r<=target.rMax;r++){
      for(let c=target.cMin;c<=target.cMax;c++){
        const inSrc=r>=src.rMin&&r<=src.rMax&&c>=src.cMin&&c<=src.cMax;
        if(!inSrc)$('pctd-'+r+':'+c)?.classList?.toggle('is-fill-preview',true);
      }
    }
  }
  function setSelection(r,c,opts={}){
    const t=table();if(!t)return;
    const p=clampRC(t,r,c);
    if(opts.extend)revealRow(t,p.r);
    if(opts.extend){ui.sel.focus=p;}else{ui.sel.anchor=p;ui.sel.focus={...p};}
    ui.sel.editing=!!opts.editing;
    syncSelToLegacy();
    paintSelectionClasses();
    if(!opts.skipFocus){
      const inp=$('pc-'+p.r+':'+p.c);
      if(inp){
        suppressFocusEdit=!opts.editing;
        try{inp.focus();}finally{suppressFocusEdit=false;}
      }
    }
  }
  function enterEditMode(r,c,opts={}){
    const t=table();if(!t)return;
    const p=clampRC(t,r,c);
    ui.sel.anchor=p;ui.sel.focus={...p};ui.sel.editing=true;syncSelToLegacy();
    paintSelectionClasses();
    const inp=$('pc-'+p.r+':'+p.c);
    if(inp){
      inp.readOnly=false;
      inp.dataset.editing='1';
      delete inp.dataset.committed;
      if(opts.replaceChar!=null)inp.value=opts.replaceChar;
      else inp.value=inp.dataset.raw??String(cellAt(t,p.r,p.c)?.value??'');
      suppressFocusEdit=true;
      try{inp.focus();}finally{suppressFocusEdit=false;}
      if(opts.selectAll&&inp.select)inp.select();
      else if(inp.setSelectionRange){const n=inp.value.length;try{inp.setSelectionRange(n,n);}catch(_){}}
    }
  }
  let previewSeq=0;
  function choose(group,id){
    stopFitObserver();
    if(ui?.canvasEdit)closeCanvasEdit(false,{silent:true});
    ui.syncedTable=null;
    ui.group=group; ui.id=id; ui.legacy=false; ui.path=''; ui.lastExport=null;
    ui.colorPicker=null;ui.pop=null;ui.manual=null;ui.xmanual=null; ui.modal=null; ui.ctx=null;
    ui.renaming=null; ui.outlierOpen=false; ui.canvasEdit=null; removeCanvasEditorPortal(); ui.svg=''; ui.error='';
    ui.assumpExpanded=false; ui.sigFilter='all';
    const obj=selected();
    if(obj?.tableId) ui.table=obj.tableId;
    if(group==='table'){ui.row=1;ui.col=0;ui.sel={anchor:{r:1,c:0},focus:{r:1,c:0},editing:false};}
    if(group==='analysis'){
      ui.test=obj?.test||null;ui.params={...obj?.params};
      if(obj?.status==='ok'){ui.css.insp='is-insp-collapsed';ui.inspAutoCollapsed=true;}
      else{ui.css.insp='';ui.inspAutoCollapsed=false;}
    }else if(ui.inspAutoCollapsed){
      ui.css.insp='';ui.inspAutoCollapsed=false;
    }
    if(group==='graph'){ui.zoom=0;ui.zoomMode='fit';ui.fitScale=1;ui.inspectorTarget='chart';ui.selectedGroupId=null;ui.selectedGroupName='';}
  }
  async function preview(){
    const here=ui, seq=++previewSeq, grp=ui.group, id=ui.id;
    here.svg='';here.thumbs={};
    if(!selected()||here.legacy)return;
    if(grp==='graph'){
      const res=await call('prism.graph.render',{graphId:id});
      if(seq===previewSeq&&ui===here&&ui.group===grp&&ui.id===id)here.svg=res.svg;
    }
    if(grp==='figure'){
      const res=await call('prism.figure.export_svg',{figureId:id,writeToProject:false});
      if(seq===previewSeq&&ui===here&&ui.group===grp&&ui.id===id)here.svg=res.svg;
    }
  }
  async function load(preloaded,opts={}){
    const rev=epoch;
    const next=preloaded&&preloaded.tables?preloaded:await call('prism.workspace');
    if(rev!==epoch||!next?.tables)return;
    w=next;
    if(!selected()&&!ui.legacy)choose(w.activeSelection.group,w.activeSelection.id);
    if(ui.group==='analysis'&&selected()&&!ui.pending){ui.test=selected().test;ui.params={...selected().params};}
    if(ui.table&&!get('table',ui.table))ui.table=table()?.tableId;
    if(ui.group==='table'&&table()){
      ui.row=Math.min(ui.row,Math.max(1,table().rowCount));
      ui.col=Math.min(ui.col,Math.max(0,table().columns.length-1));
      syncSelToLegacy();
    }
    if(!opts.skipPreview){try{await preview();}catch(e){ui.error=e.message;ui.svg='';}}
  }
  const btn=(cmd,label,value='',cls='prism-rail-btn',disabled=false,title='')=>
    `<button class="${cls}" type="button" data-pcmd="${cmd}" data-arg="${esc(value)}" ${disabled?'disabled':''} ${title?`title="${esc(title)}"`:''}>${esc(label)}</button>`;
  const pbtn=(cmd,label,tier='ghost',value='',disabled=false,title='')=>
    btn(cmd,label,value,`pux-btn pux-btn-${tier}`,disabled,title);
  const field=(key,label,input)=>`<label class="prism-insp-row"><span class="prism-insp-label">${esc(label)}</span>${input}</label>`;
  const bind=key=>`id="p-${esc(key)}" data-pfield="${esc(key)}"`;
  const input=(key,value,type='text')=>`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" ${bind(key)} type="${type}" value="${esc(value)}" ${type==='number'?'step="any"':''}>`;
  const check=(key,label,on)=>`<label class="prism-insp-check"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" ${bind(key)} ${on?'checked':''}>${esc(label)}</label>`;
  const select=(key,values,current,disabled=()=>false)=>`<select ${bind(key)}>${(Array.isArray(values)?values.map(x=>[x,x]):Object.entries(values)).map(([v,l])=>
    `<option value="${esc(v)}" ${String(v)===String(current)?'selected':''} ${disabled(v)?'disabled':''}>${esc(l)}</option>`).join('')}</select>`;
  const slider=(key,label,val,min,max,step,disabled=false)=>{
    const shown=typeof val==='number'?trimNum(val.toFixed(step<0.1?2:1)):val;
    return `<label class="prism-slider-row ${disabled?'is-disabled':''}"><span class="prism-insp-label">${esc(label)}</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" ${bind(key)} type="range" min="${min}" max="${max}" step="${step}" value="${esc(val)}" ${disabled?'disabled':''}><span class="prism-slider-val" id="pv-${esc(key.replace(/\./g,'-'))}">${esc(shown)}</span></label>`;
  };
  const liveField=(key,label,val,disabled=false)=>
    `<label class="prism-insp-row ${disabled?'is-disabled':''}"><span class="prism-insp-label">${esc(label)}</span><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" ${bind(key)} type="text" value="${esc(val)}" ${disabled?'disabled':''}></label>`;
  const sec=(title,html)=>`<div class="prism-insp-sec"><div class="prism-insp-sec-title">${esc(title)}</div>${html}</div>`;
  const zone=html=>`<div class="pux-tb-zone">${html}</div>`;
  const path=()=>ui.lastExport?.savedPath?`<div class="prism-export-bar"><span class="truncate" title="${esc(ui.lastExport.savedPath)}">✓ ${esc(ui.lastExport.fileName||ui.lastExport.savedPath)}${ui.lastExport.widthPx?` · ${ui.lastExport.dpi} DPI (${ui.lastExport.widthPx}×${ui.lastExport.heightPx})`:''}</span>${pbtn('revealExport','在访达中显示','ghost')}</div>`:(ui.path?`<div class="prism-code-out">${esc(ui.path)}</div>`:'');
  function svgViewBoxAspect(svgText){
    const m=String(svgText||'').match(/viewBox\s*=\s*"([^"]+)"/);
    if(m){const parts=m[1].trim().split(/[\s,]+/).map(Number);if(parts.length===4&&parts[2]>0&&parts[3]>0)return {vw:parts[2],vh:parts[3],aspect:parts[3]/parts[2]};}
    return {vw:600,vh:420,aspect:0.7};
  }
  async function rasterizeSvgPng(svgText,widthMm,dpi,transparent=false){
    try{
      if(typeof document==='undefined'||!document.createElement||typeof Image==='undefined'||typeof Blob==='undefined'||typeof URL==='undefined'||!URL.createObjectURL)return '';
      const {aspect}=svgViewBoxAspect(svgText);
      const pxW=Math.max(64,Math.round(Math.max(20,Number(widthMm||85))/25.4*dpi));
      const pxH=Math.max(64,Math.round(pxW*aspect));
      const canvas=document.createElement('canvas');
      canvas.width=pxW;canvas.height=pxH;
      const ctx=canvas.getContext?.('2d');
      if(!ctx)return '';
      if(transparent){
        ctx.clearRect(0,0,pxW,pxH);
      }else{
        ctx.fillStyle='#ffffff';
        ctx.fillRect(0,0,pxW,pxH);
      }
      const blob=new Blob([svgText],{type:'image/svg+xml;charset=utf-8'});
      const url=URL.createObjectURL(blob);
      try{
        const img=new Image();
        await new Promise((res,rej)=>{img.onload=res;img.onerror=rej;img.src=url;});
        ctx.drawImage(img,0,0,pxW,pxH);
      }finally{URL.revokeObjectURL(url);}
      return canvas.toDataURL('image/png')||'';
    }catch(_){return '';}
  }
  const names=(items,key)=>Object.fromEntries(items.map(x=>[x[key],x.name||x.title]));
  const createButtons=()=>`<div class="ps62-create-grid">
    <button class="ps62-create-card" type="button" data-pcmd="create" data-arg="column"><strong>＋ 单因素列</strong><span>原始重复值（Replicates）</span></button>
    <button class="ps62-create-card" type="button" data-pcmd="create" data-arg="column_summary"><strong>＋ 汇总直录表</strong><span>Mean + SD + N（文献数据）</span></button>
    <button class="ps62-create-card" type="button" data-pcmd="create" data-arg="contingency"><strong>＋ 列联表（频数）</strong><span>阳性率 / 卡方 / Fisher 精确</span></button>
    <button class="ps62-create-card" type="button" data-pcmd="create" data-arg="grouped"><strong>＋ 分组重复</strong><span>双因素 ANOVA / 分组柱状图</span></button>
    <button class="ps62-create-card" type="button" data-pcmd="create" data-arg="xy"><strong>＋ XY 曲线</strong><span>线性回归 / 4PL 剂量曲线</span></button>
  </div>`;
  const viewKey=()=>ui.legacy?'legacy':(!table()&&ui.group!=='figure'?'table':ui.group);
  function humanObjTag(k,obj){
    const isNoticeOnly=Array.isArray(obj.notices)&&obj.notices.length>0&&obj.warning===obj.notices.join(' · ');
    if(obj.status==='error'||(obj.warning&&!isNoticeOnly))return ['异常','is-err'];
    if(obj.status==='stale')return ['待重算','is-stale'];
    if(k==='figure')return [obj.preset||'2×2',''];
    return ['',''];
  }
  function defaultSyncMetrics(mode){
    const meta=w?.imageSourceMeta||{};
    const rec=meta.recommendedMetricByMode?.[mode]||meta.metricsByMode?.[mode]?.[0]||null;
    return rec?[rec]:[];
  }
  function humanTime(iso){
    if(!iso||typeof iso!=='string')return '';
    const d=new Date(iso);
    if(!Number.isFinite(d.getTime()))return '';
    const now=new Date();
    const hh=String(d.getHours()).padStart(2,'0'),mm=String(d.getMinutes()).padStart(2,'0');
    const sameDay=d.getFullYear()===now.getFullYear()&&d.getMonth()===now.getMonth()&&d.getDate()===now.getDate();
    return sameDay?`${hh}:${mm}`:`${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')} ${hh}:${mm}`;
  }
  function sourceNotice(t){
    const src=t?.source||{}, m=src.migration;
    let text='';
    if(src.readOnly)text='手改副本 · 只读，复制后可编辑';
    else if(src.binding==='snapshot')text='独立快照 · 不参与来源更新';
    else if(src.designNote){
      const pending=w.analyses.filter(a=>a.tableId===t.tableId&&a.needsDesign).length;
      text=(m?`原列式表「${t.name}」已扩为分组表 · 原位保留 ${m.analysisIds.length} 项分析、${m.graphIds.length} 张图、${m.figureIds.length} 个拼版引用。`:'')+
        (pending?`${pending} 项旧检验暂停，P 值已清空。`:'')+src.designNote;
    }else if(src.importedFiles?.length&&src.binding==='live'){
      text=`${src.kind==='cck8'?'CCK-8':'Excel / CSV'} · ${src.importedFiles.length} 个来源 · SHA-256 与工作表、批次判重`+
        (src.duplicatesSkipped?` · 跳过 ${src.duplicatesSkipped} 次重复`:'')+
        (src.updateCount?` · 原位更新 ${src.updateCount} 次`:' · 已绑定');
    }
    return text?`<div class="ps4-notice-bar" data-source-note>${esc(text)}</div>`:'';
  }
  function humanObjTitle(k,obj){
    if(!obj)return '';
    const raw=String(obj.name||obj.title||'').trim();
    if(obj.nameMode==='manual'&&raw)return raw;
    if(k==='analysis'){
      const code=obj.test||'';
      if(!raw||raw===code)return methodLabel(code);
      if(METHOD_LABELS[raw])return METHOD_LABELS[raw];
      for(const [mc,ml] of Object.entries(METHOD_LABELS)){
        if(raw.startsWith(mc+' · '))return ml+' · '+raw.slice(mc.length+3);
      }
      if(raw===code)return methodLabel(code);
    }
    return raw||methodLabel(obj?.test)||obj?.tableId||obj?.graphId||obj?.figureId||'未命名';
  }
  function humanObjSub(k,obj,includeTime=false){
    if(!obj)return '';
    const tm=includeTime?humanTime(obj.updatedAt||obj.source?.syncedAt):'';
    if(k==='analysis'){
      const tb=w?.tables?.find(x=>x.tableId===obj.tableId);
      const parts=[methodLabel(obj.test),tb?`来自 ${tb.name}`:'来自已删除表',tm].filter(Boolean);
      return parts.join(' · ');
    }
    if(k==='graph'){
      const tb=w?.tables?.find(x=>x.tableId===obj.tableId);
      const parts=[CHARTS[obj.style?.chartType],tb?`来自 ${tb.name}`:'',tm].filter(Boolean);
      return parts.join(' · ');
    }
    if(k==='table'){
      const tag=obj.entryFormat==='mean_sd_n'?'Mean+SD+N':(KINDS[obj.kind]||obj.kind||'');
      const parts=[tag,`${obj.validCount??0} 值`,tm].filter(Boolean);
      return parts.join(' · ');
    }
    if(k==='figure'){
      const filled=(obj.slots||[]).filter(s=>s.graphId).length;
      const parts=[obj.preset||'2×2',`${filled} 图`,tm].filter(Boolean);
      return parts.join(' · ');
    }
    return tm;
  }
  function wbTreeLabel(kind,obj){
    if(!['table','analysis','graph'].includes(kind))return null;
    const t=w.tables.find(x=>x.tableId===obj.tableId), src=t?.source;
    if(src?.mode!=='wb'||src.kind!=='image')return null;
    const pair=src.wbPair, protein=pair?.targetProtein||src.targetProtein;
    if(!protein)return null;
    const peers=w.tables.filter(x=>x.source?.mode==='wb'&&
      (x.source.wbPair?.targetProtein||x.source.targetProtein)===protein);
    const suffix=peers.length>1?` · ${peers.indexOf(t)+1}`:'';
    const metric=pair?(src.metric==='foldChange'?'相对表达':'内参比值'):'净灰度';
    const sub=kind==='analysis'?methodLabel(obj.test).replace('Welch t 检验','Welch t'):
      kind==='graph'?(CHARTS[obj.style?.chartType]||'科研图'):
      `${pair?'÷ '+pair.internalProtein+' · ':''}${metric} · ${obj.validCount??0} 值`;
    return {label:protein+suffix,sub,detail:[...(pair?.blotIds||src.blotIds||[]),src.channel,src.quantMethod].filter(Boolean).join(' · ')};
  }
  function treeGroupsHtml(){
    const q=String(ui.treeQuery||'').trim().toLowerCase();
    const renameActive=(kind,id)=>ui.renaming?.scope==='item'&&ui.renaming.kind===kind&&ui.renaming.id===id;
    let totalShown=0;
    const html=Object.entries(TREE).map(([k,[title,key]])=>{
      const allItems=w[key]||[];
      const items=q?allItems.filter(obj=>{
        const lbl=humanObjTitle(k,obj).toLowerCase();
        const sub=humanObjSub(k,obj).toLowerCase();
        const raw=String(obj.name||obj.title||'').toLowerCase();
        const code=String(obj.test||'').toLowerCase();
        return lbl.includes(q)||sub.includes(q)||raw.includes(q)||code.includes(q)||Object.values(wbTreeLabel(k,obj)||{}).join(' ').toLowerCase().includes(q);
      }):allItems;
      totalShown+=items.length;
      if(q&&!items.length)return '';
      return `<section class="prism-tree-group"><div class="prism-tree-group-hd"><span>${title}</span><button class="prism-tree-add" type="button" data-pcmd="new" data-arg="${k}" title="新建${title}">＋</button></div>
        ${items.map(obj=>{
          const wb=wbTreeLabel(k,obj), recent=k==='table'&&ui.syncedTable===obj.tableId;
          const id=obj[k+'Id'],label=obj.nameMode==='manual'?humanObjTitle(k,obj):wb?.label||humanObjTitle(k,obj),sub=wb?.sub||humanObjSub(k,obj,false),fullSub=humanObjSub(k,obj,true),[tag,tagCls]=humanObjTag(k,obj);
          const isEditing=renameActive(k,id);
          const isOpen=ui.ctx?.scope==='item'&&ui.ctx.kind===k&&ui.ctx.id===id;
          const kindBadge=k==='table'&&KIND_BADGE[obj.kind]?`<span class="pux-kind-dot" title="${esc(KINDS[obj.kind])}">${KIND_BADGE[obj.kind]}</span>`:'';
          if(isEditing)return `<div class="prism-tree-item is-active"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="item:${k}:${esc(id)}" value="${esc(humanObjTitle(k,obj))}"></div>`;
          const fullTip=wb?`${humanObjTitle(k,obj)} · ${wb.detail} · ${fullSub} · 双击重命名`:fullSub?`${label}（${fullSub}）· 双击重命名`:`${label}（双击重命名）`;
          return `<div class="prism-tree-item ps5-has-sub ${wb?'wb-source':''} ${recent?'wb-updated':''} ${(id===ui.id||wb&&k==='table'&&ui.table===id)&&!ui.legacy?'is-active':''} ${isOpen?'is-menu-open':''}" data-pcmd="go" data-arg="${esc(k+':'+id)}" data-ptree-ctx="${esc(k+':'+id)}" title="${esc(fullTip)}">
            ${kindBadge}<span class="ps5-tree-text"><span class="prism-tree-name">${esc(label)}${recent?'<small class="wb-sync-dot">已更新</small>':''}</span>${sub?`<span class="ps5-tree-sub ps62-tree-sub">${esc(sub)}</span>`:''}</span>
            ${tag?`<span class="prism-tree-tag ${tagCls}">${esc(tag)}</span>`:''}
            <button class="pux-tree-more" type="button" data-pcmd="itemMenu" data-arg="${esc(k+':'+id)}" title="更多操作" aria-label="更多操作">⋯</button>
          </div>`;
        }).join('')}</section>`;
    }).join('');
    const empty=q&&!totalShown?`<div class="ps5-tree-empty">未找到匹配「${esc(ui.treeQuery)}」的项目</div>`:'';
    return `${html}${empty}`;
  }
  function nav(){
    const t=table();
    return `<aside class="prism-nav"><div class="prism-pane-hd">Prism 目录 ${pbtn('cleanup','清理','ghost','',false,'批量清理与依赖管理')}${pbtn('nav','‹','ghost pux-btn-icon','',false,'收起目录')}</div>
      <div class="ps5-tree-search-wrap"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="search" id="p-tree-search" class="ps5-tree-search" placeholder="筛选表 / 分析 / 图表…" value="${esc(ui.treeQuery||'')}" aria-label="筛选 Prism 目录">${ui.treeQuery?`<button type="button" class="ps5-tree-search-clear" data-pcmd="clearTreeSearch" aria-label="清空筛选">×</button>`:''}</div>
      <div class="prism-nav-scroll" id="p-tree">${treeGroupsHtml()}</div>
      <div class="prism-nav-foot">
        <div class="prism-nav-foot-row"><span>${t?esc(KINDS[t.kind]+' · 有效 '+t.validCount+' · 排除 '+t.excludedCount):'尚未建表'}</span></div>
      </div></aside>`;
  }
  function ctxMenu(){
    const c=ui.ctx;
    if(!c)return '';
    const style=`style="left:${Math.max(8,Math.min(c.x||120,900))}px;top:${Math.max(8,Math.min(c.y||120,620))}px"`;
    const t=table();
    let body='';
    if(c.scope==='item'){
      const id=c.id,k=c.kind;
      const canDup=['table','analysis','graph','figure'].includes(k);
      body=`<button class="pux-ctx-item" type="button" data-pcmd="renameStart" data-arg="item:${k}:${esc(id)}">重命名</button>
        ${canDup?`<button class="pux-ctx-item" type="button" data-pcmd="dupItem" data-arg="${k}:${esc(id)}">复制</button>`:''}
        <div class="pux-ctx-sep"></div>
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="askDelItem" data-arg="${k}:${esc(id)}">删除</button>`;
    }else if(c.scope==='col'&&t){
      const l=t.layout,gs=l.groups||l.columns||l.ySeries;
      const isSub=c.sub!=null;
      const i=c.index,j=c.sub;
      const count=isSub?gs[i].subcolumns.length:gs.length;
      const curIdx=isSub?j:i;
      const arg=isSub?`${i}:${j}`:`${i}`;
      body=`<button class="pux-ctx-item" type="button" data-pcmd="renameStart" data-arg="col:${isSub?`sub:${i}:${j}`:`grp:${i}`}">重命名</button>
        <button class="pux-ctx-item" type="button" data-pcmd="${isSub?'subleft':'left'}" data-arg="${arg}" ${!curIdx?'disabled':''}>左移</button>
        <button class="pux-ctx-item" type="button" data-pcmd="${isSub?'subright':'right'}" data-arg="${arg}" ${curIdx>=count-1?'disabled':''}>右移</button>
        ${l.groups&&!isSub?`<button class="pux-ctx-item" type="button" data-pcmd="sub" data-arg="${i}">新增重复子列</button>`:''}
        <div class="pux-ctx-sep"></div>
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="${isSub?'unsub':'drop'}" data-arg="${arg}" ${count<=1?'disabled':''}>${isSub?'删除该子列':'删除该列'}</button>`;
    }else if(c.scope==='row'&&t){
      const isSummary=t.entryFormat==='mean_sd_n';
      const canRenameRow=t.kind==='grouped'||t.kind==='contingency';
      body=isSummary?'<div class="pux-ctx-hint">Mean + SD + N 汇总表固定为 3 行</div>':`${canRenameRow?`<button class="pux-ctx-item" type="button" data-pcmd="renameStart" data-arg="row:${c.row}">重命名行标题</button><div class="pux-ctx-sep"></div>`:''}<button class="pux-ctx-item" type="button" data-pcmd="insertRow" data-arg="${c.row}">在上方插入一行</button>
        <button class="pux-ctx-item" type="button" data-pcmd="insertRow" data-arg="${c.row+1}">在下方插入一行</button>
        <div class="pux-ctx-sep"></div>
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="removeRowAt" data-arg="${c.row}" ${t.rowCount<=1?'disabled':''}>删除此行</button>`;
    }else if(c.scope==='cell'&&t){
      const rg=selRange(t),cols=t.columns,col=cols[rg.anchor.c],cell=col&&t.layout.cells[col[0]][rg.anchor.r];
      const allEmpty=!rangeCells(t,rg).some(x=>cellAt(t,x.row,cols.findIndex(k=>k[0]===x.columnId)));
      const src=cell?.sourceRef?.imageFile?`来源：${cell.sourceRef.imageFile}${cell.sourceRef.roiId?' · '+cell.sourceRef.roiId:''}`:'';
      const l=t.layout,isXYx=!!l.xColumn&&rg.anchor.c===0;
      const gs=l.groups||l.columns||l.ySeries;
      const colCanDel=!isXYx&&gs.length>1;
      const grpIdx=l.groups?gs.findIndex(g=>g.groupId===col[2]):(l.xColumn?rg.anchor.c-1:rg.anchor.c);
      body=`<button class="pux-ctx-item" type="button" data-pcmd="cutRange">剪切<span class="prism-ctx-shortcut">⌘X</span></button>
        <button class="pux-ctx-item" type="button" data-pcmd="copyRange">复制<span class="prism-ctx-shortcut">⌘C</span></button>
        <button class="pux-ctx-item" type="button" data-pcmd="pasteRange">粘贴<span class="prism-ctx-shortcut">⌘V</span></button>
        <button class="pux-ctx-item" type="button" data-pcmd="clearRange">清空内容<span class="prism-ctx-shortcut">Delete</span></button>
        <div class="pux-ctx-sep"></div>
        <button class="pux-ctx-item" type="button" data-pcmd="exclude" ${allEmpty?'disabled':''}>${cell?.excluded?'恢复参与统计':'排除异常值'}</button>
        <div class="pux-ctx-sep"></div>
        <button class="pux-ctx-item" type="button" data-pcmd="insertRow" data-arg="${rg.rMin}">在上方插入一行</button>
        <button class="pux-ctx-item" type="button" data-pcmd="insertRow" data-arg="${rg.rMax+1}">在下方插入一行</button>
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="removeRowAt" data-arg="${rg.anchor.r}" ${t.rowCount<=1?'disabled':''}>删除所选行</button>
        <div class="pux-ctx-sep"></div>
        ${!isXYx?`<button class="pux-ctx-item" type="button" data-pcmd="insertGrpBefore" data-arg="${grpIdx}">在左侧插入组</button>
        <button class="pux-ctx-item" type="button" data-pcmd="insertGrpAfter" data-arg="${grpIdx}">在右侧插入组</button>
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="drop" data-arg="${grpIdx}" ${!colCanDel?'disabled':''}>删除所选列</button>`:'<div class="pux-ctx-hint">X 轴列不可删除</div>'}
        ${src?`<div class="pux-ctx-sep"></div><div class="pux-ctx-hint">${esc(src)}</div>`:''}`;
    }
    return `<div class="pux-ctx-menu" id="p-ctx-menu" ${style}>${body}</div>`;
  }
  function cleanupView(){
    const plan=ui.cleanup,byId=new Map(plan.items.map(o=>[o.id,o]));
    const labels={table:'表',analysis:'分析',graph:'图',manual:'手动',spreadsheet:'工作簿',image:'图像',wb:'WB'};
    const title=o=>labels[o.kind]+' · '+o.name;
    const branch=o=>`<ul>${o.links.map(x=>`<li>${esc(x)}</li>`).join('')}${o.refs.map(id=>{
      const v=byId.get(id);return `<li>${esc(title(v))}${branch(v)}</li>`;
    }).join('')}</ul>`;
    const visible=plan.items.filter(o=>(!plan.source||o.source===plan.source)&&
      (!plan.days||Date.parse(o.updated)>=Date.now()-plan.days*86400000)&&(!plan.onlySafe||o.safe));
    const ids=visible.filter(o=>plan.chosen.has(o.id)).map(o=>o.id);
    plan.visibleIds=ids;
    const sources=Object.fromEntries([...new Set(plan.items.map(o=>o.source))].map(x=>[x,labels[x]||x]));
    return `<div class="p62-clean">
      <div class="p62-filters">${select('clean.source',{'':'全部来源',...sources},plan.source)}
        ${select('clean.days',{'':'全部时间',1:'近 24 小时',7:'近 7 天',30:'近 30 天'},plan.days)}
        ${check('clean.onlySafe','仅孤立项',plan.onlySafe)}</div>
      <p>只移除已勾选的孤立项。引用中的对象已锁定，独立快照默认保留。</p>
      <div class="p62-tree">${visible.map(o=>`<section>
        <label><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-clean="${esc(o.id)}" ${o.safe?'':'disabled'} ${plan.chosen.has(o.id)?'checked':''}>
        ${esc(title(o))}${o.snapshot&&!o.name.includes('独立快照')?' · 独立快照':''}</label>
        <small>${esc(labels[o.source]||o.source)} · ${esc(o.updated?new Date(o.updated).toLocaleDateString():'时间未知')} · ${o.safe?'孤立':'被引用'}</small>
        ${branch(o)}</section>`).join('')||'无匹配对象'}</div>
      <div class="prism-modal-ft">${pbtn('close','取消','secondary')}${pbtn('cleanupApply',`确认移除 ${ids.length} 项`,'primary','',!ids.length)}</div></div>`;
  }
  function modal(){
    const m=ui.modal,meta=w.imageSourceMeta||{};
    if(!m)return '';
    const modes=meta.modes||[];
    const mode=modes.includes(ui.mode)?ui.mode:modes[0];
    const opts=key=>meta[key]?.[mode]||[];
    let content='';
    if(m==='cleanup')content=cleanupView();
    else if(m==='create')content=`<div class="pux-tb-zone">${createButtons()}</div>`;
    else if(m==='paste'){
      content=select('pasteMode',{overwrite:'从当前格覆盖',replace:'替换整表数据',append:'追加行'},'overwrite')+
        check('header','首行作为列名',false)+
        `<textarea autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-paste-area" id="p-text" placeholder="粘贴 Excel、TSV 或 CSV 数据"></textarea>`+
        `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('pasteNow','确认粘贴','primary')}</div>`;
    }else if(m==='import'){
      if(!mode)content='<p class="work-muted">请先在第 1 步完成图像测量并保存记录。</p>';
      else{
        const suggestedPairs=meta.wbSuggestedPairs||[];
        const hasPairTab=mode==='wb'&&suggestedPairs.length>0;
        const tab=hasPairTab?ui.syncTab:'metric';
        const tabsHtml=hasPairTab?`<div class="pux-sync-tabs"><button type="button" class="pux-sync-tab ${tab==='metric'?'is-active':''}" data-pcmd="syncTab" data-arg="metric">单图指标</button><button type="button" class="pux-sync-tab ${tab==='pair'?'is-active':''}" data-pcmd="syncTab" data-arg="pair">跨条带内参配对 (${suggestedPairs.length})</button></div>`:'';
        if(tab==='pair'&&hasPairTab){
          const internals=[...new Set(suggestedPairs.map(x=>x.internalProtein))];
          const activeInternal=internals.includes(ui.pairInternal)?ui.pairInternal:internals[0];
          ui.pairInternal=activeInternal;
          const matching=suggestedPairs.filter(x=>x.internalProtein===activeInternal);
          const picked=new Set(ui.pairTargets?.length?ui.pairTargets:matching.map(x=>x.targetProtein));
          const allGroups=[...new Set(matching.flatMap(x=>x.groups||[]))];
          const activeCtrl=allGroups.includes(ui.pairCtrl)?ui.pairCtrl:(matching[0]?.defaultControlGroup||allGroups[0]||'');
          ui.pairCtrl=activeCtrl;
          const targetCards=matching.map(item=>`<label class="pux-sync-option is-recommended">
            <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="p-pair-t-${esc(item.targetProtein)}" data-pfield="pairTarget:${esc(item.targetProtein)}" ${picked.has(item.targetProtein)?'checked':''}>
            <span class="pux-sync-option-meta"><strong>${esc(item.targetProtein)} / ${esc(activeInternal)} · ${item.pairCount} 对（${item.blotIds.length} 膜）</strong>
            <span class="pux-sync-option-sub">膜组：${esc(item.blotIds.join('、'))}</span></span></label>`).join('');
          content=tabsHtml+
            field('','内参/参照蛋白',select('pairInternal',Object.fromEntries(internals.map(v=>[v,v])),activeInternal))+
            `<div class="prism-insp-stack"><span class="prism-insp-label">勾选目的蛋白（一膜多靶共用同一内参，分别生成独立数据表）</span>${targetCards}</div>`+
            field('','归一化方式',select('pairNormMode',{fold_change_per_blot:'按每张膜对照组归 1（推荐）',fold_change_global:'全局对照组归 1',ratio:'原始比值（目的 ÷ 内参）'},ui.pairNormMode||'fold_change_per_blot'))+
            (ui.pairNormMode!=='ratio'&&allGroups.length?field('','对照组',select('pairCtrl',Object.fromEntries(allGroups.map(v=>[v,v])),activeCtrl)):'')+
            `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('syncPair','批量同步所选配对表','primary','',picked.size===0)}</div>`;
        }else{
          const avail=opts('metricsByMode');
          const rec=meta.recommendedMetricByMode?.[mode]||avail[0];
          const counts=meta.metricCountsByMode?.[mode]||{};
          const selectedSet=new Set(ui.syncSelected?.mode===mode?ui.syncSelected.metrics:defaultSyncMetrics(mode));
          const tpOpts=opts('timepointsByMode'),chOpts=opts('channelsByMode');
          const metricCards=avail.map(mk=>{
            const isRec=mk===rec;
            const cnt=counts[mk]||0;
            const hint=isRec?'推荐主指标':(METRIC_HINTS[mk]||'独立指标（按需勾选）');
            return `<label class="pux-sync-option ${isRec?'is-recommended':''}">
              <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" id="p-sync-m-${esc(mk)}" data-pfield="syncMetric:${esc(mk)}" ${selectedSet.has(mk)?'checked':''}>
              <span class="pux-sync-option-meta"><strong>${esc(metricLabel(mk))} · ${cnt} 条${isRec?'（推荐）':''}</strong>
              <span class="pux-sync-option-sub">${esc(hint)}</span></span></label>`;
          }).join('');
          content=tabsHtml+field('','实验模式',select('mode',Object.fromEntries(modes.map(k=>[k,MODE_LABELS[k]||k])),mode))+
            `<div class="prism-insp-stack"><span class="prism-insp-label">选择要同步的指标（默认仅选 1 张主推荐表）</span>${metricCards}</div>`+
            (tpOpts.length?field('','时间点',select('time',{'':'全部时间点',...Object.fromEntries(tpOpts.map(v=>[v,v]))},ui.syncTime||'')):'')+
            (chOpts.length>1?field('','通道',select('channel',{'':'请选择单一通道',...Object.fromEntries(chOpts.map(v=>[v,v]))},ui.syncCh||'')):'')+
            field('','表型',select('kind',{auto:'自动判定',...KINDS},ui.syncKind||'auto'))+
            `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('sync','同步所选表','primary','',selectedSet.size===0)}</div>`;
        }
      }
    }else if(m==='add'){
      content=select('dest',{'':'新建 2×2 拼版',...names(w.figures,'figureId')},'')+
        `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('place','放入首个空槽','primary')}</div>`;
    }else if(m==='export'){
      const customVal = ui.width==='px' ? (ui.svgWidthPx || 640) : (ui.printWidthMm || 85);
      const customLabel = ui.width==='px' ? 'SVG 宽度 (px)' : '物理宽度 (mm)';
      content=field('','导出宽度',select('width',{85:'期刊单栏 85 mm',175:'期刊双栏 175 mm',mm:'自定义 mm',px:'自定义 px（仅 SVG）'},ui.width))+
        (isNaN(ui.width)?field('',customLabel,input(ui.width==='px'?'svgWidthPx':'printWidthMm',customVal,'number')):'')+
        `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('export','导出纯矢量 SVG','primary')}</div>`;
    }else if(m==='palette'){
      const pd=ui.paletteDraft||{id:'',label:'我的配色',colors:['#2B4C7E','#B84231','#0E7C6B']};
      const rows=pd.colors.map((hex,idx)=>`<div class="prism-color-row">
        <button type="button" class="prism-swatch-btn ${ui.colorPicker?.idx===idx?'is-active':''}" id="p-swatch-${idx}" data-pcmd="pickOpen" data-arg="${idx}" style="background:${esc(hex)}" aria-label="选择颜色 ${idx+1}" title="点击展开取色板"></button>
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="text" data-pfield="palHex:${idx}" value="${esc(hex)}" maxlength="7" aria-label="色值 ${idx+1}">
        ${pbtn('palDelColor','×','ghost pux-btn-icon',idx,pd.colors.length<=1,'删除颜色')}
      </div>`).join('');
      content=field('','方案名称',`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-palette-edit-name" id="p-pal-label" data-pfield="palLabel" type="text" value="${esc(pd.label)}" placeholder="例如：课题组蓝红">`)+
        `<div class="prism-insp-stack"><span class="prism-insp-label">分组色值（1–12 色，实时保存后跨图复用）</span>${rows}</div>`+
        `<div class="pux-tb-zone">${pbtn('palAddColor','＋ 添加颜色','secondary','',pd.colors.length>=12)}</div>`+
        `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('palApplyLocal','仅应用到本图','secondary')}${pbtn('palSave','存为常用配色方案','primary')}</div>`;
    }else if(m==='styleWand'){
      const others=(w.graphs||[]).filter(x=>x.graphId!==ui.id);
      const picked=new Set(ui.wandTargets||others.map(x=>x.graphId));
      const rows=others.length?others.map(x=>`<label class="ps4-wand-row"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-pfield="wandTarget:${esc(x.graphId)}" ${picked.has(x.graphId)?'checked':''}><span class="truncate">${esc(x.name||x.style?.title||x.graphId)}</span></label>`).join(''):'<p class="work-muted">当前项目暂无其他科研图表，样式已保存在剪贴板中，新建图后可直接套用。</p>';
      content=`<p class="work-muted" style="margin:0 0 6px">仅套用外观样式（配色、边框、散点、坐标轴、字体与图例），严格保留目标图的标题、轴名、数据、分析与显著性标注。</p>
        <div class="ps4-wand-list">${rows}</div>
        <div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('wandApply','立即套用样式','primary','',!others.length||!picked.size)}</div>`;
    }else if(m==='confirmDelete'&&ui.confirmDelete){
      const cd=ui.confirmDelete;
      content=`<p style="margin:0 0 10px;font-size:13px">确定要删除「<strong>${esc(cd.label)}</strong>」吗？${cd.kind==='table'?'（若被分析或图表引用，后端会安全拦截）':''}</p>
        <div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('delItem','确认删除','primary',cd.kind+':'+cd.id)}</div>`;
    }else if(m==='methods'){
      const rep=ui.methodsReport;
      const lang=ui.methodsLang==='zh'?'zh':'en';
      const blk=rep?.[lang]||{methods:'',legend:'',combined:''};
      const vers=rep?.engineProvenance?.versions||{};
      const engStr=[vers.scipy?`SciPy ${vers.scipy}`:'',vers.statsmodels?`statsmodels ${vers.statsmodels}`:''].filter(Boolean).join(' · ')||'SciPy / statsmodels';
      content=`<div class="p1-methods-modal" data-methods-modal="1">
        <div class="p1-methods-bar">
          <div class="p1-lang-seg" role="tablist" aria-label="论文描述语言">
            <button type="button" role="tab" aria-selected="${lang==='en'?'true':'false'}" class="${lang==='en'?'is-active':''}" data-pcmd="methodsLang" data-arg="en">English (Nature/Cell)</button>
            <button type="button" role="tab" aria-selected="${lang==='zh'?'true':'false'}" class="${lang==='zh'?'is-active':''}" data-pcmd="methodsLang" data-arg="zh">中文（毕业论文/核心）</button>
          </div>
          <span class="prism-chip">${esc(engStr)}</span>
        </div>
        <div class="p1-methods-block">
          <div class="p1-methods-block-hd"><strong>${lang==='en'?'Statistical Analysis (Methods)':'统计学方法（Methods）'}</strong>${pbtn('methodsCopy','复制 Methods','secondary','methods')}</div>
          <div class="p1-methods-text copy-text" id="p-methods-text">${esc(blk.methods||'—')}</div>
        </div>
        <div class="p1-methods-block">
          <div class="p1-methods-block-hd"><strong>${lang==='en'?'Figure Legend':'图注（Figure Legend）'}</strong>${pbtn('methodsCopy','复制图注','secondary','legend')}</div>
          <div class="p1-methods-text copy-text" id="p-legend-text">${esc(blk.legend||'—')}</div>
        </div>
        <div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','关闭','secondary')}${pbtn('methodsCopy','复制全部','primary','combined')}</div>
      </div>`;
    }else if(m==='saveTemplate'){
      content=`<p class="work-muted" style="margin:0 0 8px">保存当前图的配色、字号、字体、坐标轴、误差线与图例风格为跨项目模板（不保存具体标题、数据或图型）。</p>
        ${field('','模板名称',`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="p-tpl-name" data-pfield="tplNameDraft" type="text" value="${esc(ui.tplNameDraft||'')}" placeholder="例如：课题组 Nature 配色" maxlength="60">`)}
        <div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('tplSaveConfirm','保存模板','primary')}</div>`;
    }else if(m==='templateLib'){
      const tpls=Array.isArray(state.userPresets?.graphTemplates)?state.userPresets.graphTemplates:[];
      const gCount=(w.graphs||[]).length;
      const rows=tpls.length?tpls.map(tpl=>{
        const st=tpl.style||{};
        const palLabel=st.palette==='local'?'本图自定义':w.capabilities?.palettes?.[st.palette]?.label||st.palette||'默认配色';
        const fontLbl=st.fontFamily||'Arial';
        return `<div class="p1-tpl-row" data-tpl-id="${esc(tpl.id)}">
          <div class="p1-tpl-meta"><strong class="truncate">${esc(tpl.name)}</strong><span class="work-muted">${esc(palLabel)} · ${esc(fontLbl)} · ${esc(st.legendPosition||'top_right')}</span></div>
          <div class="p1-tpl-actions">
            ${pbtn('tplApplyOne','套用当前图','secondary',tpl.id,!selected())}
            ${pbtn('tplApplyAll',`套用本项目全部图 (${gCount})`,'primary',tpl.id,!gCount)}
            ${pbtn('tplDelete','删除','ghost',tpl.id)}
          </div>
        </div>`;
      }).join(''):'<p class="work-muted" style="margin:8px 0">暂无已保存的课题组模板。先调好一张图的风格，点击「存为模板…」即可跨项目长期复用。</p>';
      content=`<div class="p1-tpl-lib" data-template-lib="1">
        <p class="work-muted" style="margin:0 0 8px">模板跨项目持久保存；套用时自动保留每张图的标题、轴名、图表类型与统计标注。</p>
        <div class="p1-tpl-list">${rows}</div>
        <div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('tplSaveOpen','＋ 将当前图存为模板','secondary')}${pbtn('close','关闭','primary')}</div>
      </div>`;
    }else if(m==='importExcel'){
      const strat=ui.excelStrategy||'timepoint_merge';
      const preloaded=Array.isArray(ui.excelPreloadedSources)?ui.excelPreloadedSources:[];
      const queued=Array.isArray(ui.excelQueuedFiles)?ui.excelQueuedFiles:[];
      const allNames=[...preloaded.map(x=>x.filename||x.name||'表格'),...queued.map(x=>x.name||x.filename||'表格')];
      const totalSelected=allNames.length;
      const strats=[
        {id:'timepoint_merge',title:'按时间点 / 批次合并为多组表',desc:'将多个 Excel/CSV 按文件名或工作表时间点合并为 1 张分组表（Grouped）'},
        {id:'row_append',title:'纵向追加合并（多批重复）',desc:'合并相同表头列的多个文件，纵向追加全部重复样本到 1 张列式表'},
        {id:'separate',title:'每文件 / 工作表分别建表',desc:'每个文件或工作表独立导入为各自的数据表'},
      ];
      content=`<div class="p8-excel-modal" data-excel-import-modal="1">
        <p class="work-muted" style="margin:0 0 8px">支持一次选择 1 个或多个 <code>.xlsx</code> / <code>.csv</code> / <code>.tsv</code> 文件；源文件全程只读，复制进入项目 <code>data/imports/</code>。</p>
        <div class="p8-excel-strats">
          ${strats.map(st=>`<label class="p8-strat-opt ${strat===st.id?'is-active':''}"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="radio" name="p8-excel-strat" data-pfield="excelStrategy" value="${st.id}" ${strat===st.id?'checked':''}><span><strong>${st.title}</strong><small>${st.desc}</small></span></label>`).join('')}
        </div>
        ${field('','同内容与工作表',select('excelPolicy',{update:'原位更新 · 手改保留副本',skip:'跳过已有表',snapshot:'另存独立快照'},ui.excelPolicy||'update'))}
        ${field('','目标表名（可选）',`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" id="p-excel-name" data-pfield="excelTableName" type="text" value="${esc(ui.excelTableName||'')}" placeholder="留空则按文件名自动命名" maxlength="64">`)}
        <div class="p8-excel-files-bar">
          <button type="button" class="btn btn-secondary btn-sm" id="btn-p-excel-pick" data-pcmd="excelPickFiles">＋ 选择多个 Excel / CSV 文件…</button>
          <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="file" id="p-excel-file-input" multiple accept=".xlsx,.xlsm,.csv,.tsv,.txt" hidden>
          <span class="work-muted" id="p-excel-selected-summary" style="font-size:11.5px">${totalSelected?`已选 ${totalSelected} 份：${esc(allNames.join('、'))}`:'尚未选择文件（或点右侧直接打开访达）'}</span>
        </div>
        <div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('excelCommit','导入并建表','primary','',!totalSelected)}</div>
      </div>`;
    }
    const title={cleanup:'批量清理与依赖管理',create:'新建数据表',paste:'粘贴 Excel / TSV',import:'从第 1 步同步',importExcel:'导入多个 Excel / CSV 表格',add:'加入多图拼版',export:'导出纯矢量 SVG',confirmDelete:'确认删除项目',styleWand:'样式刷 · 套用到其他图表',palette:ui.paletteDraft?.id?'编辑自定义配色':'新建自定义配色',methods:'论文统计描述 · Methods & 图注',saveTemplate:'存为课题组图表模板',templateLib:'课题组图表模板库'}[m]||'操作';
    return `<div class="prism-modal"><div class="prism-modal-hd"><span>${title}</span>${pbtn('close','×','ghost pux-btn-icon')}</div><div class="prism-modal-bd">${content}${ui.error?`<div class="error-line">${esc(ui.error)}</div>`:''}</div></div>`;
  }
  function rangeCells(t,rg=selRange(t)){
    const out=[];
    for(let r=rg.rMin;r<=rg.rMax;r++)for(let c=rg.cMin;c<=rg.cMax;c++)out.push({row:r,columnId:t.columns[c][0]});
    return out;
  }
  // Logical row indices remain authoritative. Keep a focused editor mounted
  // even when it lies between two spacers thousands of rows off screen.
  const rowHeight=34, bufferRows=14;
  function gridRow(t,r,rg){
    const l=t.layout,cols=t.columns,unit=t.source?.unit||'',isSummary=t.entryFormat==='mean_sd_n';
    const canRenameRow=!isSummary&&(t.kind==='grouped'||t.kind==='contingency');
    const summaryLabels={1:'均值 (Mean)',2:'标准差 (SD)',3:'样本量 (N)'};
    const values=cols.map(([cid])=>l.cells[cid][r]);
    const count=values.filter(v=>v&&!v.excluded).length;
    const rowEditing=ui.renaming?.scope==='row'&&ui.renaming.row===r;
    const rowLabelTxt=isSummary?(summaryLabels[r]||t.rowLabels?.[r]||r):(t.rowLabels?.[r]||r);
    return `<tr data-grid-row="${r}" class="${count&&count<cols.length?'is-paired-warn':''}"><td class="prism-rn ${isSummary?'is-summary-rn':''}" data-prow-ctx="${r}" data-prow-sel="${r}" ${canRenameRow?`data-prow-rename="${r}" title="点击选中第 ${r} 行 · 双击改名"`:`title="点击选中第 ${r} 行"`}>${rowEditing?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="row:${r}" value="${esc(t.rowLabels?.[r]||r)}">`:`<span class="pux-rn-num">${esc(rowLabelTxt)}</span>${isSummary?'':`<button class="pux-row-del" type="button" data-pcmd="removeRowAt" data-arg="${r}" title="删除第 ${r} 行" ${t.rowCount<=1?'disabled':''}>×</button>`}`}</td>${values.map((cell,i)=>{
      const id=r+':'+i,raw=cell?.value??'',shown=cell?fmtCell(cell.value,unit):'';
      const inRange=r>=rg.rMin&&r<=rg.rMax&&i>=rg.cMin&&i<=rg.cMax;
      const isActive=r===rg.anchor.r&&i===rg.anchor.c;
      const isEdit=isActive&&ui.sel.editing;
      const selCls=[
        inRange?'is-in-range is-selected':'',
        inRange&&r===rg.rMin?'sel-top':'',
        inRange&&r===rg.rMax?'sel-bottom':'',
        inRange&&i===rg.cMin?'sel-left':'',
        inRange&&i===rg.cMax?'sel-right':'',
        isActive&&rg.multi?'is-active-cell':'',
        isEdit?'is-editing':'',
      ].filter(Boolean).join(' ');
      const tip=cell?[
        raw!==shown?`原始值：${raw}`:'',
        cell.excluded?'已排除（不参与统计）':'',
        cell.excludedReason?`备注：${cell.excludedReason}`:'',
        cell.sourceRef?.imageFile?`来源：${cell.sourceRef.imageFile}${cell.sourceRef.roiId?' · '+cell.sourceRef.roiId:''}`:''
      ].filter(Boolean).join(' · '):'';
      const fh=r===rg.rMax&&i===rg.cMax&&!ui.sel.editing?'<span class="prism-fill-handle" data-pfill-handle="1" title="拖动以自动填充"></span>':'';
      return `<td class="prism-cell ${cell?.excluded?'is-excluded':cell?'':'is-empty'} ${selCls}" id="pctd-${id}" data-pcell-td="${id}" data-pcell-ctx="${id}"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-cell-input ${typeof cell?.value==='number'?'is-formatted-num':''}" id="pc-${id}" data-pcell="${id}" data-raw="${esc(raw)}" data-unit="${esc(unit)}" value="${esc(shown)}" ${isEdit?'':'readonly'} ${tip?`title="${esc(tip)}"`:''}>${fh}</td>`;
    }).join('')}<td class="pux-col-add-spacer"></td></tr>`;
  }
  function windowRows(t,wrap,rg,pinned=0,retained){
    const large=t.rowCount>150;
    const top=large&&wrap?.dataset?.table===t.tableId?Math.min(t.rowCount,Math.floor(wrap.scrollTop/rowHeight)):0;
    const first=Math.max(1,top-bufferRows),last=large?Math.min(t.rowCount,top+bufferRows+Math.ceil((wrap?.clientHeight||800)/rowHeight)):t.rowCount;
    const rows=[];
    function spacer(n){
      if(n>0)rows.push({html:`<tr aria-hidden="true" class="p62-space"><td colspan="${t.columns.length+2}" style="height:${n*rowHeight}px"></td></tr>`});
    }
    function append(r){
      rows.push({r,html:retained?.has(r)?null:gridRow(t,r,rg)});
    }
    if(pinned&&pinned<first){spacer(pinned-1);append(pinned);spacer(first-pinned-1);}
    else spacer(first-1);
    for(let r=first;r<=last;r++)append(r);
    if(pinned>last){spacer(pinned-last-1);append(pinned);spacer(t.rowCount-pinned);}
    else spacer(t.rowCount-last);
    return rows;
  }
  function updateWindow(wrap,t){
    if(!wrap||wrap!==$('p-scroll')||t!==table()||t.rowCount<=150)return;
    const body=wrap.querySelector('tbody'),focus=document.activeElement?.closest?.('tr[data-grid-row]');
    const pin=body.contains(focus)?Number(focus.dataset.gridRow):0;
    const key=[Math.floor(wrap.scrollTop/rowHeight),wrap.clientHeight,pin].join('/');
    if(key===wrap.dataset.windowKey)return;
    wrap.dataset.windowKey=key;
    const rows=windowRows(t,wrap,selRange(t),pin,new Set(visibleRows(t)));
    const keep=new Set(rows.map(row=>row.r));
    for(const tr of [...body.children]){
      if(tr.classList.contains('p62-space')||(tr.dataset.gridRow&&!keep.has(+tr.dataset.gridRow)))tr.remove();
    }
    let cursor=body.firstElementChild;
    for(const row of rows){
      if(row.r&&Number(cursor?.dataset.gridRow)===row.r)cursor=cursor.nextElementSibling;
      else if(cursor)cursor.insertAdjacentHTML('beforebegin',row.html);
      else body.insertAdjacentHTML('beforeend',row.html);
    }
  }
  function revealRow(t,r){
    const wrap=$('p-scroll');
    if(!wrap||t.rowCount<=150)return;
    const head=wrap.querySelector('thead').offsetHeight;
    const y=(r-1)*rowHeight;
    if(y<wrap.scrollTop)wrap.scrollTop=y;
    else if(y+head+rowHeight>wrap.scrollTop+wrap.clientHeight)wrap.scrollTop=y+head+rowHeight-wrap.clientHeight;
    updateWindow(wrap,t);
  }
  function visibleRows(t){
    return t.rowCount<=150?Array.from({length:t.rowCount},(_,i)=>i+1):
      Array.from($('p-scroll')?.querySelectorAll?.('[data-grid-row]')||[],tr=>+tr.dataset.gridRow);
  }
  function dataView(t){
    const l=t.layout,cols=t.columns,groups=l.groups||l.columns||l.ySeries,ex=[],unit=t.source?.unit||'';
    const isSummary=t.entryFormat==='mean_sd_n';
    const isCount=t.kind==='contingency';
    const rg=selRange(t),curCell=cellAt(t,rg.anchor.r,rg.anchor.c);
    const exRow=(r,i,cell)=>ex.push({label:`${cols[i][1]} · 第 ${r} 行`,val:fmtCell(cell.value,unit),raw:cell.value,arg:`${r}:${i}`});
    if(t.excludedCount)cols.forEach(([cid],i)=>{
      for(const [r,cell] of Object.entries(l.cells[cid]))if(cell.excluded)exRow(r,i,cell);
    });
    const grid=windowRows(t,$('p-scroll'),rg).map(row=>row.html).join('');
    const colRenaming=(scope,idx,sub)=>ui.renaming?.scope==='col'&&ui.renaming.kind===scope&&ui.renaming.index===idx&&(sub==null||ui.renaming.sub===sub);
    const groupHeader=l.groups?`<tr class="prism-group-row"><th class="prism-rn-hd is-select-all" data-pselect-all="1" title="全选表格"></th>${groups.map((g,i)=>
      `<th class="pux-editable-th is-col-sel ps62-draggable-th" colspan="${g.subcolumns.length}" data-pgrp-sel="${i}" data-pcol-drag="${i}" data-pcol-ctx="grp:${i}" data-pcmd-dbl="renameStart:col:grp:${i}" title="${esc(g.name)}（单击选整组 · 双击改名 · 水平拖动排序）">${
        colRenaming('grp',i)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:grp:${i}" value="${esc(g.name)}">`:
        `<span>${esc(g.name)}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="grp:${i}" title="列操作">⋯</button>`}</th>`).join('')}
      <th class="pux-col-add" rowspan="2"><button class="pux-col-add-btn" type="button" data-pcmd="more" title="新增组">＋ 新增组</button></th></tr>`:'';
    const subHeader=`<tr class="${l.groups?'prism-sub-row':''}"><th class="prism-rn-hd ${l.groups?'':'is-select-all'}" ${l.groups?'':'data-pselect-all="1" title="全选表格"'}>${l.groups?'行':isCount?'处理组':isSummary?'汇总项':''}</th>${cols.map((c,i)=>{
      if(l.groups){
        const gi=groups.findIndex(g=>g.groupId===c[2]),si=groups[gi].subcolumns.findIndex(s=>s.subcolumnId===c[0]);
        return `<th class="pux-editable-th is-col-sel" data-pcol-sel="${i}" data-pcol-ctx="sub:${gi}:${si}" title="${esc(c[1])}（单击选整列 · 双击改名）">${
          colRenaming('sub',gi,si)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:sub:${gi}:${si}" value="${esc(c[1])}">`:
          `<span>${esc(c[1])}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="sub:${gi}:${si}" title="子列操作">⋯</button>`}</th>`;
      }
      if(l.xColumn&&i===0)return `<th class="prism-x-col is-col-sel" data-pcol-sel="${i}" title="单击选中 X 轴整列">${esc(c[1])}</th>`;
      const gi=l.xColumn?i-1:i;
      return `<th class="pux-editable-th is-col-sel ps62-draggable-th" data-pcol-sel="${i}" data-pcol-drag="${gi}" data-pcol-ctx="grp:${gi}" title="${esc(c[1])}（单击选整列 · 双击改名 · 水平拖动排序）">${
        colRenaming('grp',gi)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:grp:${gi}" value="${esc(c[1])}">`:
        `<span>${esc(c[1])}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="grp:${gi}" title="列操作">⋯</button>`}</th>`;
    }).join('')}${l.groups?'':`<th class="pux-col-add"><button class="pux-col-add-btn" type="button" data-pcmd="more" title="新增组/列">＋ 新增组</button></th>`}</tr>`;
    const outlierBar=ex.length?`<div class="pux-outlier-bar" id="p-outlier-bar"><span>已排除 ${ex.length} 个异常值（不参与统计与绘图）</span>
      <span class="pux-outlier-actions"><button class="pux-outlier-link" type="button" data-pcmd="outlierPop">${ui.outlierOpen?'收起清单 ▴':'查看清单 ▾'}</button>
      <button class="pux-outlier-link" type="button" data-pcmd="restoreAll">全部恢复</button></span></div>
      ${ui.outlierOpen?`<div class="pux-ctx-menu" style="position:relative;margin:4px 14px 6px;box-shadow:var(--shadow-sm);max-width:none">
        ${ex.map(x=>`<div class="pux-ctx-item"><span class="pux-outlier-val">${esc(x.label)} · ${esc(x.val)}</span>${pbtn('restore','恢复','secondary',x.arg)}</div>`).join('')}
      </div>`:''}`:'';
    const modeChip=isSummary?'<span class="prism-chip ps62-table-badge">汇总直录 · Mean + SD + N</span>':(isCount?'<span class="prism-chip ps62-table-badge">列联表 · 非负整数频数</span>':'');
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+
      '<span class="pux-tb-divider"></span>'+
      pbtn('modal','同步第 1 步','secondary','import')+
      pbtn('modal','导入 Excel/CSV','secondary','importExcel')+
      pbtn('modal','粘贴 Excel','secondary','paste')+modeChip+
      `<span class="prism-tb-sel-stats" id="p-sel-stats-wrap">${selectionStatsHtml(t,rg)}</span>`);
    const tbRight=zone(
      pbtn('exclude',curCell?.excluded?'恢复':'排除','ghost','',!curCell,'将当前选中值标为异常值或恢复')+
      pbtn('new','生成图','ghost','graph')+
      pbtn('new','运行分析','primary','analysis'));
    const body=`${sourceNotice(t)}${outlierBar}<div class="prism-grid-wrap" id="p-scroll" data-table="${esc(t.tableId)}"><table class="prism-grid ${isSummary?'is-summary-grid':''} ${isCount?'is-contingency-grid':''}"><thead>${groupHeader}${subHeader}</thead><tbody>${grid}
      ${isSummary?'':`<tr class="pux-row-add"><td colspan="${cols.length+2}"><button class="pux-row-add-btn" type="button" data-pcmd="row">＋ 新增一行</button></td></tr>`}</tbody></table></div>`;
    return [tbLeft,tbRight,body,''];
  }
  function resultTable(title,rows,labels,rowLabelMapper=null){
    if(!rows?.length)return '';
    const keys=Object.keys(labels);
    const numCols=new Set(keys.filter(k=>NUMERIC_COL_KEYS.has(k)||rows.some(r=>typeof r[k]==='number')));
    return `<section class="prism-result-card"><div class="prism-result-hd">${esc(title)}</div><div class="prism-result-table-wrap"><table class="prism-result-table"><thead><tr>${keys.map(k=>`<th${numCols.has(k)?' class="num"':''}>${labels[k]}</th>`).join('')}</tr></thead><tbody>
      ${rows.map(r=>`<tr class="${r.reject?'is-significant':''}">${keys.map(k=>{
        const raw=r[k];
        const shown=k==='method'?methodLabel(raw):(typeof raw==='boolean'?(raw?'是':'否'):(r.rowLabel==='method'&&k==='stat'?methodLabel(raw):(k==='rowLabel'&&rowLabelMapper?rowLabelMapper(raw):fmtStat(raw,k,r.rowLabel))));
        const tip=typeof raw==='number'&&Number.isFinite(raw)&&String(raw)!==shown?`title="原始值：${esc(raw.toPrecision(12))}"`:'';
        return `<td${numCols.has(k)||typeof raw==='number'?' class="num"':''}><span class="prism-selectable" ${tip}>${esc(shown)}</span></td>`;
      }).join('')}</tr>`).join('')}</tbody></table></div></section>`;
  }
  function assumptionsCardHtml(as){
    if(!as)return '';
    if(as.passed===true&&!ui.assumpExpanded){
      return `<section class="ps62-assump-card is-ok is-collapsed" data-assumptions-card="1">
        <button type="button" class="ps62-assump-pill-btn" data-pcmd="toggleAssump" aria-expanded="false">
          <span class="ps62-assump-pill-main">✓ 数据前提良好（Shapiro-Wilk · Levene）</span>
          <span class="ps62-assump-pill-act">展开详情 ▾</span>
        </button>
      </section>`;
    }
    const stateCls=as.passed===true?'is-ok':(as.passed===false?'is-warn':'is-na');
    const stateTxt=as.passed===true?'前提良好 ✓':(as.passed===false?'建议关注 ⚠':'样本不足');
    const normChips=(as.normality||[]).map(r=>{
      const cls=r.passed===true?'is-ok':(r.passed===false?'is-warn':'is-na');
      const icon=r.passed===true?'✓':(r.passed===false?'⚠':'—');
      const detail=r.pValue!=null?`P = ${fmtP(r.pValue)}`:(r.notice||'—');
      return `<span class="ps62-assump-chip ${cls}" title="n=${r.n}${r.W!=null?' · W='+Number(r.W).toFixed(3):''}">${icon} ${esc(r.name||r.groupId)} · ${esc(detail)}</span>`;
    }).join('');
    const lev=as.levene;
    const levHtml=lev?`<span class="ps62-assump-chip ${lev.passed===true?'is-ok':(lev.passed===false?'is-warn':'is-na')}">Levene (${esc(lev.method||'Brown–Forsythe')}) · ${lev.pValue!=null?`P = ${fmtP(lev.pValue)}`:'—'}</span>`:'';
    const collapseBtn=as.passed===true?`<button type="button" class="ps62-assump-collapse-btn" data-pcmd="toggleAssump" aria-expanded="true">收起 ▴</button>`:'';
    return `<section class="ps62-assump-card ${stateCls}" data-assumptions-card="1">
      <div class="ps62-assump-hd"><strong>数据前提体检（Shapiro-Wilk 正态性 · Levene 方差齐性）</strong><span class="ps62-assump-hd-right"><span class="ps62-assump-badge ${stateCls}">${stateTxt}</span>${collapseBtn}</span></div>
      <div class="ps62-assump-chips">${normChips}${levHtml}</div>
      ${as.recommendation?`<p class="ps62-assump-rec">${esc(as.recommendation)}</p>`:''}
    </section>`;
  }
  function analysisView(t,a){
    const test=ui.test||({column:'ttest_independent',contingency:'contingency_test',grouped:'two_way_anova',xy:'linear_regression'})[t.kind];
    ui.test=test;
    const p=ui.params,gs=Object.fromEntries(t.columns.map(c=>[c[2],c[3]]));
    const fit=['four_pl','linear_regression'].includes(test);
    const directional=['ttest_independent','ttest_welch','ttest_paired','wilcoxon','mann_whitney','contingency_test'].includes(test);
    const bad=k=>!METHODS[k][1].split(' ').includes(t.kind);
    let settings=field('','α',input('alpha',p.alpha??.05,'number'));
    if(directional){
      const curAlt=p.alternative||'two-sided';
      settings+=`<div class="ps62-alt-wrap"><span class="prism-insp-label">假设方向</span><div class="ps62-alt-seg" role="group" aria-label="单双侧检验">
        ${[['two-sided','双侧 (≠)'],['greater','单侧 (>)'],['less','单侧 (<)']].map(([val,lbl])=>`<button type="button" class="${curAlt===val?'is-active':''}" data-pcmd="setAlt" data-arg="${val}">${lbl}</button>`).join('')}
      </div></div>`;
    }
    if(test==='contingency_test'){
      settings+=field('','检验方法',select('method',{auto:'自动（推荐）',fisher:'Fisher 精确检验',chi2:'卡方检验'},p.method||'auto'));
      if((p.method||'auto')!=='fisher')settings+=check('yates','Yates 连续性校正（2×2）',!!p.yates);
    }
    if(test==='one_way_anova')settings+=field('','比较',select('multipleComparison',['none','holm','bonferroni','tukey','dunnett'],p.multipleComparison||'holm'));
    if(test==='welch_anova')settings+=field('','多重校正',select('multipleComparison',{holm:'Holm 校正',bonferroni:'Bonferroni 校正',sidak:'Šídák 校正'},p.multipleComparison||'holm'));
    if(test==='two_way_anova'){
      settings+=field('','比较范围',select('comparisonScope',{within_row:'行内组间比较',main_effect:'主效应比较',both:'行内 + 主效应'},p.comparisonScope||'within_row'));
      settings+=field('','多重校正',select('multipleComparison',{holm:'Holm 校正',bonferroni:'Bonferroni 校正',sidak:'Šídák 校正',tukey:'Tukey 校正',fdr_bh:'FDR (BH)',none:'未校正'},p.multipleComparison||'holm'));
    }
    if(test.endsWith('dunnett')||p.multipleComparison==='dunnett')settings+=field('','对照',select('controlGroupId',gs,p.controlGroupId||Object.keys(gs)[0]));
    if(test==='kruskal_wallis')settings+=field('','Dunn',select('dunnCorrection',['holm','bonferroni'],p.dunnCorrection));
    if(test==='linear_regression')settings+=check('forceOrigin','强制过原点',p.forceOrigin);
    if(test==='four_pl'){
      const cs=p.constraints||{};
      settings+=check('logX','对正浓度 X 取 log10',p.logX!==false)+
        ['bottomFixed','topFixed'].map(k=>field('',k==='bottomFixed'?'下界固定':'上界固定',input(k,p[k],'number'))).join('')+
        `<details class="ps62-subfold" ${Object.values(cs).some(v=>v!=null)?'open':''}><summary>参数约束上下界（可选）</summary>`+
        [['bottomMin','Bottom 下限'],['bottomMax','Bottom 上限'],['topMin','Top 下限'],['topMax','Top 上限'],['hillMin','Hill 下限'],['hillMax','Hill 上限']].map(([ck,cl])=>field('',cl,input('c.'+ck,cs[ck]??'','number'))).join('')+
        `<span class="work-muted">留空表示不约束；固定值须位于约束内。</span></details>`;
    }
    const picks=fit?'selectedYSeriesIds':'selectedGroups';
    if(t.kind!=='contingency'){
      settings+=Object.entries(gs).slice(fit?1:0).map(([id,name])=>check('pick:'+id,name,!p[picks]||p[picks].includes(id))).join('');
    }
    const mcTag=p.multipleComparison&&p.multipleComparison!=='none'?` · ${p.multipleComparison}`:(directional&&p.alternative&&p.alternative!=='two-sided'?` · ${p.alternative==='greater'?'单侧 >':'单侧 <'}`:'');
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+'<span class="pux-tb-divider"></span>'+
      select('test',Object.fromEntries(Object.entries(METHODS).map(([k,[l,kind]])=>[k,l+(bad(k)?'（仅 '+kind+'）':'')])),test,bad)+
      `<span class="prism-chip">α=${esc(p.alpha??0.05)}${esc(mcTag)}</span>`);
    const staleBtn=ui.pending||a?.status==='stale';
    const tbRight=zone(pbtn('run','刷新结果',staleBtn?'secondary is-active':'secondary','',false,'按当前已保存参数重新计算结果')+
      pbtn('methodsOpen','论文描述','secondary','',!a||a.status!=='ok'||ui.pending,staleBtn?'统计结果已过期，请先刷新结果后再生成论文描述':'一键生成中/英文论文 Methods 与 Figure Legend')+
      pbtn('new','生成科研图','primary','graph',!a)+pbtn('insp','参数',!ui.css.insp?'secondary is-active pux-insp-toggle':'ghost pux-insp-toggle'));
    const inspector=sec('分析参数 · '+t.name,settings+pbtn('run','应用参数并重算','primary'))+sec('显著性规则','ns ≥ 0.05 · * < 0.05 · ** < 0.01 · *** < 0.001 · **** < 0.0001');
    if(!a||a.test!==test||ui.pending)return [tbLeft,tbRight,'<div class="prism-empty-state"><h3>准备运行统计分析</h3><p>确认左侧检验方法与右侧参数后点击「重新计算」。</p>'+
      `<div class="pux-tb-zone">${pbtn('run','立即计算','primary')}${fit?pbtn('raw','查看原始散点','secondary'):''}</div></div>`,inspector];
    const h=a.headline;
    const series=a.curveFit?.seriesFits||[];
    const fitRows=series.flatMap(f=>Object.entries(f.parameters).map(([key,stat])=>({series:gs[f.seriesId],key,stat})));
    const pStats=a.curveFit?.parameterStats;
    const pStatRows=pStats?['Bottom','Top','logIC50','HillSlope','IC50'].filter(k=>pStats[k]).map(k=>({param:k,...pStats[k]})):[];
    const pDisplay=h.pValue!=null?fmtP(h.pValue):(h.pFormatted||'—');
    const originTxt=humanObjTitle('analysis',a).includes(t.name)?humanObjTitle('analysis',a):`${humanObjTitle('analysis',a)} · 来自 ${t.name}`;
    const summaryRowsForView=(a.summaryTable||[]).map(r=>{
      if(r.rowLabel==='Between'&&r.effectSize==null&&a.values?.etaSquared!=null){
        return {...r,effectSize:Number(a.values.etaSquared)};
      }
      if(r.stat===undefined&&r.W!=null)return {...r,stat:r.W};
      return r;
    });
    const noticesArr=[...(a.notices||[])];
    if(a.values?.skippedPairs>0&&!noticesArr.some(x=>x.includes('配对'))){
      noticesArr.push(`已跳过 ${a.values.skippedPairs} 个不完整配对，按 ${a.values.completePairs} 对完整样本计算`);
    }
    const noticesBar=noticesArr.length?`<div class="ps4-notice-bar" data-analysis-notices="1">${noticesArr.map(x=>esc(x)).join('<br>')}</div>`:'';
    const isShapiroTable=a.test==='shapiro_wilk'&&summaryRowsForView.some(r=>'W' in r||'notice' in r);
    const isContingency=a.test==='contingency_test';
    const statLabelDisplay=isContingency&&a.values?.method==='fisher'&&a.values?.oddsRatio!=null?`OR = ${fmtStat(a.values.oddsRatio)}`:h.statLabel;
    const orSub=(isContingency&&a.values?.oddsRatio!=null)?`95% CI ${fmtStat(a.values.ci95Low)}–${a.values.ci95High!=null?fmtStat(a.values.ci95High):'∞'}`:'';
    const contingencyTiles=isContingency?[['P 值',pDisplay,'',''],['方法',methodLabel(a.values?.method),'',''],['比值比 OR',a.values?.oddsRatio!=null?fmtStat(a.values.oddsRatio):'—','',orSub],["Cramér's V",a.values?.cramerV!=null?fmtStat(a.values.cramerV):'—','','']]:null;
    const headlineTiles=contingencyTiles||[['P 值',pDisplay,h.pValue!=null?Number(h.pValue).toPrecision(12):'',''],['显著性',h.stars,'',''],['效应量',h.effectSizeLabel,'',''],[a.values?.completePairs!=null?'完整配对 / 跳过':'有效 / 排除',a.values?.completePairs!=null?`${a.values.completePairs} / ${a.values.skippedPairs||0}`:`${t.validCount} / ${t.excludedCount}`,'','']];
    const provMethod=String(a.engineProvenance?.method||'').toLowerCase();
    const headlineCombo=`${h.summary||''} ${statLabelDisplay||''} ${methodLabel(a.test)||''}`.toLowerCase();
    const diagExtra=(a.diagnostics||[]).filter(x=>{
      if(!x||noticesArr.includes(x))return false;
      const lx=String(x).trim().toLowerCase();
      if(!lx)return false;
      if(a.engineProvenance&&(/^(scipy|statsmodels|numpy)\b/.test(lx)||(provMethod&&lx.includes(provMethod)&&lx.length<90)))return false;
      if(headlineCombo.includes(lx))return false;
      return true;
    }).join(' ');
    const diagText=[diagExtra,a.curveFit?.equation||'',a.curveFit?.syx!=null?`R² = ${Number(a.curveFit.rSquared).toFixed(4)} · Sy.x = ${Number(a.curveFit.syx).toFixed(4)} · df = ${a.curveFit.df}`:''].filter(Boolean).join(' · ');
    const body=`<section class="prism-headline ${a.status!=='ok'?'is-err':h.tone==='ns'?'':'is-sig'}"><div class="prism-headline-top"><h3 class="prism-headline-text">${esc(h.summary||'需要重算')} · ${esc(statLabelDisplay)}</h3>
      <span class="ps5-analysis-origin">${esc(originTxt)}</span>
      ${a.engineProvenance?`<span class="prism-chip" title="${esc(JSON.stringify(a.engineProvenance))}">SciPy ${esc(a.engineProvenance.versions.scipy)} · ${esc(a.engineProvenance.method)}</span>`:''}</div><div class="prism-headline-stats">
      ${headlineTiles.map(([k,v,tip,sub])=>
        `<div class="prism-stat-tile"><div class="prism-stat-k">${k}</div><div class="prism-headline-stat" ${tip?`title="精确值：${esc(tip)}"`:''}>${esc(v??'—')}</div>${sub?`<div class="ps62-stat-sub">${esc(sub)}</div>`:''}</div>`).join('')}</div></section>
      ${noticesBar}
      ${assumptionsCardHtml(a.assumptions)}
      ${diagText?`<div class="prism-diag-box">${esc(diagText)}</div>`:''}`+
      (pStatRows.length?resultTable('4PL 拟合参数与 95% 置信区间',pStatRows,{param:'参数',estimate:'估计值',se:'SE',ci95Low:'95% 下限',ci95High:'95% 上限'}):
        series.length?resultTable('拟合参数',fitRows,{series:'系列',key:'参数',stat:'值'}):
        isShapiroTable?resultTable('各组正态性检验（Shapiro–Wilk）',summaryRowsForView,{name:'组别',n:'n',W:'W 统计量',pValue:'P 值',notice:'提示'}):
        resultTable('分析汇总',summaryRowsForView.map(r=>r.rowLabel==='method'?{...r,stat:methodLabel(r.stat)}:r),summaryRowsForView.some(r=>r.ss!=null)?
          {rowLabel:'项目',ss:'SS',df:'df',ms:'MS',stat:'F',pValue:'P 值',effectSize:'效应量'}:{rowLabel:'项目',stat:'估计 / 统计量'},
          raw=>humanSummaryRow(raw,(a.groupSummaries||[]).map(g=>g.name))))+
      resultTable('多重比较',(a.comparisons||[]).map(c=>({...c,groups:(c.rowLabel?c.rowLabel+' · ':'')+(gs[c.groupA]||c.groupA)+' vs '+(gs[c.groupB]||c.groupB),yes:c.reject?'显著':'否'})),{groups:'组对',method:'方法',difference:'差值',stat:'统计量',df:'df',rawPValue:'原始 P',adjustedPValue:'校正 P',stars:'星号',yes:'显著'})+
      resultTable('样本概览',a.groupSummaries,{name:'组',n:'n',excludedN:'排除',mean:'均值',sd:'SD',sem:'SEM',median:'中位数',ci95Low:'95% 下限',ci95High:'95% 上限'});
    return [tbLeft,tbRight,body,inspector];
  }
  function chartChoices(t){
    const ids=t.kind==='xy'?['xy_line_fit']:t.kind==='contingency'?['contingency_bar','grouped_bar_scatter']:
      t.entryFormat==='mean_sd_n'?['bar_only','bar_scatter','scatter_mean']:
      Object.keys(CHARTS).filter(k=>!['xy_line_fit','contingency_bar'].includes(k)&&(t.kind==='grouped'||!k.startsWith('grouped_')));
    const labels=t.kind==='contingency'?{grouped_bar_scatter:'分组频数柱'}:
      t.entryFormat==='mean_sd_n'?{bar_scatter:'均值柱与误差线',scatter_mean:'均值与误差线'}:{xy_line_fit:'XY 数据图'};
    return Object.fromEntries(ids.map(k=>[k,labels[k]||CHARTS[k]]));
  }
  function seriesIds(t){
    return [...new Set(t.columns.slice(t.kind==='xy'?1:0).map(c=>c[2]))];
  }
  function barColorPatch(role,hx){
    const t=table(),st=selected().style;
    const ids=st.chartType==='grouped_bar_scatter'&&t.kind==='grouped'?
      Array.from({length:t.rowCount},(_,i)=>'row:'+(i+1)):seriesIds(t);
    const prop=role==='border'?'borderColor':role==='pointFill'?'pointFillColor':'fillColor';
    return {seriesOverrides:Object.fromEntries(ids.map(id=>[id,{[prop]:hx}]))};
  }
  function plotPatch(prop,value){
    const st=selected().style,ids=seriesIds(table());
    const single=ui.inspectorTarget==='series'&&ui.seriesScope==='single'&&ids.includes(ui.selectedGroupId);
    const pairedLine=st.chartType==='before_after'&&prop.startsWith('line');
    const targets=single&&!pairedLine?[ui.selectedGroupId]:ids;
    return {plotStyles:Object.fromEntries(targets.map(id=>{
      const fields={[prop]:value},key=st.chartType+'/'+id;
      if(prop==='pointsOn'&&value){
        const shape=st.plotStyles?.[key]?.pointShape||st.seriesOverrides?.[id]?.pointShape||st.pointShape;
        if(shape==='none')fields.pointShape='by_group';
      }
      return [key,fields];
    }))};
  }
  function hasRepeatedX(t,ids){
    const cells=t.layout.cells,x=cells[t.columns[0][0]];
    return t.columns.slice(1).some(([cid,,gid])=>{
      const seen=new Set();
      return ids.includes(gid)&&Object.entries(cells[cid]).some(([r,y])=>{
        const v=x[r];
        if(!v||v.excluded||y.excluded||!Number.isFinite(v.value)||!Number.isFinite(y.value))return false;
        if(seen.has(v.value))return true;
        seen.add(v.value);return false;
      });
    });
  }
  function refRows(refs){
    const styles={dashed:'虚线',dotted:'点线',solid:'实线'};
    const notes={log:'对数轴要求正值',range:'超出当前范围',break:'位于断轴区间',axis:'此图无连续 X 轴'};
    const filters=new Map([...String(ui.svg).matchAll(/data-filter-(\d+)="(\w+)"/g)].map(m=>[+m[1],m[2]]));
    return refs.map((r,i)=>{
      const reason=filters.get(i);
      return `<div class="p62-ref" data-ref-reason="${reason||'drawn'}">
        <button type="button" data-pcmd="locateRef" data-arg="${i}" title="${styles[r.style]||''} · 定位线条或载入数值"><i class="w2-refline-swatch" style="background:${esc(r.color)}"></i> ${esc(r.axis.toUpperCase())} = ${esc(r.value)} ${esc(r.label||'')}</button>
        <span>${reason?notes[reason]:'已绘制'}</span>
        <button type="button" data-pcmd="refLineDel" data-arg="${i}" title="删除参考线">×</button></div>`;
    }).join('');
  }
  function graphView(t,g){
    const st=g.style,a=get('analysis',g.analysisId),fits=w.analyses.filter(v=>v.tableId===t.tableId);
    const isCount=t.kind==='contingency';
    const isXY=t.kind==='xy';
    const choices=chartChoices(t);
    const type=st.chartType,aggregate=t.entryFormat==='mean_sd_n';
    const isLine=type==='grouped_line',dist=['box_whisker','violin'].includes(type);
    const pair=type==='before_after',mean=type==='scatter_mean',isBar=type.includes('bar');
    const fitSeries=a?.status==='ok'?(a.curveFit?.seriesFits||[]):[];
    const hasFit=isXY&&fitSeries.length>0,hasBand=hasFit&&fitSeries.some(f=>f.curvePoints?.some(p=>p.low!=null));
    const title=isLine?'线与点':isXY?'点与线':pair?'配对连线':mean?(aggregate?'均值误差':'点与均值'):
      dist?(type==='violin'?'提琴与点':'箱与点'):isCount?'结果列':type==='bar_only'||aggregate?'柱形':'柱与点';
    const barPoints=isBar&&!isCount&&!aggregate&&type!=='bar_only';


    const isBarStrict=st.chartType==='bar_scatter'||st.chartType==='bar_only';
    const isGrouped=!isCount&&st.chartType==='grouped_bar_scatter';
    const zoomLabel=Math.round((ui.zoomMode==='fit'?(ui.fitScale||1):(ui.zoom||1))*100)+'%';
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+
      '<span class="pux-tb-divider"></span>'+
      `<div class="p4-zoom-split" role="group" aria-label="画布缩放">`+
        `<button class="p4-zoom-fit-btn ${ui.zoomMode==='fit'?'is-active':''}" id="p-zoom-fit" type="button" data-pcmd="zoom" data-arg="0" title="自动适应当前窗口">适应</button>`+
        `<button class="p4-zoom-menu-btn ${ui.pop==='zoom'?'is-open':''}" id="p-zoom-menu-trigger" type="button" data-pcmd="popToggle" data-arg="zoom" aria-haspopup="menu" aria-expanded="${ui.pop==='zoom'?'true':'false'}" title="画布缩放选项"><span class="ps4-zoom-pct" id="p-zoom-pct">${zoomLabel}</span><span class="p4-caret" aria-hidden="true">▾</span></button>`+
      `</div>`);
    const darkOn=isDarkPreviewTheme(st);
    const viewActiveTags=[];
    if(darkOn)viewActiveTags.push('暗黑');
    if(ui.grayscalePreview)viewActiveTags.push('黑白');
    if(st.transparentBg)viewActiveTags.push('透明');
    const viewLabel=viewActiveTags.length?`视图 · ${viewActiveTags.slice(0,2).join('/')}`:'视图';
    const tbRight=zone(`<button type="button" class="pux-btn ${viewActiveTags.length?'pux-btn-secondary is-active':'pux-btn-ghost'} p4-pop-btn ${ui.pop==='view'?'is-open':''}" id="p-view-trigger" data-pcmd="popToggle" data-arg="view" aria-haspopup="menu" aria-expanded="${ui.pop==='view'?'true':'false'}" title="画布预览选项（夜间、黑白打印、透明背景、论文描述）">${viewActiveTags.length?'<i class="p4-active-dot" aria-hidden="true"></i>':''}<span>${esc(viewLabel)}</span><span class="p4-caret" aria-hidden="true">▾</span></button>`+
      pbtn('modal','拼版','secondary','add',false,'加入多图拼版')+
      `<button type="button" class="btn btn-primary pux-btn-primary prism-export-trigger" id="p-export-trigger" data-pcmd="exportMenu" aria-haspopup="menu">导出 ▾</button>`+
      pbtn('insp','样式','ghost pux-insp-toggle'));
    const curPalObj=currentPalette(st);
    const seenCols=new Map();
    for(const c of t.columns){if(isXY&&c[0]===t.columns[0][0])continue;if(!seenCols.has(c[2]))seenCols.set(c[2],c[3]);}
    const origGids=[...seenCols.keys()];
    const namesById=Object.fromEntries(seenCols.entries());
    const orderedGids=[...(st.groupOrder||[]).filter(id=>seenCols.has(id)),...origGids.filter(id=>!(st.groupOrder||[]).includes(id))];
    const hiddenSet=new Set(st.hiddenGroups||[]);
    const dividerSet=new Set(st.groupDividers||[]);
    const selGid=ui.selectedGroupId&&seenCols.has(ui.selectedGroupId)?ui.selectedGroupId:(orderedGids[0]||null);
    const selGname=selGid?(namesById[selGid]||'该组'):'该组';
    const isSingle=ui.inspectorTarget==='series'&&ui.seriesScope==='single'&&!!selGid&&!isGrouped;
    const plotKey=type+'/'+selGid;
    const local=st.plotStyles?.[plotKey]||{};
    const ov={...st.seriesOverrides?.[selGid],...local};
    const pxKey=k=>isSingle?`sr.${k}`:`s.${k}`;
    const noticesList=[...(g.notices||[])];
    if(g.warning&&!noticesList.length)noticesList.push(g.warning);
    const noticeHtml=noticesList.length?`<div class="ps4-notice-bar">${noticesList.map(x=>esc(x)).join('<br>')}</div>`:'';
    const quickDotRow=(role,curVal)=>`<span class="ps4-color-controls">${quickColors(st).map(hx=>`<button type="button" class="ps4-hex-dot" data-pcmd="quickColor" data-arg="${esc(role+':'+hx+':'+(isSingle?selGid:''))}" style="background:${hx}" title="${hx}" aria-label="${hx}"></button>`).join('')}<button type="button" class="ps4-mini-swatch ${curVal==='#FFFFFF'?'is-white':''}" data-pcmd="pickRoleColor" data-arg="${esc(role+':'+(isSingle?selGid:''))}" style="background:${esc(/^#[0-9a-f]{6}$/i.test(curVal||'')?curVal:'#FFFFFF')}" title="自定义颜色"></button></span>`;

    const curChartLabel=choices[st.chartType]||CHARTS[st.chartType]||st.chartType;
    const chartTypeTriggerHtml=field('','图表类型',`<button type="button" class="p4-trigger-pill ${ui.pop==='chartType'?'is-open':''}" id="p-charttype-trigger" data-pcmd="popToggle" data-arg="chartType" aria-haspopup="dialog" aria-expanded="${ui.pop==='chartType'?'true':'false'}" title="切换图表类型"><span class="p4-trigger-main"><svg class="ps4-type-glyph p4-inline-glyph" viewBox="0 0 24 18" aria-hidden="true">${TYPE_GLYPHS[st.chartType]||''}</svg><span class="truncate">${esc(curChartLabel)}</span></span><span class="p4-caret" aria-hidden="true">▾</span></button>`);
    const palTriggerHtml=`<div class="p4-pal-trigger-wrap"><button type="button" class="p4-trigger-pill p4-pal-trigger ${ui.pop==='palette'?'is-open':''}" id="p-palette-trigger" data-pcmd="popToggle" data-arg="palette" aria-haspopup="dialog" aria-expanded="${ui.pop==='palette'?'true':'false'}" title="展开配色方案二级菜单或新建自定义配色"><span class="p4-pal-trigger-left"><span class="p4-pal-trigger-k">配色</span><span class="p4-pal-trigger-name">${esc(paletteName(type,st.palette,curPalObj))}</span></span><span class="p4-pal-trigger-right">${palettePreview(type,curPalObj,aggregate)}<span class="p4-caret" aria-hidden="true">▾</span></span></button></div>`;
    const tplCount=state.userPresets?.graphTemplates?.length||0;
    const styleTplTriggerHtml=`<div class="p4-styletpl-wrap"><button type="button" class="p4-trigger-pill p4-styletpl-trigger ${ui.pop==='styleTpl'?'is-open':''} ${ui.styleClipboard?'has-active':''}" id="p-styletpl-trigger" data-pcmd="popToggle" data-arg="styleTpl" aria-haspopup="menu" aria-expanded="${ui.pop==='styleTpl'?'true':'false'}" title="样式刷与跨项目图表模板库"><span class="p4-trigger-main"><span>样式与模板</span>${ui.styleClipboard?'<span class="p4-mini-badge is-accent">已复制样式</span>':(tplCount?`<span class="p4-mini-badge">${tplCount} 套模板</span>`:'')}</span><span class="p4-caret" aria-hidden="true">▾</span></button></div>`;
    const grpListHtml=`<div class="ps4-fold"><button type="button" class="ps4-fold-hd" data-pcmd="toggleGroupFold"><span>组顺序与显隐 (${orderedGids.length})</span><span>${ui.groupFoldOpen?'▾':'▸'}</span></button>
      ${ui.groupFoldOpen?`<div class="ps4-grp-list">${orderedGids.map((id,idx)=>`<div class="ps4-grp-row ${hiddenSet.has(id)?'is-hidden':''}">
        <span class="ps4-grp-name" title="${esc(namesById[id])}">${esc(namesById[id])}</span>
        <button type="button" class="ps4-grp-act" data-pcmd="grpMove" data-arg="${esc(id+':-1')}" ${idx===0?'disabled':''} title="前移">↑</button>
        <button type="button" class="ps4-grp-act" data-pcmd="grpMove" data-arg="${esc(id+':1')}" ${idx===orderedGids.length-1?'disabled':''} title="后移">↓</button>
        <button type="button" class="ps4-grp-act ${hiddenSet.has(id)?'is-on':''}" data-pcmd="grpHide" data-arg="${esc(id)}" title="${hiddenSet.has(id)?'显示':'隐藏'}">${hiddenSet.has(id)?'显':'隐'}</button>
        ${idx>0&&!isXY&&!isLine&&!isCount?`<button type="button" class="ps4-grp-act ${dividerSet.has(id)?'is-on':''}" data-pcmd="grpDivider" data-arg="${esc(id)}" title="左侧加/去分组虚线">¦</button>`:''}
      </div>`).join('')}</div>`:''}</div>`;

    const selPalIdx=Math.max(0,origGids.indexOf(selGid));
    const selResolved=resolveSeriesColors({...st,seriesOverrides:{[selGid]:ov}},selPalIdx,selGid,selGname,origGids[0]===selGid);
    const curFillVal=selResolved.fillColor;
    const curBorderVal=isSingle?selResolved.borderColor:(st.barBorderColor||'#172033');
    const curPtFillVal=selResolved.pointFillColor;
    const curPatternVal=isSingle?(ov.pattern||st.barPattern||'none'):(st.barPattern||'none');
    const curBorderStyle=isSingle?(ov.borderStyle||st.barBorderStyle||'solid'):(st.barBorderStyle||'solid');
    const curBorderWidth=isSingle?(ov.borderWidth??st.barStrokeWidth??1.5):(st.barStrokeWidth??1.5);
    const curFillOp=isSingle?(ov.fillOpacity??(st.barFillOpacity!==.85 ? st.barFillOpacity : curPalObj.lineColors ? .94 : .32)??0.85):(st.barFillOpacity??0.85);
    const curPtShape=isSingle?(ov.pointShape||st.pointShape):(st.pointShape);
    const curPtSize=isSingle?(ov.pointSize??st.pointSize??3.6):(st.pointSize??3.6);
    const curPtOp=isSingle?(ov.pointOpacity??st.pointOpacity??0.85):(st.pointOpacity??0.85);
    const curPtBw=isSingle?(ov.pointBorderWidth??st.pointBorderWidth??0.8):(st.pointBorderWidth??0.8);
    const curEbW=isSingle?(ov.errorBarWidth??st.errorBarWidth??1.4):(st.errorBarWidth??1.4);

    const seriesFocusBanner=!isGrouped&&selGid?`
      <div class="ps4-mode-banner is-selector"><label class="ps4-series-pick-label" for="p-series-select">${isCount?'结果列':isLine||isXY?'当前系列':'当前组'}</label><select id="p-series-select" class="ps4-series-select" data-pfield="selectedSeries" aria-label="选择当前编辑分组">${orderedGids.map(gid=>{const hasOv=!!(st.seriesOverrides?.[gid]||st.plotStyles?.[type+'/'+gid]);return `<option value="${esc(gid)}" ${gid===selGid?'selected':''}>${esc(namesById[gid]||gid)}${hasOv?' *':''}</option>`;}).join('')}</select>${Object.keys(ov).length?'<span class="ps4-override-tag">已独立</span>':''}${ui.inspectorTarget==='series'?'<button type="button" class="ps4-mode-back" data-pcmd="inspMode" data-arg="chart">概览</button>':''}</div>
      <div class="ps4-seg ps62-scope-seg" role="group" aria-label="修改作用域">
        <button type="button" class="${isSingle?'is-active':''}" data-pcmd="seriesScope" data-arg="single">${isCount?'仅此结果列':isLine||isXY?'仅此系列':'仅此组'}</button>
        <button type="button" class="${!isSingle?'is-active':''}" data-pcmd="seriesScope" data-arg="all">${isCount?'全部结果列':isLine||isXY?'全部系列':'全部组'}</button>
      </div>
      ${isSingle&&isBar&&Object.keys(ov).length?`<div>${pbtn('resetSeriesOverride','清除该组独立覆写','ghost',selGid)}</div>`:''}`:'';

    const curTab=['overview','series','axes','sig'].includes(ui.inspectorTab)?ui.inspectorTab:'overview';
    const tabBar=`<div class="ps62-insp-tabs" role="tablist" aria-label="图表样式分类">
      ${[['overview','概览'],['series',title],['axes','轴与字'],['sig','显著性']].map(([k,lbl])=>`<button type="button" role="tab" aria-selected="${curTab===k?'true':'false'}" class="ps62-insp-tab ${curTab===k?'is-active':''}" data-pcmd="inspTab" data-arg="${k}">${lbl}</button>`).join('')}
    </div>`;

    const fitOptions=(hasBand&&st.showFittedCurve!==false?check('s.showCiBand','95% 置信带',st.showConfidenceBand!==false&&st.showCiBand!==false):'')+
      (hasFit?check('s.showFitSummary',a.test==='four_pl'?'IC50 与 R²':'公式与 R²',st.showFitSummary!==false):'');
    const secOverview=sec('整图概览',
      field('','全图字体',fontSelectHtml('s.fontFamily',st.fontFamily||'Arial'))+
      (st.legendOn?field('','图例位置',legSelectHtml('s.legendPosition',st.legendPosition||'top_right')):'')+
      field('','画布比例',select('s.aspectPreset',{compact_sci:'紧凑发表',standard:'标准',wide:'宽幅'},st.aspectPreset||'standard'))+
      field('','关联分析',select('analysisId',{'':'无分析',...names(fits,'analysisId')},g.analysisId))+
      chartTypeTriggerHtml+
      (isCount?check('s.stackedPercent','100% 堆叠百分比柱状图',!!st.stackedPercent)+(!st.stackedPercent?check('s.stackedFrequency','堆叠频数柱状图',!!st.stackedFrequency):''):'')+
      (isBarStrict?field('','方向',select('s.barOrientation',{vertical:'纵向柱状图',horizontal:'水平横柱图'},st.barOrientation||'vertical')):'')+
      (hasFit?`<div class="ps62-check-pair">${fitOptions}</div>`:'')+
      palTriggerHtml+
      `<div class="ps62-check-pair">${check('s.titleVisible','显示主标题',st.titleVisible!==false)}${!isBarStrict?'':check('s.controlWhiteBar','对照白柱黑框',st.controlWhiteBar!==false)}</div>`+
      check('s.transparentBg','透明背景导出（贴深色 PPT 无白块）',!!st.transparentBg)+
      styleTplTriggerHtml);

    const errors={sd:'SD',sem:'SEM',ci95:'95% CI',none:'无'};
    const shapes={by_group:'按组自动',circle:'圆形',square:'方形',triangle:'三角形',diamond:'菱形'};
    const strokes={solid:'实线',dashed:'虚线',dashdot:'点划线',dotted:'点线'};
    const fold=(label,html)=>`<details class="ps62-subfold"><summary>${label}</summary>${html}</details>`;
    const color=(prop,label,value)=>`<div class="ps4-color-row plot-color"><span class="prism-insp-label">${label}</span>
      <span class="ps4-color-controls">${quickColors(st).map(hx=>`<button type="button" class="ps4-hex-dot" data-pcmd="plotColor" data-arg="${prop}:${hx}" style="background:${hx}" title="${hx}" aria-label="${label} ${hx}"></button>`).join('')}
      <button type="button" class="ps4-mini-swatch" data-pcmd="pickPlot" data-arg="${prop}:${esc(value)}" style="background:${esc(value)}" aria-label="自定义${label}" title="自定义${label}"></button></span></div>`;
    const pick=(k,label,values,v)=>field('',label,select('cs.'+k,values,v));
    const range=(k,label,v,min,max,step)=>slider('cs.'+k,label,v,min,max,step);
    const section=(label,html)=>`<div class="plot-block"><strong>${label}</strong>${html}</div>`;
    function nonBarPanel(){
      const shape=ov.pointShape||st.pointShape,pointsOn=ov.pointsOn!==false&&shape!=='none';
      const lineOn=ov.lineOn!==false,err=ov.errorBars||st.errorBars;
      const lineName=pair?'配对连线 · 整图':mean?'均值横线':hasFit?'拟合曲线':isXY?'均值连线':'折线';
      const showLine=!dist&&(!hasFit||!isSingle||fitSeries.some(f=>f.seriesId===selGid));
      const lineEnabled=hasFit?st.showFittedCurve!==false:lineOn;
      const pairColor=pair?resolveSeriesColors({...st,seriesOverrides:{[orderedGids[0]]:{
        ...st.seriesOverrides?.[orderedGids[0]],...st.plotStyles?.[type+'/'+orderedGids[0]]}}},
        origGids.indexOf(orderedGids[0]),orderedGids[0],namesById[orderedGids[0]],true).lineColor:null;
      const lineBlock=showLine?section(lineName,
        (hasFit?check('s.showFittedCurve','显示拟合曲线（整图）',lineEnabled):
          (mean&&!aggregate||isXY)?check('cs.lineOn','显示'+lineName,lineOn):'')+
        (lineEnabled?color('lineColor','线色',pair?pairColor:selResolved.lineColor)+
          range('lineWidth','线宽 pt',ov.lineWidth??ov.borderWidth??st.lineWidth,0.6,4.5,0.1)+
          pick('lineStyle','线型',strokes,ov.lineStyle||ov.borderStyle||curPalObj.lineStyles?.[selPalIdx%4]||st.barBorderStyle)+
          (pair?range('lineOpacity','不透明度',ov.lineOpacity??0.7,0,1,0.05):''):'')+
        (hasFit?`<div class="ps62-check-pair">${fitOptions}</div>`:'')):'';
      const density=dist?section(type==='violin'?'提琴分布':'箱体与须线',
        color('fillColor',type==='violin'?'提琴颜色':'箱体颜色',selResolved.fillColor)+
        color('borderColor','轮廓颜色',selResolved.borderColor)+
        range('fillOpacity','不透明度',ov.fillOpacity??(st.barFillOpacity!==.85 ? st.barFillOpacity : curPalObj.lineColors ? .94 : .32),0,1,0.05)+
        range('widthPct','宽度 %',ov.widthPct??st.barWidthPct,25,95,1)+
        `<div class="ps62-check-pair">${check('cs.showMedian','中位数',ov.showMedian!==false)}${check('cs.showMean','均值标记',!!ov.showMean)}</div>`+
        (type==='box_whisker'?pick('whiskers','须线',{range:'最小值至最大值',none:'不显示'},ov.whiskers||'range'):'')):'';
      const jitter=ov.jitterMode||st.jitterMode;
      const points=aggregate?'':section(isLine||pair?'节点':'原始散点',
        check('cs.pointsOn',isLine||pair?'显示节点':'显示原始点',pointsOn)+
        (pointsOn?((!isLine?color('pointFillColor',pair?'节点色':'点色',selResolved.pointFillColor):'')+
          pick('pointShape','形状',{...shapes,...(shape==='cross'?{cross:'十字'}:{}),...(shape==='hollow_circle'?{hollow_circle:'空心圆'}:{})},shape)+
          range('pointSize','大小',ov.pointSize??st.pointSize,1,10,0.2)+
          (isLine?pick('openMarker','填充',{solid:'实心',open:'白心描边'},(ov.openMarker??(curPalObj.lineColors&&selPalIdx%2))?'open':'solid'):
            range('pointOpacity','点不透明度',ov.pointOpacity??st.pointOpacity,0,1,0.05))+
          (dist||mean?pick('jitterMode','排列',{beeswarm:'蜂群防重叠',random:'随机抖动',aligned:'居中对齐'},jitter)+
            (jitter==='aligned'?'':range('jitterWidth','抖动宽度',ov.jitterWidth??26,0,50,1)) :'')):''));
      const repeated=!isXY||hasRepeatedX(t,isSingle?[selGid]:origGids);
      const errorBlock=(mean||isLine||isXY&&repeated)?section('误差线',
        pick('errorBars','误差类型',errors,err)+(err==='none'?'':
        range('errorBarCapWidth','帽半宽 px',ov.errorBarCapWidth??st.errorBarCapWidth,0,36,1)+
        range('errorBarWidth','误差线宽',ov.errorBarWidth??st.errorBarWidth,0.6,4,0.1)+
        color('errorBarColor','误差线色',ov.errorBarColor||selResolved.lineColor)+
        (isLine&&ov.errorBarColor?pbtn('plotColor','跟随线色','ghost','errorBarColor:'):''))):'';
      return sec(title,seriesFocusBanner+density+lineBlock+points+errorBlock+
        (isSingle&&!pair&&Object.keys(local).length?pbtn('resetPlot','还原本组外观','ghost',plotKey):'')+grpListHtml);
    }
    function barPanel(){
      const pointControls=barPoints?field('','散点形状',select(pxKey('pointShape'),{none:'不显示散点',...shapes,hollow_circle:'空心圆',cross:'十字'},curPtShape))+
        `<div class="ps4-color-row"><span class="prism-insp-label">散点色</span>${quickDotRow('pointFill',curPtFillVal)}</div>`:'';
      const finePoints=barPoints?slider(pxKey('pointSize'),'点大小',curPtSize,1,10,0.2,curPtShape==='none')+
        slider(pxKey('pointOpacity'),'点透明度',curPtOp,0,1,0.05,curPtShape==='none')+
        slider(pxKey('pointBorderWidth'),'点描边',curPtBw,0,3,0.2,curPtShape==='none')+
        (isSingle?'':field('','散点排列',select('s.jitterMode',{beeswarm:'蜂群防重叠',aligned:'居中对齐',random:'确定性随机'},st.jitterMode))+
        field('','散点图层',select('s.scatterLayer',{above:'在柱子上方',below:'在柱子下方'},st.scatterLayer))):'';
      return sec(isSingle?'外观 · 仅「'+selGname+'」':isCount?'频数柱':barPoints?'柱、散点与误差线':'柱与误差线',
        seriesFocusBanner+(isSingle?check('sr.visible','显示该组',ov.visible!==false):'')+
        `<div class="ps4-color-row"><span class="prism-insp-label">填充色</span>${quickDotRow('fill',curFillVal)}</div>`+
        `<div class="ps4-color-row"><span class="prism-insp-label">边框色</span>${quickDotRow('border',curBorderVal)}</div>`+
        pointControls+(isCount||isSingle?'':field('','误差线',select('s.errorBars',errors,st.errorBars)))+
        fold('外观微调（柱宽 / 图案 / 标注 / 描边）',
        (!isSingle&&!isCount?field('','柱顶标注',select('s.dataLabelMode',{none:'无标注',mean:'均值 (Mean)',mean_sd:'均值 ± SD',n:'样本量 (n=X)'},st.dataLabelMode)):'')+
        field('','填充图案',select(pxKey('barPattern'),PATTERNS,curPatternVal))+
        slider(isSingle?'sr.fillOpacity':'s.barFillOpacity','柱透明度',curFillOp,0,1,0.05)+
        (isSingle?'':slider('s.barWidthPct','柱宽 %',st.barWidthPct,25,95,1))+
        slider(isSingle?'sr.borderWidth':'s.barStrokeWidth','边框粗细',curBorderWidth,0,4,0.2)+
        field('','边框线型',select(isSingle?'sr.borderStyle':'s.barBorderStyle',{solid:'实线',dashed:'虚线',dotted:'点线'},curBorderStyle))+
        (isSingle||isCount?'':field('','基线值',input('s.barBaseline',st.barBaseline??0,'number')))+finePoints+
        (isCount?'':(isSingle?'':field('','误差方向',select('s.errorBarDirection',{auto:'自动（柱向上）',up:'仅向上',both:'双向',down:'仅向下'},st.errorBarDirection))+
        slider('s.errorBarCapWidth','帽宽 px',st.errorBarCapWidth,0,36,1))+
        slider(pxKey('errorBarWidth'),'误差线宽',curEbW,0.6,4,0.2)))+grpListHtml);
    }

    const ya=st.yAxis||{},xa=st.xAxis||{};
    const breakBadge=ya.breakEnabled?`${ya.breakFrom??'—'}–${ya.breakTo??'—'}`:'';
    const refsList=Array.isArray(st.referenceLines)?st.referenceLines:[];
    const compactColField=(label,ctrl)=>`<label class="p4-col-field"><span class="p4-col-label">${esc(label)}</span>${ctrl}</label>`;
    const secAxes=sec('坐标轴格式与文字',
      `<div class="p4-two-col-fields">${compactColField('坐标框',select('s.frameStyle',FRAME_STYLES,st.frameStyle||'open_L'))}${isBarStrict&&st.barOrientation==='horizontal'?'':!isXY?compactColField('X 标签旋转',select('s.xAxis.labelAngle',{0:'0° 水平',45:'45° 斜排',90:'90° 竖排'},xa.labelAngle??0)):compactColField('X 轴范围',select('xrange',{auto:'自动',manual:'手动'},ui.xmanual||xa.mode))}</div>`+
      `<div class="p4-two-col-fields">${compactColField('Y 轴刻度',select('s.yAxis.scale',{linear:'线性',log10:'对数 log₁₀',log2:'对数 log₂'},ya.scale||'linear'))}${compactColField('小数位数',select('s.yAxis.tickDecimals',{auto:'自动对齐',0:'0 位整数',1:'1 位 (0.0)',2:'2 位 (0.00)',3:'3 位 (0.000)'},ya.tickDecimals??'auto'))}</div>`+
      field('','Y 轴范围',select('range',{auto:'自动',manual:'手动'},ui.manual||ya.mode))+
      ((ui.manual||ya.mode)==='manual'?['min','max','step'].map(k=>field('',k,input(k,ya[k],'number'))).join('')+pbtn('range','应用 Y 范围','secondary'):'')+
      (isXY?check('logScale','X 轴 log10',xa.logScale)+((ui.xmanual||xa.mode)==='manual'?['xmin','xmax'].map(k=>field('',k,input(k,xa[k==='xmin'?'min':'max'],'number'))).join('')+pbtn('xrange','应用 X 范围','secondary'):''):'')+
      `<div class="p4-two-col-triggers" id="p-refline-box">`+
        `<button type="button" class="p4-trigger-pill p4-slim-trig ${ya.breakEnabled?'has-active':''} ${ui.pop==='axisBreak'?'is-open':''}" id="p-break-trigger" data-pcmd="popToggle" data-arg="axisBreak" aria-haspopup="dialog" aria-expanded="${ui.pop==='axisBreak'?'true':'false'}"><span class="truncate">${ya.breakEnabled?`断轴 ${esc(breakBadge)}`:'断轴设置'}</span><span class="p4-caret" aria-hidden="true">▾</span></button>`+
        `<button type="button" class="p4-trigger-pill p4-slim-trig ${refsList.length?'has-active':''} ${ui.pop==='refLine'?'is-open':''}" id="p-refline-trigger" data-pcmd="popToggle" data-arg="refLine" aria-haspopup="dialog" aria-expanded="${ui.pop==='refLine'?'true':'false'}"><span class="truncate">＋ 参考线${refsList.length?` (${refsList.length})`:''}</span><span class="p4-caret" aria-hidden="true">▾</span></button>`+
      `</div>`+
      (refsList.length?`<div class="w2-refline-list p4-refline-inline-list">${refRows(refsList)}</div>`:'')+
      liveField('s.title','主标题',st.title)+
      liveField('s.xLabel','X 轴标题',st.xLabel)+
      liveField('s.yLabel','Y 轴标题',st.yLabel)+
      `<details class="ps62-subfold"><summary>刻度、网格、字号与图例细节</summary>`+
      slider('s.axisLineWidth','轴线粗细',st.axisLineWidth??1.4,0.5,4,0.1)+
      field('','刻度方向',select('s.tickDirection',TICK_DIRS,st.tickDirection||'out'))+
      slider('s.tickLength','刻度长度',st.tickLength??5,3,12,1)+
      field('','次刻度数',select('s.minorTickCount',{0:'无',1:'1',2:'2',3:'3',4:'4',5:'5',9:'9'},st.minorTickCount??0))+
      check('s.showGrid','显示网格线',st.showGrid)+
      (st.showGrid?field('','网格样式',select('s.gridStyle',{dashed:'虚线',solid:'实线',dotted:'点线'},st.gridStyle||'dashed')):'')+
      `<div class="ps62-check-pair">${check('s.titleBold','标题粗',st.titleBold!==false)}${check('s.axisLabelBold','轴粗',st.axisLabelBold!==false)}</div>`+
      `<div class="ps62-check-pair">${check('s.tickBold','刻度粗',!!st.tickBold)}${check('s.legendBold','图例粗',!!st.legendBold)}</div>`+
      slider('s.titleFontSize','标题字号',st.titleFontSize??18,10,28,1)+
      slider('s.axisLabelFontSize','轴字号',st.axisLabelFontSize??14,9,24,1)+
      slider('s.tickFontSize','刻度字号',st.tickFontSize??12,8,22,1)+
      (isXY?'':slider('s.groupLabelFontSize','组名大小',st.groupLabelFontSize??13,9,24,1))+
      check('s.legendOn','显示图例',st.legendOn)+
      (st.legendOn?field('','图例位置',legSelectHtml('s.legendPosition',st.legendPosition||'top_right','p-s.legendPosition-ax'))+
        (isBar||dist?field('','图例色块',select('s.legendSwatchShape',{square:'正方形',rect:'长方形'},st.legendSwatchShape||'square')):''):'')+
      `</details>`);

    const sigOvs=st.sigOverrides||{};
    const hasSigOvs=Object.keys(sigOvs).length>0;
    const allComps=a?.comparisons||[];
    const curSigFilter=['sig','ctrl'].includes(ui.sigFilter)?ui.sigFilter:'all';
    const ctrlGid=orderedGids[0]||origGids[0]||null;
    const shownComps=allComps.length>6?allComps.filter(c=>{
      if(curSigFilter==='sig')return !!c.reject;
      if(curSigFilter==='ctrl'&&ctrlGid)return c.groupA===ctrlGid||c.groupB===ctrlGid;
      return true;
    }):allComps;
    const sigFilterBar=allComps.length>6?`<div class="p4-sig-filter-bar" role="group" aria-label="筛选比较组对">${[['all',`全部 (${allComps.length})`],['sig','仅显著'],['ctrl','仅对对照']].map(([fk,fl])=>`<button type="button" class="p4-sig-filter-btn ${curSigFilter===fk?'is-active':''}" data-pcmd="sigFilter" data-arg="${fk}">${fl}</button>`).join('')}</div>`:'';
    const directSig=isBarStrict&&st.barOrientation!=='horizontal';
    const note=isXY?(hasFit?'拟合参数与决定系数见「点与线」。曲线不绘制组间显著性括号。':'XY 仅显示观测数据。关联线性回归或四参数拟合后可标注拟合结果。'):
      isLine?'折线图不绘制组间括号。各时间点的比较请查看关联分析，或切换为分组图。':
      isCount?'关联卡方或 Fisher 检验后，图上显示整体 P 值。':'关联含组间比较的有效分析后，可逐对设置显著性标注。';
    const secSig=isXY||isLine||isCount||!allComps.length?sec('统计标注',`<p class="plot-note">${note}</p>`):sec('显著性标注',
      (directSig?field('','标注布局',select('s.sigLayout',{brackets:'括号连线',above_bar:'柱顶直标（无括号）'},st.sigLayout||'brackets'))+
      (st.sigLayout==='above_bar'?field('','柱顶范围',select('s.sigAboveBarScope',{control_only:'仅相对对照组（默认）',all:'全部两两比较'},st.sigAboveBarScope||'control_only')):''):'')+
      field('','标注形式',select('s.bracketStyle',{stars:'仅星号',p_value:'仅 P 值',both:'星号与 P 值'},st.bracketStyle))+
      check('s.showNs','显示 ns 括号',st.showNs)+
      (hasSigOvs?`<div style="margin:4px 0 6px">${pbtn('resetAllSigOverrides','重置全部括号位置与显隐','secondary')}</div>`:'')+
      sigFilterBar+
      `<div class="p4-sig-list">`+
      shownComps.map(c=>{
        const cid=c.comparisonId,sov=sigOvs[cid]||{};
        const vis=(sov.hidden!==true)&&(st.significanceVisibility[cid]??(c.reject||(st.showNs&&c.stars==='ns')));
        const lm=sov.labelMode||'auto';
        const lbl=(c.rowLabel?c.rowLabel+' · ':'')+(namesById[c.groupA]||c.groupA)+' / '+(namesById[c.groupB]||c.groupB)+' '+c.stars+' '+fmtPLabel(c.adjustedPValue);
        const hasOv=sov.dy||sov.hidden||sov.labelMode;
        return `<div class="w2-sig-row">${check('sig.'+cid,lbl,vis)}<span class="w2-sig-actions"><button type="button" class="w2-sig-mini-btn ${lm==='stars'?'is-active':''}" data-pcmd="sigOvMode" data-arg="${esc(cid+':stars')}" title="此括号仅显星号">*</button><button type="button" class="w2-sig-mini-btn ${lm==='p'||lm==='p_value'?'is-active':''}" data-pcmd="sigOvMode" data-arg="${esc(cid+':p')}" title="此括号显示具体 P 值">P</button>${hasOv?`<button type="button" class="w2-sig-mini-btn" data-pcmd="sigOvReset" data-arg="${esc(cid)}" title="恢复此括号默认">↺</button>`:''}</span></div>`;
      }).join('')+
      `</div>`);

    const activePane={overview:secOverview,series:curTab==='series'?(isBar?barPanel():nonBarPanel()):null,axes:secAxes,sig:secSig}[curTab]||secOverview;
    const inspector=tabBar+path()+activePane;
    const body=`<div class="ps4-graph-body-wrap">${sourceNotice(t)}${noticeHtml}<div class="prism-svg-stage prism-canvas-viewport ${ui.zoomMode==='manual'?'is-zoomed':''}" style="position:relative"><div class="prism-paper-canvas ${darkOn?'is-dark-preview':''} ${ui.grayscalePreview?'is-grayscale-preview':''} ${st.transparentBg?'is-transparent-bg':''}">${ui.svg}<div class="prism-direct-overlay" id="p-direct-overlay"></div></div></div></div>`;
    return [tbLeft,tbRight,body,inspector];
  }
  let panelDrag=null;
  function swapPanels(f,from,to){
    const a=f.slots[from],b=f.slots[to];
    if(!a||!b||a.graphId===b.graphId)return;
    return enqueue(async()=>{
      if(ui.id!==f.figureId||selected()!==f)return;
      await updateFig('swap_slots',{slotA:a.slotId,slotB:b.slotId});
      document.querySelector(`[data-panel="${to}"]`)?.focus({preventScroll:true});
    });
  }
  function figureView(f){
    const style=f.labelStyle;
    const graphOpts={'':'空槽'};
    const seenTitle=new Map();
    for(const gr of (w.graphs||[])){
      const base=gr.name||gr.style?.title||gr.graphId;
      seenTitle.set(base,(seenTitle.get(base)||0)+1);
    }
    for(const gr of (w.graphs||[])){
      const base=gr.name||gr.style?.title||gr.graphId;
      const tb=w.tables?.find(x=>x.tableId===gr.tableId);
      graphOpts[gr.graphId]=(seenTitle.get(base)>1&&tb)?`${base}（${tb.name}）`:base;
    }
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+'<span class="pux-tb-divider"></span>'+
      select('preset',PRESETS,f.preset)+`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" ${bind('f.title')} type="text" value="${esc(f.title)}" placeholder="拼版标题">`+select('f.widthMm',{85:'85 mm 单栏',175:'175 mm 双栏',[f.widthMm]:f.widthMm+' mm'},f.widthMm));
    const tbRight=zone(`<button type="button" class="btn btn-primary pux-btn-primary prism-export-trigger" id="p-export-trigger" data-pcmd="exportMenu" aria-haspopup="menu">导出 ▾</button>`+
      `<button type="button" class="pux-btn pux-btn-ghost p4-pop-btn ${ui.pop==='figMore'?'is-open':''}" id="p-fig-more-trigger" data-pcmd="popToggle" data-arg="figMore" aria-haspopup="menu" aria-expanded="${ui.pop==='figMore'?'true':'false'}" title="更多拼版操作">⋯</button>`+
      pbtn('insp','布局','ghost pux-insp-toggle'));
    const slots=f.slots.map((v,i)=>`<div data-panel="${i}" tabindex="0" title="拖动换位，聚焦后按方向键移位" class="prism-fig-slot ps62-fig-slot ${v.graphId?'is-filled':''}"><div class="prism-fig-slot-hd"><span class="prism-fig-label">${esc(v.label)}</span>
      <span class="pux-tb-zone">${pbtn('swap','⇄','ghost pux-btn-icon',i,false,'与下一格交换')}${v.graphId?pbtn('go','编辑','ghost','graph:'+v.graphId)+pbtn('empty','×','ghost pux-btn-icon',v.slotId):''}</span></div>
      <div class="ps62-fig-slot-sel">${select('slot.'+v.slotId,graphOpts,v.graphId)}</div></div>`).join('');
    const body=`<div class="ps62-fig-layout">
      <div class="ps62-fig-slots" data-preset="${esc(f.preset)}">${slots}</div>
      <div class="ps62-fig-preview"><div class="prism-paper-canvas ps62-fig-paper">${ui.svg}</div></div>
    </div>`;
    const figFontOpts={'':'跟随首图字体',...FONT_FAMS};
    const figColField=(lbl,ctrl)=>`<label class="p4-col-field"><span class="p4-col-label">${esc(lbl)}</span>${ctrl}</label>`;
    const inspector=path()+
      sec('拼版比例与字体',
        check('f.equalizeScale','统一子图缩放与字号 (Equalize)',f.equalizeScale!==false)+
        field('','拼版字体',`<select id="p-f.fontFamily" data-pfield="f.fontFamily">${Object.entries(figFontOpts).map(([v,l])=>`<option value="${esc(v)}" ${String(v)===String(f.fontFamily||'')?'selected':''}>${esc(l)}</option>`).join('')}</select>`))+
      sec('拼版尺寸',`<div class="p4-three-col-fields">${['heightMm','gapMm','marginMm'].map((k,i)=>figColField(['高 mm','间距 mm','边距 mm'][i],input('f.'+k,f[k],'number'))).join('')}</div>`)+
      sec('子图角标',
        `<div class="p4-two-col-fields">${figColField('角标大小写',select('l.case',{upper:'大写',lower:'小写'},style.case))}${figColField('角标位置',select('l.position',{'top-left':'左上外','inside-left':'左上内','bottom-right':'右下角'},style.position))}</div>`+
        `<div class="p4-two-col-fields" style="align-items:end">${figColField('字号 pt',input('l.fontSizePt',style.fontSizePt,'number'))}<div style="padding-bottom:4px">${check('l.bold','粗体',style.bold)}</div></div>`);
    return [tbLeft,tbRight,body,inspector];
  }
  function paint(legacy){
    if(!w){$('stage').innerHTML=legacy();return;}
    const t=table(),obj=selected(),vk=viewKey();
    const empty=`<div class="prism-empty-state"><h3>新建 Prism 数据表</h3><p>可直接创建标准表型，或从第 1 步同步已完成的定量结果。</p><div class="pux-tb-zone">${createButtons()}${pbtn('modal','同步第 1 步','primary','import')}</div></div>`;
    let view;
    if(ui.legacy)view=[zone(pbtn('nav','≡','ghost pux-btn-icon')+'<span class="pux-tb-divider"></span><span class="prism-chip">历史记录</span>'),
      zone(''),legacy(),''];
    else if(ui.group==='figure'&&obj)view=figureView(obj);
    else if(!t)view=[zone(pbtn('nav','≡','ghost pux-btn-icon')),'',empty,''];
    else if(ui.group==='analysis')view=analysisView(t,obj);
    else if(ui.group==='graph'&&obj)view=graphView(t,obj);
    else view=dataView(t);
    const [tbLeft,tbRight,body,inspector]=view;
    const offsets=['p-tree','p-insp','p-scroll'].map(id=>[$(id)?.scrollTop||0,$(id)?.scrollLeft||0]);
    if($('p-scroll')?.dataset?.table!==t?.tableId)offsets[2]=[0,0];
    $('stage').innerHTML=`<div id="prism" class="prism-workbench ${Object.values(ui.css).join(' ')}" data-view="${esc(vk)}" style="${Object.values(ui.widths).join(';')}">
      ${nav()}<div class="prism-resizer prism-resizer-left" data-rail="nav"></div>
      <div class="prism-main"><div class="prism-toolbar">${tbLeft}${tbRight}</div>
      ${ui.error?`<div class="error-line" style="margin:6px 14px 0">${esc(ui.error)}</div>`:''}
      <div class="prism-view-body ${ui.group==='analysis'||!t||ui.legacy?'':'is-flush'}">${body}</div></div>
      <div class="prism-resizer prism-resizer-right" data-rail="insp"></div><aside class="prism-inspector"><div class="prism-pane-hd"><span>${({analysis:'分析参数',graph:'图表样式',figure:'拼版布局'})[vk]||'属性'}</span>${pbtn('insp','×','ghost pux-btn-icon','',false,'收起')}</div><div class="prism-insp-scroll" id="p-insp">${inspector}</div></aside>${modal()}${colorPopoverHtml()}${ctxMenu()}</div>`;
    ['p-tree','p-insp','p-scroll'].forEach((id,i)=>{if($(id))[$(id).scrollTop,$(id).scrollLeft]=offsets[i];});
    stopFitObserver();
    const wrap=$('p-scroll'),current=table();
    if(wrap&&current?.rowCount>150){
      wrap.addEventListener('scroll',()=>updateWindow(wrap,current),{passive:true});
      updateWindow(wrap,current);
      if(typeof ResizeObserver==='function'){
        const observer=new ResizeObserver(()=>updateWindow(wrap,current));
        observer.observe(wrap);gridObserver=observer;
      }
    }
    if(ui.renaming){const rn=$('p-rename-input');if(rn){rn.focus();rn.select?.();}}
    lastFitKey='';
    applyAutoFit();
    if(!wrap)attachFitObserver();
    syncDirectOverlay();
    syncCanvasEditorPortal();
    syncPrismPopPortal();
    if(ui.group==='graph')scheduleAutoFit();
    if(ui.canvasEdit){const ce=$('p-canvas-edit');if(ce){suppressFocusEdit=true;try{ce.focus();ce.select?.();}finally{suppressFocusEdit=false;}}}
  }
  function enqueue(fn){
    const rev=epoch;
    queue=queue.then(async()=>{
      if(rev!==epoch||state.scene!=='data')return;
      ui.error='';
      try{await fn();}catch(error){
        if(rev===epoch){ui.error=errorText(error);showError(error);render();}
      }
    });
    return queue;
  }
  async function mutate(method,params,keep=false){
    const rev=epoch;
    const draftKey=method==='prism.graph.update_style'?'graph:'+params.graphId+':'+Object.keys(params.style||{}).join()
      :method==='prism.figure.update'&&params.op==='update_meta'?'figure:'+params.figureId:null;
    let res;
    try{
      if(['prism.table.edit','prism.table.paste','prism.table.exclude','prism.table.structure'].includes(method)
        &&w.analyses.some(a=>a.tableId===params.tableId&&['linear_regression','four_pl'].includes(a.test))){
        params={...params,refit:true};
      }
      res=await call(method,params);
    }catch(error){
      if(draftKey&&rev===epoch){
        failedDrafts.set(draftKey,()=>mutate(method,params,keep));
        syncError=error;
      }
      throw error;
    }
    if(rev!==epoch)return;
    if(draftKey){failedDrafts.delete(draftKey);if(!failedDrafts.size)syncError=null;}
    w=res.workspace;
    if(res.projectSaveStage)state.project.saveStage=res.projectSaveStage;
    if(!keep){ui.pending=false;ui.manual=null;choose(w.activeSelection.group,w.activeSelection.id);}
    if(!selected())choose('table',w.tables[0]?.tableId||null);
    if(ui.group==='graph')ui.svg=res.svg;
    if(ui.group==='table'&&table()){
      ui.row=Math.min(ui.row,Math.max(1,table().rowCount));
      ui.col=Math.min(ui.col,Math.max(0,table().columns.length-1));
      syncSelToLegacy();
    }
    if(ui.group==='figure')await preview();
    if(rev===epoch&&state.scene==='data')render();
    return res;
  }
  const num=k=>$(`p-${k}`)?.value?Number($(`p-${k}`).value):null;
  const val=k=>$('p-'+k)?.value||'';
  const loc=(r=ui.row,i=ui.col)=>({row:r,columnId:table().columns[i][0]});
  function applyLiveGraphDom(key,value){
    const stageEl=$('stage');
    if(!stageEl)return;
    const svg=stageEl.querySelector?.('.prism-paper-canvas svg');
    if(!svg)return;
    const mapRole={'s.title':'chart-title','s.xLabel':'x-axis-title','s.yLabel':'y-axis-title'};
    if(mapRole[key]){
      const node=svg.querySelector?.(`[data-role="${mapRole[key]}"]`);
      if(node)node.textContent=String(value??'');
      return;
    }
    if(key==='s.barFillOpacity'){
      for(const el of (svg.querySelectorAll?.('[data-role="bar"],[data-role="box"]')||[])){
        el.setAttribute('fill-opacity',String(value));
      }
      const pv=$('pv-s-barFillOpacity');if(pv)pv.textContent=Number(value).toFixed(2);
    }else if(key==='s.pointOpacity'){
      for(const el of (svg.querySelectorAll?.('[data-role="point"]')||[])){
        el.setAttribute('fill-opacity',String(value));
        el.setAttribute('stroke-opacity',String(Math.min(1,Number(value)+0.1)));
      }
      const pv=$('pv-s-pointOpacity');if(pv)pv.textContent=Number(value).toFixed(2);
    }else if(key==='s.pointSize'){
      for(const el of (svg.querySelectorAll?.('circle[data-role="point"]')||[])){
        el.setAttribute('r',String(value));
      }
      const pv=$('pv-s-pointSize');if(pv)pv.textContent=Number(value).toFixed(1);
    }else if(key==='s.barStrokeWidth'){
      for(const el of (svg.querySelectorAll?.('[data-role="bar"],[data-role="box"]')||[])){
        el.setAttribute('stroke-width',String(value));
      }
      const pv=$('pv-s-barStrokeWidth');if(pv)pv.textContent=Number(value).toFixed(1);
    }else if(key==='s.titleFontSize'){
      const node=svg.querySelector?.('[data-role="chart-title"]');
      if(node)node.setAttribute('font-size',String(value));
      const pv=$('pv-s-titleFontSize');if(pv)pv.textContent=String(value);
    }else if(key==='s.axisLabelFontSize'){
      for(const role of ['x-axis-title','y-axis-title']){
        const node=svg.querySelector?.(`[data-role="${role}"]`);
        if(node)node.setAttribute('font-size',String(value));
      }
      const pv=$('pv-s-axisLabelFontSize');if(pv)pv.textContent=String(value);
    }else if(key==='s.barWidthPct'){
      const pv=$('pv-s-barWidthPct');if(pv)pv.textContent=String(value);
    }else if(key==='s.errorBarWidth'){
      const pv=$('pv-s-errorBarWidth');if(pv)pv.textContent=Number(value).toFixed(1);
    }else if(key==='s.errorBarCapWidth'){
      const pv=$('pv-s-errorBarCapWidth');if(pv)pv.textContent=String(value);
    }else if(key==='s.lineWidth'){
      const pv=$('pv-s-lineWidth');if(pv)pv.textContent=Number(value).toFixed(1);
    }
  }
  function submitSync(key,job) {
    const rev=epoch;
    pendingSync = pendingSync.then(async()=>{
      if(rev!==epoch)return;
      await job();
      if(rev===epoch){failedDrafts.delete(key);if(!failedDrafts.size)syncError=null;}
    }).catch(error => {
      if(rev===epoch){
        if(error.reason==='user_cancelled'){render();return;}
        failedDrafts.set(key,job);syncError=error;ui.error=error.message;
      }
    });
  }
  async function flushExportStyle() {
    do {
      if (liveTimer) { clearTimeout(liveTimer); graphFlush(); }
      if (figTimer) { clearTimeout(figTimer); figureFlush(); }
      const active = pendingSync;
      await active;
      if (syncError) throw syncError;
      if (active === pendingSync && !liveTimer && !figTimer) return;
    } while (true);
  }
  function scheduleGraphSync(graphId,patch,extra={}){
    if(liveTimer && liveGraphId!==graphId){clearTimeout(liveTimer);graphFlush();}
    liveGraphId=graphId;
    livePatch=mergeStylePatch(livePatch,patch);
    liveExtra={...liveExtra,...extra};
    if(liveTimer)clearTimeout(liveTimer);
    const rev=epoch, origin={projectId:state.project?.projectId,projectSessionId:state.project?.projectSessionId};
    graphFlush=()=>{
      const gid=liveGraphId,payload={...livePatch},mergedExtra={...liveExtra};
      liveTimer=null;livePatch={};liveExtra={};
      if(rev!==epoch||!gid)return;
      submitSync('graph:'+gid+':'+Object.keys(payload).join(),async()=>{
        if(rev!==epoch)return;
        const res=await call('prism.graph.update_style',{graphId:gid,style:payload,...mergedExtra,...origin});
        if(rev!==epoch)return;
        w=res.workspace;
        if(ui.group==='graph'&&ui.id===gid){
          ui.svg=res.svg;
          const canvas=$('stage')?.querySelector?.('.prism-paper-canvas');
          if(canvas){canvas.innerHTML=res.svg+'<div class="prism-direct-overlay" id="p-direct-overlay"></div>';applyAutoFit();syncDirectOverlay();applyCanvasEditHidden(ui.canvasEdit);}
          else if(state.scene==='data')render();
        }
      });
    };
    liveTimer=setTimeout(graphFlush, 180);
  }
  function scheduleFigureTitleSync(figId,title){
    if(figTimer && figLiveId!==figId){clearTimeout(figTimer);figureFlush();}
    figLiveId=figId;figLiveTitle=title;
    if(figTimer)clearTimeout(figTimer);
    const rev=epoch, origin={projectId:state.project?.projectId,projectSessionId:state.project?.projectSessionId};
    figureFlush=()=>{
      const id=figLiveId,val=figLiveTitle;
      figTimer=null;
      if(rev!==epoch||!id)return;
      submitSync('figure:'+id,async()=>{
        if(rev!==epoch)return;
        const res=await call('prism.figure.update',{figureId:id,op:'update_meta',payload:{title:val},...origin});
        if(rev!==epoch)return;
        w=res.workspace;
        if(ui.group==='figure'&&ui.id===id){
          ui.svg=res.svg;
          const canvas=$('stage')?.querySelector?.('.prism-figure-stage .prism-paper-canvas');
          if(canvas)canvas.innerHTML=res.svg;
        }
      });
    };
    figTimer=setTimeout(figureFlush, 220);
  }
  const updateFig=(op,payload)=>mutate('prism.figure.update',{figureId:ui.id,op,payload});
  const style=(patch,extra={})=>{
    let mergedPatch=mergeStylePatch({},patch),mergedExtra={...extra};
    if(liveTimer){
      clearTimeout(liveTimer);
      if(liveGraphId===ui.id){
        mergedPatch=mergeStylePatch(livePatch,patch);
        mergedExtra={...liveExtra,...extra};
        liveTimer=null;livePatch={};liveExtra={};
      }else{
        graphFlush();
      }
    }
    return mutate('prism.graph.update_style',{graphId:ui.id,style:mergedPatch,...mergedExtra},true);
  };
  const struct=(op,payload,tid=table().tableId)=>mutate('prism.table.structure',{tableId:tid,op,payload});
  async function runHistory(kind){
    const res=await call(kind==='redo'?'history.redo':'history.undo',{role:'prism'});
    if(res?.workspace){w=res.workspace;}
    else{w=await call('prism.workspace');}
    if(res?.focus?.group)choose(res.focus.group,res.focus.id||null);
    if(ui.group==='graph'||ui.group==='figure'){
      try{await preview();}catch(e){ui.error=e.message;}
    }
    if(ui.group==='table'&&table()){
      ui.row=Math.min(ui.row,Math.max(1,table().rowCount));
      ui.col=Math.min(ui.col,Math.max(0,table().columns.length-1));
      syncSelToLegacy();
    }
    const rawAct=kind==='redo'?res?.redoneAction:res?.undoneAction;
    toast((kind==='redo'?'已重做':'已撤销')+humanHistoryAction(rawAct));
    render();
    return res;
  }
  async function writeClipboardText(text,ev){
    ui.internalClipboard=text;
    try{if(ev?.clipboardData?.setData){ev.clipboardData.setData('text/plain',text);ev.preventDefault?.();}}catch(_){}
    try{if(typeof navigator!=='undefined'&&navigator.clipboard?.writeText)await navigator.clipboard.writeText(text);}catch(_){}
  }
  async function copyRange(rg,ev){
    const t=table();if(!t)return;
    const tsv=selectionToTsv(t,rg);
    await writeClipboardText(tsv,ev);
    toast(`已复制 ${(rg.rMax-rg.rMin+1)}×${(rg.cMax-rg.cMin+1)} 单元格`);
    return tsv;
  }
  async function clearRange(rg){
    const t=table();if(!t)return;
    const cells=rangeCells(t,rg);
    if(!cells.length)return;
    return mutate('prism.table.exclude',{tableId:t.tableId,cells,action:'clear'},true);
  }
  async function cutRange(rg,ev){
    await copyRange(rg,ev);
    return clearRange(rg);
  }
  async function pasteAtSelection(text,ev){
    const t=table();if(!t)return;
    let payload=text;
    if(payload==null){
      try{payload=ev?.clipboardData?.getData?.('text/plain');}catch(_){}
      if(!payload)try{if(typeof navigator!=='undefined'&&navigator.clipboard?.readText)payload=await navigator.clipboard.readText();}catch(_){}
      if(!payload)payload=ui.internalClipboard||'';
    }
    const rows=parseTabular(payload);
    if(!rows.length){toast('剪贴板为空');return;}
    const rg=selRange(t),anchor={row:rg.rMin,columnId:t.columns[rg.cMin][0]};
    const res=await mutate('prism.table.paste',{tableId:t.tableId,text:payload,anchor,mode:'overwrite',hasHeaderRow:false},true);
    const maxC=Math.max(...rows.map(r=>r.length));
    const end=clampRC(table(),rg.rMin+rows.length-1,rg.cMin+maxC-1);
    ui.sel={anchor:{r:rg.rMin,c:rg.cMin},focus:end,editing:false};
    syncSelToLegacy();
    paintSelectionClasses();
    return res;
  }
  async function insertGroupRelative(gi,offset){
    const t=table();if(!t)return;
    const {gs,type}=groupValues(t);
    const targetIdx=Math.max(0,Math.min(gs.length,gi+offset));
    await struct('add_'+type,{name:uniqueName(gs,'G')});
    const t2=table(),{ids:ids2}=groupValues(t2);
    const newId=ids2[ids2.length-1];
    ids2.splice(ids2.length-1,1);
    ids2.splice(Math.min(targetIdx,ids2.length),0,newId);
    if(type==='group')return struct('reorder_groups',{groupIds:ids2});
    return struct('reorder_groups',{groupIds:ids2});
  }
  async function commitFill(src,target){
    const t=table();if(!t||!target)return;
    const edits=computeFillEdits(t,src,target);
    if(!edits.length)return;
    await mutate('prism.table.edit',{tableId:t.tableId,edits},true);
    ui.sel={anchor:{r:target.rMin,c:target.cMin},focus:{r:target.rMax,c:target.cMax},editing:false};
    syncSelToLegacy();
    paintSelectionClasses();
  }
  function paste(text,mode='overwrite',hasHeaderRow=false){
    ui.modal=null;
    const rg=selRange(table());
    return mutate('prism.table.paste',{tableId:table().tableId,text,anchor:{row:rg.rMin,columnId:table().columns[rg.cMin][0]},mode,hasHeaderRow},true);
  }
  function uniqueName(items,prefix){
    let i=items.length+1;
    while(items.some(v=>v.name===prefix+i))i++;
    return prefix+i;
  }
  function groupValues(t){
    const l=t.layout,gs=l.groups||l.columns||l.ySeries;
    return {gs,ids:gs.map(g=>g.id||g.groupId||g.seriesId),type:l.ySeries?'y_series':'group'};
  }
  function run(){
    const t=table(),test=ui.test,params={...ui.params};
    if(params.selectedGroups?.length===0||params.selectedYSeriesIds?.length===0)throw Error('请选择有效数据组');
    if(test.endsWith('dunnett')||params.multipleComparison==='dunnett')params.controlGroupId=params.controlGroupId||t.columns[0][2];
    return mutate('prism.analysis.run',{analysisId:ui.id,tableId:t.tableId,test,params});
  }
  async function commitRename(spec,rawValue){
    const name=String(rawValue||'').trim();
    ui.renaming=null;
    if(!name){toast('名称不能为空');render();return;}
    const parts=spec.split(':');
    if(parts[0]==='item'){
      const [,k,id]=parts,obj=get(k,id);
      if(!obj||name===(obj.name||obj.title)){render();return;}
      if(k==='table')return mutate('prism.table.structure',{tableId:id,op:'rename_table',payload:{name}},true);
      if(k==='analysis')return mutate('prism.analysis.run',{analysisId:id,action:'rename',name},true);
      if(k==='graph')return mutate('prism.graph.update_style',{graphId:id,action:'rename',name},true);
      if(k==='figure')return mutate('prism.figure.update',{figureId:id,op:'update_meta',payload:{title:name}},true);
    }else if(parts[0]==='row'){
      return struct('rename_row',{rowIndex:Number(parts[1]),label:name});
    }else if(parts[0]==='col'){
      const t=table(),{gs,ids,type}=groupValues(t);
      if(parts[1]==='sub'){
        const i=Number(parts[2]),j=Number(parts[3]);
        return struct('rename_subcolumn',{groupId:ids[i],subcolumnId:gs[i].subcolumns[j].subcolumnId,name});
      }
      const i=Number(parts[2]);
      return struct('rename_'+type,{groupId:ids[i],seriesId:ids[i],name});
    }
    render();
  }
  function showDirectPill(text,clientX,clientY){
    if(typeof document==='undefined'||!document.createElement||!document.body?.appendChild)return;
    let pill=document.getElementById?.('p-direct-pill');
    if(!pill){
      pill=document.createElement('div');
      pill.id='p-direct-pill';
      pill.className='prism-direct-pill';
      document.body.appendChild(pill);
    }
    pill.textContent=text;
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    pill.style.left=`${Math.round(clampNum(clientX,56,vw-56))}px`;
    pill.style.top=`${Math.round(Math.max(28,clientY-14))}px`;
  }
  function hideDirectPill(){
    if(typeof document==='undefined')return;
    document.getElementById?.('p-direct-pill')?.remove?.();
  }
  function svgGeometryInfo(svg){
    if(!svg?.getBoundingClientRect)return null;
    const sr=svg.getBoundingClientRect();
    const vb=(svg.getAttribute?.('viewBox')||'').trim().split(/\s+/).map(Number);
    if(!(sr.width>0)||!(sr.height>0)||vb.length!==4||!(vb[2]>0)||!(vb[3]>0))return null;
    return {sr,vbW:vb[2],vbH:vb[3],sx:sr.width/vb[2],sy:sr.height/vb[3]};
  }
  function syncDirectOverlay(){
    if(typeof document==='undefined')return;
    const canvas=$('stage')?.querySelector?.('.prism-paper-canvas');
    const ov=$('p-direct-overlay');
    if(!canvas||!ov||ui.group!=='graph'||!selected())return;
    const svg=canvas.querySelector?.('svg');
    const geo=svgGeometryInfo(svg);
    if(!svg||!geo){ov.innerHTML='';return;}
    const cr=canvas.getBoundingClientRect?.();
    if(!cr||!(cr.width>0))return;
    const rel=r=>({left:r.left-cr.left,top:r.top-cr.top,width:r.width,height:r.height});
    const parts=[];
    const bars=Array.from(svg.querySelectorAll?.('rect[data-role="bar"]')||[]);
    const isHoriz=selected().style?.barOrientation==='horizontal';
    if(!isHoriz){
      bars.forEach((b,idx)=>{
        const r=rel(b.getBoundingClientRect());
        if(!(r.width>4)||!(r.height>4))return;
        parts.push(`<span class="prism-direct-handle is-bar-edge" data-direct-handle="bar-left" data-bar-idx="${idx}" style="left:${r.left.toFixed(1)}px;top:${r.top.toFixed(1)}px;height:${r.height.toFixed(1)}px" title="左右拖动调整柱宽"></span>`);
        parts.push(`<span class="prism-direct-handle is-bar-edge" data-direct-handle="bar-right" data-bar-idx="${idx}" style="left:${(r.left+r.width).toFixed(1)}px;top:${r.top.toFixed(1)}px;height:${r.height.toFixed(1)}px" title="左右拖动调整柱宽"></span>`);
      });
    }
    // Subtle selection ring strictly in HTML overlay (ZERO rings inside exported SVG!).
    if(ui.inspectorTarget==='series'&&ui.selectedGroupId){
      for(const el of svg.querySelectorAll?.(`[data-role="bar"][data-outcome-id="${ui.selectedGroupId}"],[data-role="bar"][data-group-id="${ui.selectedGroupId}"],[data-role="box"][data-group-id="${ui.selectedGroupId}"],[data-role="violin"][data-group-id="${ui.selectedGroupId}"]`)||[]){
        const rr=rel(el.getBoundingClientRect());
        if(rr.width>2&&rr.height>2){
          parts.push(`<span class="prism-direct-select-ring" style="left:${(rr.left-2).toFixed(1)}px;top:${(rr.top-2).toFixed(1)}px;width:${(rr.width+4).toFixed(1)}px;height:${(rr.height+4).toFixed(1)}px"></span>`);
        }
      }
    }
    const xAxis=svg.querySelector?.('line[data-role="x-axis"]');
    const yAxis=svg.querySelector?.('line[data-role="y-axis"]');
    if(xAxis&&yAxis){
      const xr=rel(xAxis.getBoundingClientRect());
      const yr=rel(yAxis.getBoundingClientRect());
      const xEnd=xr.left+xr.width, yTop=yr.top, yBot=yr.top+yr.height;
      if(ui.inspectorTarget==='axis'){
        parts.push(`<span class="prism-direct-axis-ring" style="left:${xr.left.toFixed(1)}px;top:${(yBot-3).toFixed(1)}px;width:${xr.width.toFixed(1)}px;height:6px"></span>`);
        parts.push(`<span class="prism-direct-axis-ring" style="left:${(xr.left-3).toFixed(1)}px;top:${yTop.toFixed(1)}px;width:6px;height:${yr.height.toFixed(1)}px"></span>`);
      }
      parts.push(`<span class="prism-direct-handle is-axis-x" data-direct-handle="x-axis-end" style="left:${xEnd.toFixed(1)}px;top:${yBot.toFixed(1)}px" title="左右拖动调整 X 轴长度"></span>`);
      parts.push(`<span class="prism-direct-handle is-axis-y" data-direct-handle="y-axis-end" style="left:${xr.left.toFixed(1)}px;top:${yTop.toFixed(1)}px" title="上下拖动调整 Y 轴高度"></span>`);
      parts.push(`<span class="prism-direct-handle is-plot-corner" data-direct-handle="plot-corner" style="left:${xEnd.toFixed(1)}px;top:${yTop.toFixed(1)}px" title="拖动调整坐标系宽高"></span>`);
    }
    const insideLeg=svg.querySelector?.('g[data-role="legend"][data-legend-pos="inside"]');
    if(insideLeg){
      const lr=rel(insideLeg.getBoundingClientRect());
      if(lr.width>10&&lr.height>10){
        parts.push(`<span class="ps4-legend-drag-handle" data-legend-drag="1" style="left:${(lr.left-2).toFixed(1)}px;top:${(lr.top-2).toFixed(1)}px;width:${(lr.width+4).toFixed(1)}px;height:${(lr.height+4).toFixed(1)}px" title="拖动移动图例位置；右键切换或重置位置"></span>`);
      }
    }
    const sigG=svg.querySelector?.('g[data-role="sig-brackets"]');
    if(sigG){
      const singlePaths=Array.from(sigG.querySelectorAll?.('path[data-pair-key]')||[]);
      if(singlePaths.length){
        for(const sp of singlePaths){
          const pk=sp.getAttribute?.('data-pair-key')||'';
          const br=rel(sp.getBoundingClientRect());
          if(pk&&sp.dataset.axis==='x'&&br.height>8){
            parts.push(`<span class="prism-direct-handle is-sig-single-bracket is-horizontal" data-direct-handle="sig-single-bracket" data-pair-key="${esc(pk)}" style="left:${br.left+br.width}px;top:${br.top}px;height:${br.height}px" title="左右拖动微调此括号；右键隐藏或切 P 值"></span>`);
          }else if(pk&&br.width>8){
            parts.push(`<span class="prism-direct-handle is-sig-single-bracket" data-direct-handle="sig-single-bracket" data-pair-key="${esc(pk)}" style="left:${br.left.toFixed(1)}px;top:${(br.top+br.height/2).toFixed(1)}px;width:${br.width.toFixed(1)}px" title="上下拖动微调此括号；右键隐藏或切 P 值"></span>`);
          }
        }
      }else if(sigG.querySelector?.('path')){
        const br=rel(sigG.getBoundingClientRect());
        if(br.width>8&&br.height>4){
          parts.push(`<span class="prism-direct-handle is-sig-bracket" data-direct-handle="sig-bracket" style="left:${br.left.toFixed(1)}px;top:${(br.top+br.height/2).toFixed(1)}px;width:${br.width.toFixed(1)}px" title="上下拖动调整显著性括号高度"></span>`);
        }
      }
    }
    ov.innerHTML=parts.join('');
  }
  function closeBarCtxMenu(){
    barCtxTarget=null;
    if(typeof document==='undefined')return;
    document.getElementById?.('p-bar-ctx-menu')?.remove?.();
    document.getElementById?.('p-bar-ctx-sub')?.remove?.();
  }
  function openBarCtxSubmenu(kind,anchorEl){
    if(typeof document==='undefined'||!document.createElement||!barCtxTarget)return;
    document.getElementById?.('p-bar-ctx-sub')?.remove?.();
    const sub=document.createElement('div');
    sub.id='p-bar-ctx-sub';
    sub.className='ps4-ctx-sub';
    sub.setAttribute?.('role','menu');
    const gid=barCtxTarget.groupId;
    if(kind==='fill'||kind==='border'){
      const prop=kind==='fill'?'fillColor':'borderColor';
      sub.innerHTML=`<div class="ps4-ctx-palette-row">${quickColors(selected().style).map(hx=>`<button type="button" class="ps4-ctx-color-dot" style="background:${hx}" data-pbar-apply="${esc(prop+':'+hx)}" title="${hx}"></button>`).join('')}</div>
        <button type="button" class="prism-export-item" data-pbar-ctx="${kind==='fill'?'color':'borderColorPop'}"><span>自定义${kind==='fill'?'填充':'边框'}色…</span></button>`;
    }else if(kind==='pattern'){
      sub.innerHTML=Object.entries(PATTERNS).map(([k,l])=>`<button type="button" class="prism-export-item" data-pbar-apply="${esc('pattern:'+k)}"><span>${esc(l)}</span></button>`).join('');
    }else if(kind==='point'){
      sub.innerHTML=`<div class="ps4-ctx-palette-row">${quickColors(selected().style).map(hx=>`<button type="button" class="ps4-ctx-color-dot" style="background:${hx}" data-pbar-apply="${esc('pointFillColor:'+hx)}" title="散点色 ${hx}"></button>`).join('')}</div>
        <div class="wb-nb-ctx-sep"></div>
        ${[['circle','实心圆'],['hollow_circle','空心圆'],['square','方形'],['triangle','三角形'],['diamond','菱形'],['none','隐藏散点']].map(([k,l])=>`<button type="button" class="prism-export-item" data-pbar-apply="${esc('pointShape:'+k)}"><span>${esc(l)}</span></button>`).join('')}`;
    }
    document.body?.appendChild?.(sub);
    const ar=anchorEl?.getBoundingClientRect?.()||{right:500,left:300,top:300};
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    const sw=sub.offsetWidth||188,sh=sub.offsetHeight||180;
    sub.style.left=`${Math.round((ar.right+sw+6<=vw)?ar.right+2:Math.max(8,ar.left-sw-2))}px`;
    sub.style.top=`${Math.round(Math.max(8,Math.min(vh-sh-8,ar.top)))}px`;
  }
  function openBarCtxMenu(barNode,clientX,clientY){
    if(typeof document==='undefined'||!document.createElement||!selected())return;
    closeExportMenus();
    const gId=barNode.getAttribute?.('data-outcome-id')||barNode.getAttribute?.('data-group-id')||'';
    const gName=barNode.getAttribute?.('data-outcome-name')||barNode.getAttribute?.('data-group-name')||'此组';
    const palIdx=Number(barNode.getAttribute?.('data-palette-index')||0);
    const barRect=barNode.getBoundingClientRect?.()||{left:clientX,top:clientY,right:clientX+24,bottom:clientY+24,width:24,height:24};
    const hasDiv=(selected().style?.groupDividers||[]).includes(gId);
    barCtxTarget={groupId:gId,groupName:gName,palIdx,barRect:{left:barRect.left,top:barRect.top,right:barRect.right,bottom:barRect.bottom,width:barRect.width,height:barRect.height}};
    const menu=document.createElement('div');
    menu.id='p-bar-ctx-menu';
    menu.className='prism-bar-ctx-menu';
    menu.setAttribute?.('role','menu');
    menu.innerHTML=`<button type="button" class="prism-export-item is-primary-opt" data-pbar-ctx="classicWhite"><span>一键白柱黑框经典对照</span></button>
      <div class="wb-nb-ctx-sep"></div>
      <button type="button" class="prism-export-item" data-pbar-ctx="color" data-pbar-sub="fill"><span>仅改柱子填充色（颜色）</span><span class="wb-nb-ctx-arrow">▸</span></button>
      <button type="button" class="prism-export-item" data-pbar-sub="border"><span>仅改边框颜色</span><span class="wb-nb-ctx-arrow">▸</span></button>
      <button type="button" class="prism-export-item" data-pbar-sub="pattern"><span>柱子填充图案</span><span class="wb-nb-ctx-arrow">▸</span></button>
      ${selected().style.chartType==='bar_only'||table().kind==='contingency'||table().entryFormat==='mean_sd_n'?'':'<button type="button" class="prism-export-item" data-pbar-sub="point"><span>散点形状与颜色</span><span class="wb-nb-ctx-arrow">▸</span></button>'}
      <div class="wb-nb-ctx-sep"></div>
      <button type="button" class="prism-export-item" data-pbar-ctx="openInspector"><span>展开完整样式</span></button>
      <button type="button" class="prism-export-item" data-pbar-ctx="toggleDivider"><span>${hasDiv?'移除左侧分组竖线':'在左侧加分组竖线'}</span></button>
      <button type="button" class="prism-export-item" data-pbar-ctx="hideGroup"><span>隐藏「${esc(gName)}」</span></button>
      <button type="button" class="prism-export-item" data-pbar-ctx="rename"><span>重命名「${esc(gName)}」</span></button>`;
    document.body?.appendChild?.(menu);
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    const mw=menu.offsetWidth||228,mh=menu.offsetHeight||240;
    menu.style.left=`${Math.round(clampNum(clientX,8,Math.max(8,vw-mw-8)))}px`;
    menu.style.top=`${Math.round(clampNum(clientY,8,Math.max(8,vh-mh-8)))}px`;
  }
  const POP_TRIGGER_IDS={palette:'p-palette-trigger',chartType:'p-charttype-trigger',styleTpl:'p-styletpl-trigger',view:'p-view-trigger',axisBreak:'p-break-trigger',refLine:'p-refline-trigger',zoom:'p-zoom-menu-trigger',figMore:'p-fig-more-trigger'};
  function closePrismPop(restoreFocus=false){
    const prevId=popTriggerId||(ui?.pop?POP_TRIGGER_IDS[ui.pop]:null);
    if(ui)ui.pop=null;
    popTriggerId=null;
    if(typeof document==='undefined')return;
    document.getElementById?.('p-ui-popover')?.remove?.();
    for(const b of document.querySelectorAll?.('[data-pcmd="popToggle"]')||[]){
      b.classList?.remove?.('is-open');
      b.setAttribute?.('aria-expanded','false');
    }
    if(restoreFocus&&prevId){
      document.getElementById?.(prevId)?.focus?.();
    }
  }
  function placeFixedPopover(popEl,anchorEl,opts={}){
    if(!popEl||typeof window==='undefined')return;
    const ar=anchorEl?.getBoundingClientRect?.()||{left:960,right:1220,top:160,bottom:194,width:240,height:34};
    const vw=window.innerWidth||1280,vh=window.innerHeight||800,pad=10;
    const mw=popEl.offsetWidth||opts.fallbackW||268;
    const mh=popEl.offsetHeight||opts.fallbackH||240;
    const rawLeft=opts.align==='left'?ar.left:(ar.right-mw);
    const left=Math.round(clampNum(rawLeft,pad,Math.max(pad,vw-mw-pad)));
    let top;
    if(ar.bottom+6+mh<=vh-pad)top=ar.bottom+6;
    else if(ar.top-6-mh>=pad)top=ar.top-6-mh;
    else top=clampNum(ar.bottom+6,pad,Math.max(pad,vh-mh-pad));
    popEl.style.left=`${left}px`;
    popEl.style.top=`${Math.round(top)}px`;
  }
  function buildPrismPopHtml(kind){
    const obj=selected(),t=table();
    if(kind==='figMore'){
      if(!obj||ui.group!=='figure')return '';
      return `<div class="prism-export-menu-hd">拼版操作</div>
        <button type="button" class="prism-export-item is-danger-opt" data-pcmd="deleteFig"><span>删除此拼版</span></button>`;
    }
    if(!obj||ui.group!=='graph'||!t)return '';
    const st=obj.style||{};
    const isCount=t.kind==='contingency',isXY=t.kind==='xy';
    if(kind==='zoom'){
      const curPct=Math.round((ui.zoomMode==='fit'?(ui.fitScale||1):(ui.zoom||1))*100);
      return `<div class="prism-export-menu-hd">画布缩放（${curPct}%）</div>
        <button type="button" class="prism-export-item" data-pcmd="minus"><span>缩小</span><span class="prism-ctx-shortcut">−</span></button>
        <button type="button" class="prism-export-item ${ui.zoomMode==='manual'&&Math.abs((ui.zoom||1)-1)<0.01?'is-primary-opt':''}" data-pcmd="zoom" data-arg="1"><span>实际大小</span><span class="prism-ctx-shortcut">100%</span></button>
        <button type="button" class="prism-export-item" data-pcmd="plus"><span>放大</span><span class="prism-ctx-shortcut">＋</span></button>
        <div class="wb-nb-ctx-sep"></div>
        <button type="button" class="prism-export-item ${ui.zoomMode==='fit'?'is-primary-opt':''}" data-pcmd="zoom" data-arg="0"><span>${ui.zoomMode==='fit'?'✓ ':''}适应画布</span></button>`;
    }
    if(kind==='palette'){
      const palEntries=Object.entries(w.capabilities.palettes).sort(([a],[b])=>a==='sci_bw'?-1:(b==='sci_bw'?1:0));
      const type=st.chartType;
      const analysis=obj.analysisId?get('analysis',obj.analysisId):null;
      const context={grouped_line:'分组折线与节点',before_after:'配对连线与节点',scatter_mean:t.entryFormat==='mean_sd_n'?'均值与误差线':'散点与均值',
        box_whisker:'箱体与须线',violin:'提琴与轮廓',xy_line_fit:analysis?.test==='four_pl'?'4PL 拟合与散点':'XY 曲线与散点'}[type]||'柱形与填充';
      const entries=palEntries.filter(([k])=>type.includes('bar')||k!=='journal_control_white');
      const items=entries.map(([k,v])=>{
        const active=k===st.palette;
        const btnHtml=`<button class="prism-palette-opt ps62-pal-opt ${k==='sci_bw'?'is-sci-bw-preset':''} ${active?'is-active':''}" type="button" data-pcmd="palette" data-arg="${esc(k)}"><span class="p4-pal-opt-left"><span class="p4-check-slot" aria-hidden="true">${active?'✓':''}</span><span class="ps62-pal-label">${esc(paletteName(type,k,v))}</span></span>${palettePreview(type,v,t.entryFormat==='mean_sd_n')}</button>`;
        if(v.custom)return `<div class="prism-palette-row">${btnHtml}<button class="prism-palette-act" type="button" data-pcmd="palEdit" data-arg="${esc(k)}" title="编辑配色">✎</button><button class="prism-palette-act is-danger" type="button" data-pcmd="palDelete" data-arg="${esc(k)}" title="删除配色">×</button></div>`;
        return btnHtml;
      }).join('');
      return `<div class="p4-pop-hd"><span>${context} · 配色</span><span class="p4-pop-sub">${entries.length} 套可用</span></div>
        <div class="prism-palette-list ps62-pal-list p4-pop-pal-list">${items}</div>
        <div class="p4-pop-foot"><button type="button" class="p4-pop-foot-btn" data-pcmd="palNew">＋ 新建自定义配色…</button></div>`;
    }
    if(kind==='chartType'){
      const choices=chartChoices(t);
      return `<div class="p4-pop-hd"><span>选择图表类型</span><span class="p4-pop-sub">${Object.keys(choices).length} 种</span></div>
        <div class="ps4-type-grid ps62-type-grid p4-pop-type-grid">${Object.entries(choices).map(([k,l])=>`<button type="button" class="ps4-type-card ${st.chartType===k?'is-active':''}" data-pcmd="chartType" data-arg="${esc(k)}" title="${esc(l)}"><svg class="ps4-type-glyph" viewBox="0 0 24 18" aria-hidden="true">${TYPE_GLYPHS[k]||''}</svg><span class="truncate" style="max-width:100%">${esc(l.replace(' + ','/'))}</span></button>`).join('')}</div>`;
    }
    if(kind==='styleTpl'){
      const tplCount=state.userPresets?.graphTemplates?.length||0;
      return `<div class="prism-export-menu-hd">样式刷（当前项目）</div>
        <button type="button" class="prism-export-item" data-pcmd="wandCopy"><span>复制当前图样式</span>${ui.styleClipboard?'<span class="p4-mini-badge is-accent">已就绪</span>':''}</button>
        <button type="button" class="prism-export-item" data-pcmd="wandOpen"><span>套用已复制样式到其他图…</span></button>
        <div class="wb-nb-ctx-sep"></div>
        <div class="prism-export-menu-hd">跨项目图表模板</div>
        <button type="button" class="prism-export-item" data-pcmd="tplSaveOpen"><span>将当前图存为跨项目模板…</span></button>
        <button type="button" class="prism-export-item" data-pcmd="tplLibOpen"><span>打开课题组图表模板库…</span>${tplCount?`<span class="p4-mini-badge">${tplCount}</span>`:''}</button>`;
    }
    if(kind==='view'){
      const darkOn=isDarkPreviewTheme(st);
      const grayOn=!!ui.grayscalePreview;
      const transOn=!!st.transparentBg;
      return `<div class="prism-export-menu-hd">画布预览（仅视觉，不改数据）</div>
        <button type="button" class="prism-export-item ${darkOn?'is-primary-opt':''}" data-pcmd="dark"><span>${darkOn?'✓ ':''}夜间护眼预览</span><span class="p4-toggle-pill ${darkOn?'is-on':''}">${darkOn?'开':'关'}</span></button>
        <button type="button" class="prism-export-item ${grayOn?'is-primary-opt':''}" data-pcmd="grayscale"><span>${grayOn?'✓ ':''}黑白打印模拟预览</span><span class="p4-toggle-pill ${grayOn?'is-on':''}">${grayOn?'开':'关'}</span></button>
        <button type="button" class="prism-export-item ${transOn?'is-primary-opt':''}" data-pcmd="toggleTransparentBg"><span>${transOn?'✓ ':''}透明背景棋盘预览</span><span class="p4-toggle-pill ${transOn?'is-on':''}">${transOn?'开':'关'}</span></button>
        ${obj.analysisId?`<div class="wb-nb-ctx-sep"></div><div class="prism-export-menu-hd">论文写作辅助</div><button type="button" class="prism-export-item" data-pcmd="methodsOpen"><span>论文统计描述与图注 (中/英)…</span></button>`:''}`;
    }
    if(kind==='axisBreak'){
      const ya=st.yAxis||{};
      return `<div class="p4-pop-hd"><span>Y 轴两段断轴 (//)</span></div>
        <div class="p4-pop-form">
          ${check('s.yAxis.breakEnabled','启用 Y 轴两段断轴 (//)',!!ya.breakEnabled)}
          <div class="ps62-two-col">${field('','起点',input('s.yAxis.breakFrom',ya.breakFrom??'','number'))}${field('','终点',input('s.yAxis.breakTo',ya.breakTo??'','number'))}</div>
          ${slider('s.yAxis.breakGapPct','断口比例 %',ya.breakGapPct??8,4,18,1)}
        </div>`;
    }
    if(kind==='refLine'){
      const rd=ui.refDraft||{axis:'y',value:'1.0',style:'dashed',color:'#64748B',label:''};
      const styleLbl={dashed:'虚线',dotted:'点线',solid:'实线'};
      return `<div class="p4-pop-hd"><span>参考线 · 点数值定位</span></div>
        <div class="p62-ref-list">${refRows(selected().style.referenceLines||[])}</div>
        <div class="p4-pop-form">
          <button type="button" class="p4-pop-preset-btn" data-pcmd="refLinePresetY1">＋ 一键添加 Y = 1.0 基准虚线</button>
          <div class="wb-nb-ctx-sep"></div>
          <div class="w2-refline-form">
            <select ${bind('refDraft.axis')}>${(isXY?[['y','Y 轴'],['x','X 轴']]:[['y','Y 轴']]).map(([v,l])=>`<option value="${v}" ${v===(rd.axis||'y')?'selected':''}>${l}</option>`).join('')}</select>
            <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" ${bind('refDraft.value')} type="number" step="any" value="${esc(rd.value??'1.0')}" placeholder="数值">
            <select ${bind('refDraft.style')}>${Object.entries(styleLbl).map(([v,l])=>`<option value="${v}" ${v===(rd.style||'dashed')?'selected':''}>${l}</option>`).join('')}</select>
          </div>
          <div class="w2-refline-form-row2">
            <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" ${bind('refDraft.label')} type="text" value="${esc(rd.label||'')}" placeholder="可选标签（如 基准=1）">
            <select ${bind('refDraft.color')} aria-label="参考线颜色">${[['#64748B','灰蓝'],['#DC2626','红'],['#2563EB','蓝'],['#059669','绿'],['#172033','深墨']].map(([v,l])=>`<option value="${v}" ${v===(rd.color||'#64748B')?'selected':''}>${l}</option>`).join('')}</select>
            ${pbtn('refLineAdd','+ 添加','primary')}
          </div>
        </div>`;
    }
    return '';
  }
  function syncPrismPopPortal(){
    if(typeof document==='undefined')return;
    const kind=ui?.pop;
    const validView=(ui.group==='graph')||(ui.group==='figure'&&kind==='figMore');
    if(!kind||state.scene!=='data'||!validView||!selected()){
      document.getElementById?.('p-ui-popover')?.remove?.();
      if(ui&&ui.pop)ui.pop=null;
      return;
    }
    const trigId=POP_TRIGGER_IDS[kind]||popTriggerId;
    const anchorEl=trigId?document.getElementById?.(trigId):null;
    if(!anchorEl){
      document.getElementById?.('p-ui-popover')?.remove?.();
      ui.pop=null;
      return;
    }
    const html=buildPrismPopHtml(kind);
    if(!html){closePrismPop(false);return;}
    let pop=document.getElementById?.('p-ui-popover');
    if(!pop&&document.createElement){
      pop=document.createElement('div');
      pop.id='p-ui-popover';
      document.body?.appendChild?.(pop);
    }
    if(!pop)return;
    pop.className=`p4-popover is-${kind}-pop`;
    pop.setAttribute?.('role',['styleTpl','view','zoom','figMore'].includes(kind)?'menu':'dialog');
    pop.setAttribute?.('data-p-pop',kind);
    pop.innerHTML=html;
    anchorEl.classList?.add?.('is-open');
    anchorEl.setAttribute?.('aria-expanded','true');
    popTriggerId=anchorEl.id||trigId;
    const fallbackW={palette:296,chartType:276,refLine:324,axisBreak:286,styleTpl:280,view:276,zoom:216,figMore:184}[kind]||268;
    placeFixedPopover(pop,anchorEl,{align:kind==='zoom'?'left':'right',fallbackW,fallbackH:kind==='figMore'?72:240});
  }
  function openPrismPop(kind,anchorEl){
    if(typeof document==='undefined')return;
    const wasSame=ui.pop===kind;
    closeExportMenus();
    if(wasSame)return;
    ui.pop=kind;
    popTriggerId=anchorEl?.id||POP_TRIGGER_IDS[kind]||null;
    syncPrismPopPortal();
  }
  function closeExportMenus(){
    ui.exportMenuOpen=false;ui.paperCtxOpen=false;ui.legendCtxOpen=false;
    sigCtxTarget=null;
    closeBarCtxMenu();
    closePrismPop(false);
    if(typeof document==='undefined')return;
    document.getElementById?.('p-export-menu')?.remove?.();
    document.getElementById?.('p-paper-ctx-menu')?.remove?.();
    document.getElementById?.('p-paper-ctx-sub')?.remove?.();
    document.getElementById?.('p-legend-ctx-menu')?.remove?.();
    document.getElementById?.('p-sig-ctx-menu')?.remove?.();
  }
  function openSigCtxMenu(pairKey,clientX,clientY){
    if(typeof document==='undefined'||!document.createElement||!selected()||!pairKey)return;
    closeExportMenus();
    sigCtxTarget=pairKey;
    const ov=(selected().style?.sigOverrides||{})[pairKey]||{};
    const curMode=ov.labelMode||'auto';
    const menu=document.createElement('div');
    menu.id='p-sig-ctx-menu';
    menu.className='w2-sig-ctx-menu';
    menu.setAttribute?.('role','menu');
    menu.innerHTML=`<button type="button" class="prism-export-item ${curMode==='stars'?'is-primary-opt':''}" data-psig-ctx="stars"><span>${curMode==='stars'?'✓ ':''}仅显星号</span></button>
      <button type="button" class="prism-export-item ${curMode==='p'||curMode==='p_value'?'is-primary-opt':''}" data-psig-ctx="p"><span>${curMode==='p'||curMode==='p_value'?'✓ ':''}显示具体 P 值</span></button>
      <button type="button" class="prism-export-item ${curMode==='both'?'is-primary-opt':''}" data-psig-ctx="both"><span>${curMode==='both'?'✓ ':''}星号 + P 值</span></button>
      <div class="wb-nb-ctx-sep"></div>
      <button type="button" class="prism-export-item" data-psig-ctx="reset"><span>恢复默认位置与样式</span></button>
      <button type="button" class="prism-export-item" data-psig-ctx="hide"><span>隐藏此括号</span></button>`;
    document.body?.appendChild?.(menu);
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    menu.style.left=`${Math.round(clampNum(clientX,8,Math.max(8,vw-(menu.offsetWidth||188)-8)))}px`;
    menu.style.top=`${Math.round(clampNum(clientY,8,Math.max(8,vh-(menu.offsetHeight||200)-8)))}px`;
  }
  function openLegendCtxMenu(clientX,clientY){
    if(typeof document==='undefined'||!document.createElement||!selected())return;
    closeExportMenus();
    ui.legendCtxOpen=true;
    const cur=selected().style?.legendPosition||'top_right';
    const menu=document.createElement('div');
    menu.id='p-legend-ctx-menu';
    menu.className='ps4-legend-ctx-menu';
    menu.setAttribute?.('role','menu');
    menu.innerHTML=Object.entries(LEGEND_POS_OPTS).map(([k,l])=>`<button type="button" class="prism-export-item ${k===cur?'is-primary-opt':''}" data-pleg-ctx="${esc(k)}"><span>${k===cur?'✓ ':''}${esc(l)}</span></button>`).join('')+
      (cur==='inside'?`<div class="wb-nb-ctx-sep"></div><button type="button" class="prism-export-item" data-pleg-ctx="resetOffset"><span>重置图例位置（自动避让）</span></button>`:'')+
      `<div class="wb-nb-ctx-sep"></div><button type="button" class="prism-export-item" data-pleg-ctx="hide"><span>隐藏图例</span></button>`;
    document.body?.appendChild?.(menu);
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    menu.style.left=`${Math.round(clampNum(clientX,8,Math.max(8,vw-(menu.offsetWidth||196)-8)))}px`;
    menu.style.top=`${Math.round(clampNum(clientY,8,Math.max(8,vh-(menu.offsetHeight||220)-8)))}px`;
  }
  function normalizeExportSvg(raw){
    let s=String(raw||'').trim();
    if(!s)return '';
    if(!/\bxmlns=/.test(s))s=s.replace('<svg','<svg xmlns="http://www.w3.org/2000/svg"');
    return s;
  }
  function openExportDropdown(anchorEl){
    if(typeof document==='undefined'||!document.createElement)return;
    const existed=!!ui.exportMenuOpen;
    closeExportMenus();
    if(existed)return;
    ui.exportMenuOpen=true;
    const dpi=Number(ui.dpi||300)>=450?600:300;
    const isGraph=ui.group==='graph';
    const isTransparent=isGraph&&!!selected()?.style?.transparentBg;
    const menu=document.createElement('div');
    menu.id='p-export-menu';
    menu.className='prism-export-menu';
    menu.setAttribute?.('role','menu');
    menu.innerHTML=`<div class="prism-export-menu-hd">复制到剪贴板（直接 ⌘V 粘贴）</div>
      <button type="button" class="prism-export-item is-primary-opt" data-pexport-cmd="copyVector"><span>复制矢量图到剪贴板（贴 AI / Keynote 可编辑）</span><span class="prism-export-shortcut">⌘⇧C</span></button>
      <button type="button" class="prism-export-item" data-pexport-cmd="copyBitmap"><span>复制高清位图到剪贴板（贴 PPT / Word 字体稳固）</span></button>
      <div class="wb-nb-ctx-sep"></div>
      <div class="prism-export-menu-hd">保存到项目 exports/ 文件</div>
      <button type="button" class="prism-export-item" data-pexport-cmd="exportSvg"><span>导出 SVG 矢量文件</span></button>
      <button type="button" class="prism-export-item" data-pexport-cmd="exportPdf"><span>导出 PDF 矢量文件</span></button>
      <button type="button" class="prism-export-item" data-pexport-cmd="exportPng"><span>导出 PNG 高清文件</span></button>
      ${isGraph?`<button type="button" class="prism-export-item" data-pexport-cmd="openExportSettings"><span>自定义导出尺寸（mm / px）…</span></button>`:''}
      ${isGraph&&selected()?.analysisId?`<div class="wb-nb-ctx-sep"></div><button type="button" class="prism-export-item" data-pexport-cmd="openMethods"><span>生成论文统计描述（Methods & 图注）…</span></button>`:''}
      <div class="wb-nb-ctx-sep"></div>
      ${isGraph?`<label class="prism-export-check"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="checkbox" data-pexport-transparent="1" ${isTransparent?'checked':''}><span>透明背景导出（贴深色 PPT 无白块）</span></label>`:''}
      <div class="prism-export-dpi-row"><span>清晰度</span><span class="prism-export-dpi-seg" role="group" aria-label="导出清晰度"><button type="button" data-pexport-dpi="300" class="${dpi===300?'is-active':''}">300 DPI</button><button type="button" data-pexport-dpi="600" class="${dpi===600?'is-active':''}">600 DPI</button></span></div>`;
    document.body?.appendChild?.(menu);
    const ar=anchorEl?.getBoundingClientRect?.()||{left:960,right:1040,bottom:96,top:68};
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    const mw=menu.offsetWidth||316,mh=menu.offsetHeight||240;
    const left=Math.max(8,Math.min(vw-mw-8,ar.right-mw));
    const top=Math.max(8,Math.min(vh-mh-8,ar.bottom+6));
    menu.style.left=`${Math.round(left)}px`;
    menu.style.top=`${Math.round(top)}px`;
  }
  function openPaperCtxSubmenu(anchorEl){
    if(typeof document==='undefined'||!document.createElement)return;
    document.getElementById?.('p-paper-ctx-sub')?.remove?.();
    const sub=document.createElement('div');
    sub.id='p-paper-ctx-sub';
    sub.className='prism-paper-ctx-sub';
    sub.setAttribute?.('role','menu');
    sub.innerHTML=`<button type="button" class="prism-export-item" data-pexport-cmd="exportSvg"><span>SVG 矢量</span></button>
      <button type="button" class="prism-export-item" data-pexport-cmd="exportPdf"><span>PDF 矢量</span></button>
      <button type="button" class="prism-export-item" data-pexport-cmd="exportPng"><span>PNG 高清</span></button>`;
    document.body?.appendChild?.(sub);
    const ar=anchorEl?.getBoundingClientRect?.()||{right:500,left:300,top:300};
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    const sw=sub.offsetWidth||144,sh=sub.offsetHeight||106;
    const left=(ar.right+sw+6<=vw)?ar.right+2:Math.max(8,ar.left-sw-2);
    const top=Math.max(8,Math.min(vh-sh-8,ar.top));
    sub.style.left=`${Math.round(left)}px`;
    sub.style.top=`${Math.round(top)}px`;
    anchorEl?.classList?.add('is-open');
  }
  function openPaperCtxMenu(clientX,clientY){
    if(typeof document==='undefined'||!document.createElement)return;
    closeExportMenus();
    ui.paperCtxOpen=true;
    const menu=document.createElement('div');
    menu.id='p-paper-ctx-menu';
    menu.className='prism-paper-ctx-menu';
    menu.setAttribute?.('role','menu');
    menu.innerHTML=`<button type="button" class="prism-export-item is-primary-opt" data-pexport-cmd="copyVector"><span>复制矢量图（贴 AI / PPT）</span></button>
      <button type="button" class="prism-export-item" data-pexport-cmd="copyBitmap"><span>复制高清位图（贴 PPT / Word）</span></button>
      <div class="wb-nb-ctx-sep"></div>
      <button type="button" class="prism-export-item" data-pexport-sub="files"><span>导出文件</span><span class="wb-nb-ctx-arrow">▸</span></button>`;
    document.body?.appendChild?.(menu);
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    const mw=menu.offsetWidth||228,mh=menu.offsetHeight||128;
    const left=Math.max(8,Math.min(vw-mw-8,Number(clientX||0)));
    const top=Math.max(8,Math.min(vh-mh-8,Number(clientY||0)));
    menu.style.left=`${Math.round(left)}px`;
    menu.style.top=`${Math.round(top)}px`;
  }
  async function runExportAction(kind){
    const projectId=state.project?.projectId, rev=epoch, id=ui.id;
    await flushExportStyle();
    if(rev!==epoch||id!==ui.id||projectId!==state.project?.projectId)return;
    const here=ui,obj=selected(),isFig=ui.group==='figure';
    if(!obj||(ui.group!=='graph'&&ui.group!=='figure'))return;
    const dpi=Number(ui.dpi||300)>=450?600:300;
    const printMm=isFig
      ? Number(obj?.widthMm||175)
      : (ui.width==='mm' ? Number(ui.printWidthMm||85) : (ui.width==='px' ? Number(ui.printWidthMm||85) : Number(ui.width||85)));
    const widthMm=Math.max(20,Math.min(400,Number.isFinite(printMm)?printMm:85));
    const baseName=(isFig?obj?.title:obj?.style?.title)||'prism-figure';
    const isTransparent=!isFig&&!!obj?.style?.transparentBg;
    if(kind==='exportSvg'){
      const svgDim = ui.width==='px'
        ? {widthPx: Math.max(100, Number(ui.svgWidthPx||640))}
        : {widthMm: ui.width==='mm' ? Math.max(20, Number(ui.printWidthMm||85)) : Number(ui.width||85)};
      const result=isFig?await call('prism.figure.export_svg',{figureId:ui.id,transparent:isTransparent}):
        await call('prism.graph.export_svg',{graphId:ui.id,transparent:isTransparent,...svgDim});
      const savedPath=result.savedPath||result.path;
      const fileName=savedPath.split('/').pop();
      here.path=savedPath;
      here.lastExport={savedPath,relativePath:result.relativePath||'exports/'+fileName,fileName,format:'svg'};
      here.modal=null;toast('已导出 '+here.path);render();return;
    }
    // Always fetch clean paper/transparent SVG for export/clipboard (never leak dark_preview canvas!).
    let svgText=normalizeExportSvg(ui.svg);
    const needsFreshExportSvg=!svgText||(!isFig&&(isDarkPreviewTheme(obj?.style)||isTransparent));
    if(needsFreshExportSvg){
      const rendered=isFig?await call('prism.figure.export_svg',{figureId:ui.id,writeToProject:false,transparent:isTransparent}):
        await call('prism.graph.export_svg',{graphId:ui.id,writeToProject:false,transparent:isTransparent});
      svgText=normalizeExportSvg(rendered.svg||'');
    }
    const {vw,vh,aspect}=svgViewBoxAspect(svgText);
    if(kind==='copyVector'){
      const pngDataUrl=await rasterizeSvgPng(svgText,widthMm,dpi,isTransparent);
      const res=await call('host.copyToClipboard',{mode:'vector',svgText,pngBase64:pngDataUrl||'',dpi,width:vw,height:vh,widthMm,aspect,transparent:isTransparent});
      if(res?.copied)toast('已复制矢量图到剪贴板，可直接 ⌘V 粘贴到 Adobe Illustrator（可编辑）或 PPT');
      return;
    }
    if(kind==='copyBitmap'||kind==='copyPng'){
      const pngDataUrl=await rasterizeSvgPng(svgText,widthMm,dpi,isTransparent);
      if(!pngDataUrl){toast('当前环境不支持离屏位图复制，请改用「导出 PNG」');return;}
      const res=await call('host.copyToClipboard',{mode:'bitmap',pngBase64:pngDataUrl,dpi,width:vw,height:vh,widthMm,aspect,transparent:isTransparent});
      if(res?.copied)toast(`已复制 ${dpi} DPI 高清位图到剪贴板，可直接 ⌘V 粘贴到 PPT / Word`);
      return;
    }
    if(kind==='exportPng'){
      const dataBase64=await rasterizeSvgPng(svgText,widthMm,dpi,isTransparent);
      const res=await call('export.save_asset',{projectId,format:'png',name:baseName,dpi,widthMm,svg:svgText,dataBase64});
      here.path=res.savedPath;here.lastExport=res;
      toast(`已导出 ${res.fileName}（${res.dpi} DPI · ${res.widthPx}×${res.heightPx} px）`);
      render();return;
    }
    if(kind==='exportPdf'){
      let pdfBase64='';
      try{
        const nativePdf=await call('host.exportPdfFromSvg',{svg:svgText,widthMm,aspect,transparent:isTransparent});
        pdfBase64=nativePdf?.pdfBase64||nativePdf?.dataBase64||'';
      }catch(err){
        ui.error='矢量 PDF 生成失败：'+errorText(err);
        toast(ui.error);
        render();return;
      }
      if(!pdfBase64){
        ui.error='矢量 PDF 生成失败：未获得有效 PDF 数据';
        toast(ui.error);
        render();return;
      }
      const res=await call('export.save_asset',{projectId,format:'pdf',name:baseName,dpi,widthMm,svg:svgText,pdfBase64,dataBase64:pdfBase64});
      here.path=res.savedPath;here.lastExport=res;
      toast(`已导出矢量 PDF：${res.fileName}`);
      render();return;
    }
  }
  async function command(cmd,arg,ev){
    const t=table(),obj=selected(),parts=arg.split(':'),[i,j]=parts.map(Number);
    if(cmd==='cleanup'){
      await flushExportStyle();
      const plan=await call('prism.cleanup.preview',{});
      ui.cleanup={...plan,source:'',days:'',onlySafe:false,
        chosen:new Set(plan.items.filter(o=>o.safe&&!o.snapshot).map(o=>o.id))};
      ui.modal='cleanup';render();return;
    }
    if(cmd==='cleanupApply'&&ui.modal==='cleanup'){
      const {version,fingerprint,visibleIds:ids}=ui.cleanup;
      if(!ids.length)return;
      await mutate('prism.cleanup.apply',{version,fingerprint,ids});
      toast(`已移除 ${ids.length} 项，可撤销`);return;
    }
    if(cmd==='nav'||cmd==='insp'){
      if(cmd==='insp'&&['table','legacy'].includes(viewKey()))return;
      if(cmd==='insp')ui.inspAutoCollapsed=false;
      const narrow=window.matchMedia?.('(max-width:980px)').matches;
      ui.css[cmd]=ui.css[cmd]?'':'is-'+cmd+(narrow?'-drawer-open':'-collapsed');
      if(narrow)ui.css[cmd==='nav'?'insp':'nav']='';
    }else if(cmd==='toggleAssump'){
      ui.assumpExpanded=!ui.assumpExpanded;render();return;
    }else if(cmd==='sigFilter'){
      ui.sigFilter=['sig','ctrl'].includes(arg)?arg:'all';render();return;
    }else if(cmd==='modal'||cmd==='close'){
      ui.ctx=null;ui.colorPicker=null;ui.modal=cmd==='close'?null:(arg||null);
      if(cmd==='close'||arg==='importExcel'){ui.excelPreloadedSources=[];ui.excelQueuedFiles=[];}
      if(ui.modal==='import'){
        const meta=w.imageSourceMeta||{},modes=meta.modes||[];
        const mode=modes.includes(ui.mode)?ui.mode:modes[0];
        ui.mode=mode;ui.syncTab='metric';ui.syncSelected={mode,metrics:defaultSyncMetrics(mode)};ui.syncTime='';ui.syncCh='';ui.syncKind='auto';
        ui.pairTargets=[];ui.pairInternal='';ui.pairCtrl='';ui.pairNormMode='fold_change_per_blot';
      }
    }else if(cmd==='syncTab'){
      ui.syncTab=arg==='pair'?'pair':'metric';
    }else if(cmd==='syncPair'){
      const meta=w.imageSourceMeta||{},pairs=meta.wbSuggestedPairs||[];
      const internal=ui.pairInternal||pairs[0]?.internalProtein;
      const matching=pairs.filter(x=>x.internalProtein===internal);
      const targets=ui.pairTargets?.length?ui.pairTargets:matching.map(x=>x.targetProtein);
      if(!targets.length||!internal)throw Error('请至少勾选一个目的蛋白');
      let last=null;
      for(const targetProtein of targets){
        const item=matching.find(x=>x.targetProtein===targetProtein);
        last=await mutate('prism.table.import_image',{mode:'wb',wbPair:{
          targetProtein,internalProtein:internal,blotIds:item?.blotIds||[],
          normalizationMode:ui.pairNormMode||'fold_change_per_blot',
          controlGroup:ui.pairCtrl||item?.defaultControlGroup||''
        }});
      }
      ui.modal=null;
      toast(`已同步 ${targets.length} 张跨条带配对表（${targets.join('、')} / ${internal}）`);
      return last;
    }else if(cmd==='legacyFold')ui.legacyOpen=!ui.legacyOpen;
    else if(cmd==='outlierPop')ui.outlierOpen=!ui.outlierOpen;
    else if(cmd==='itemMenu'){
      const [k,id]=parts;
      ui.ctx={scope:'item',kind:k,id,x:ev?.clientX||180,y:ev?.clientY||120};
    }else if(cmd==='colMenu'){
      ui.ctx=parts[0]==='sub'?{scope:'col',index:Number(parts[1]),sub:Number(parts[2]),x:ev?.clientX||240,y:ev?.clientY||120}:
        {scope:'col',index:Number(parts[1]),x:ev?.clientX||240,y:ev?.clientY||120};
    }else if(cmd==='renameStart'){
      ui.ctx=null;
      ui.renaming=parts[0]==='item'?{scope:'item',kind:parts[1],id:parts[2]}:
        parts[0]==='row'?{scope:'row',row:Number(parts[1])}:
        parts[1]==='sub'?{scope:'col',kind:'sub',index:Number(parts[2]),sub:Number(parts[3])}:
        {scope:'col',kind:'grp',index:Number(parts[2])};
    }else if(cmd==='dupItem'){
      ui.ctx=null;const [k,id]=parts;
      if(k==='table')return mutate('prism.table.structure',{tableId:id,op:'duplicate_table',payload:{}});
      if(k==='analysis')return mutate('prism.analysis.run',{analysisId:id,action:'duplicate'});
      if(k==='graph')return mutate('prism.graph.update_style',{graphId:id,action:'duplicate'});
      if(k==='figure')return mutate('prism.figure.update',{figureId:id,op:'duplicate_figure',payload:{}});
    }else if(cmd==='clearTreeSearch'){
      ui.treeQuery='';render();
      const s=$('p-tree-search');if(s)s.focus();
      return;
    }else if(cmd==='askDelItem'){
      ui.ctx=null;const [k,id]=parts,obj=get(k,id);
      if(!obj)return;
      ui.confirmDelete={kind:k,id,label:humanObjTitle(k,obj)};
      ui.modal='confirmDelete';
    }else if(cmd==='delItem'){
      ui.ctx=null;ui.modal=null;ui.confirmDelete=null;const [k,id]=parts;
      if(k==='table')return mutate('prism.table.structure',{tableId:id,op:'delete_table',payload:{}});
      if(k==='analysis')return mutate('prism.analysis.run',{analysisId:id,action:'delete'});
      if(k==='graph')return mutate('prism.graph.update_style',{graphId:id,action:'delete'});
      if(k==='figure')return mutate('prism.figure.update',{figureId:id,op:'delete_figure',payload:{}});
    }else if(cmd==='go'){
      ui.ctx=null;choose(...parts);ui.pending=false;ui.manual=null;
      if(ui.css.nav?.endsWith('open'))ui.css.nav='';
      try{await preview();}catch(e){ui.error=e.message;}
    }else if(cmd==='legacyBind')return configureStats({source:state.statsSource});
    else if(cmd==='legacy'||cmd==='records'){
      if(ui.canvasEdit)closeCanvasEdit(false,{silent:true});
      ui.ctx=null;ui.legacy=true;ui.legacyOpen=true;
      if(cmd==='legacy')state.gridRole='experiment';
      return configureStats({source:cmd==='legacy'?'workbook':'image',keepBinding:true});
    }else if(cmd==='excelPickFiles'){
      if(typeof window!=='undefined'&&window.webkit?.messageHandlers?.labarchive){
        try{
          const out=await call('host.importDataFiles',{mode:'prism',strategy:ui.excelStrategy||'timepoint_merge',duplicatePolicy:ui.excelPolicy,saveAsNew:ui.excelPolicy==='snapshot',tableName:(ui.excelTableName||'').trim(),autoAnalyze:true,autoGraph:true,openGraph:false});
          if(out?.workspace){
            w=out.workspace;
            const firstTid=out.tableIds?.[0];
            if(firstTid)choose('table',firstTid);
            ui.modal=null;ui.excelQueuedFiles=[];ui.excelTableName='';
            render();
            const truncNames=(out.perFileResults||[]).filter(r=>r?.truncated).map(r=>r.filename).filter(Boolean);
            const parts=[out.tables?.some(t=>t.skipped)?'跳过已有表，保留原数据':`已导入 ${out.tables?.length||1} 张 Prism 数据表`];
            if(truncNames.length)parts.push(`注意：${truncNames.join('、')} 超过 4000 行/64 列已截断`);
            if(out.partialFailure)parts.push(`部分步骤未完成：${out.partialError||'自动分析或绘图失败，数据表已保留'}`);
            toast(parts.join('；'));
          }
        }catch(err){if(err?.reason!=='user_cancelled')ui.error=err?.message||'导入失败';render();}
        return;
      }
      const finp=$('p-excel-file-input');
      if(finp){finp.value='';finp.click();}
      return;
    }else if(cmd==='excelCommit'){
      const preloaded=Array.isArray(ui.excelPreloadedSources)?ui.excelPreloadedSources:[];
      const queued=Array.isArray(ui.excelQueuedFiles)?ui.excelQueuedFiles:[];
      if(!preloaded.length&&!queued.length){ui.error='请先选择至少 1 个 Excel / CSV 文件';render();return;}
      const out=await call('table.import_spreadsheets',{
        ...(preloaded.length?{sources:preloaded}:{}),
        ...(queued.length?{files:queued}:{}),
        strategy:ui.excelStrategy||'timepoint_merge',duplicatePolicy:ui.excelPolicy,saveAsNew:ui.excelPolicy==='snapshot',
        tableName:(ui.excelTableName||'').trim()||undefined,
        autoAnalyze:true,autoGraph:true,openGraph:false
      });
      if(out?.workspace){
        w=out.workspace;
        const firstTid=out.tableIds?.[0];
        if(firstTid)choose('table',firstTid);
      }
      ui.modal=null;ui.excelQueuedFiles=[];ui.excelPreloadedSources=[];ui.excelTableName='';ui.error='';
      render();
      const truncNames=(out?.perFileResults||[]).filter(r=>r?.truncated).map(r=>r.filename).filter(Boolean);
      const parts=[out?.tables?.some(t=>t.skipped)?'跳过已有表，保留原数据':`已导入 ${out?.tables?.length||1} 张 Prism 数据表`];
      if(truncNames.length)parts.push(`注意：${truncNames.join('、')} 超过 4000 行/64 列已截断`);
      if(out?.partialFailure)parts.push(`部分步骤未完成：${out.partialError||'自动分析或绘图失败，数据表已保留'}`);
      toast(parts.join('；'));
      return;
    }else if(cmd==='create'){
      if(arg==='column_summary')return mutate('prism.table.create',{autoName:true,kind:'column',entryFormat:'mean_sd_n',name:'汇总表 '+(w.tables.length+1)});
      if(arg==='contingency')return mutate('prism.table.create',{autoName:true,kind:'contingency',name:'列联表 '+(w.tables.length+1),rowLabels:['处理组','对照组'],groups:[{name:'阳性'},{name:'阴性'}]});
      return mutate('prism.table.create',{autoName:true,kind:arg,name:KINDS[arg]+' '+(w.tables.length+1)});
    }else if(cmd==='setAlt'){
      ui.params.alternative=arg;ui.pending=true;render();return;
    }else if(cmd==='inspTab'){
      ui.inspectorTab=arg||'overview';render();return;
    }
    else if(cmd==='sync'){
      const meta=w.imageSourceMeta||{},mode=ui.mode||meta.modes?.[0];
      const chosen=ui.syncSelected?.mode===mode?ui.syncSelected.metrics:defaultSyncMetrics(mode);
      if(!chosen.length)throw Error('请至少勾选一项要同步的指标');
      const timepoint=val('time')||ui.syncTime||'';
      const channel=val('channel')||ui.syncCh||'';
      const tableKind=val('kind')||ui.syncKind||'auto';
      let last=null;
      for(const metric of chosen){
        const request={mode,metric,timepoint,channel,tableKind};
        if(confirmWoundMigration&&!await confirmWoundMigration(request))return;
        last=await mutate('prism.table.import_image',request);
      }
      ui.modal=null;
      toast(`已同步 ${chosen.length} 张表（${chosen.map(metricLabel).join('、')}）`);
      return last;
    }else if(cmd==='pasteNow')return paste(val('text'),val('pasteMode'),$('p-header')?.checked);
    else if(cmd==='new'){
      if(arg==='figure')return mutate('prism.figure.create',{preset:'2x2'});
      if(!t||arg==='table')ui.modal='create';
      else if(arg==='analysis'){choose('analysis',null);ui.pending=false;}
      else return mutate('prism.graph.render',{tableId:t.tableId,analysisId:ui.group==='analysis'?ui.id:t.analysisIds[t.analysisIds.length-1]});
    }else if(cmd==='raw')return mutate('prism.graph.render',{tableId:t.tableId,analysisId:null});
    else if(cmd==='run')return run();
    else if(cmd==='bind')return mutate('prism.analysis.select_for_paper',{analysisId:ui.id});
    else if(cmd==='palette'){
      if(arg==='sci_bw'&&obj.style.chartType.startsWith('bar_')){
        ui.zoomMode='fit';
        toast('已应用「SCI 黑白发表（Prism）」风格预设');
        return style(SCI_BW_PRESET);
      }
      return style({palette:arg});
    }
    else if(cmd==='palNew'){
      ui.colorPicker=null;
      ui.paletteDraft={id:'',label:'自定义配色',colors:['#2B4C7E','#B84231','#0E7C6B']};
      ui.modal='palette';
    }else if(cmd==='palEdit'){
      const p=w.capabilities.palettes[arg];
      if(!p?.custom)return;
      ui.colorPicker=null;
      ui.paletteDraft={id:arg,label:p.label,colors:[...p.colors]};
      ui.modal='palette';
    }else if(cmd==='palAddColor'){
      if(ui.paletteDraft&&ui.paletteDraft.colors.length<12)ui.paletteDraft.colors.push('#4A6FA5');
    }else if(cmd==='pickOpen'){
      const idx=Number(arg);
      const sw=$('p-swatch-'+idx);
      const rect=sw?.getBoundingClientRect?.()||{left:ev?.clientX||220,top:ev?.clientY||220,right:(ev?.clientX||220)+30,bottom:(ev?.clientY||220)+24,width:30,height:24};
      const hsv=hexToHsv(ui.paletteDraft?.colors?.[idx]||'#2B4C7E');
      ui.colorPicker={idx,rect:{left:rect.left,top:rect.top,right:rect.right,bottom:rect.bottom,width:rect.width,height:rect.height},...hsv};
    }else if(cmd==='pickSwatch'){
      if(ui.colorPicker&&ui.paletteDraft&&/^#[0-9a-fA-F]{6}$/.test(arg)){
        ui.paletteDraft.colors[ui.colorPicker.idx]=arg.toUpperCase();
        Object.assign(ui.colorPicker,hexToHsv(arg));
        updateColorLiveDom();
      }
    }else if(cmd==='pickClose'){
      ui.colorPicker=null;
    }else if(cmd==='pickApplyBar'){
      if(!ui.paletteDraft)return;
      const cp=ui.colorPicker;
      if(cp?.plotProp){
        const hex=ui.paletteDraft.colors[cp.idx];
        ui.paletteDraft=null;ui.colorPicker=null;
        return style(plotPatch(cp.plotProp,hex));
      }
      if(cp?.allBars){
        const patch=barColorPatch(cp.targetRole,ui.paletteDraft.colors[cp.idx]);
        ui.paletteDraft=null;ui.colorPicker=null;
        return style(patch);
      }
      if(cp?.groupId){
        const role=cp.targetRole||'fill';
        const prop=role==='border'?'borderColor':(role==='line'?'lineColor':(role==='pointFill'?'pointFillColor':(role==='pointBorder'?'pointBorderColor':'fillColor')));
        const hex=ui.paletteDraft.colors[cp.idx]||'#2B4C7E';
        const gid=cp.groupId;
        ui.paletteDraft=null;ui.colorPicker=null;
        toast('已仅更新当前图表的该组外观（不影响其他图）');
        return style({seriesOverrides:{[gid]:{[prop]:hex}}});
      }
      const out=await call('presets.palette',{action:'save',id:ui.paletteDraft.id||undefined,label:ui.paletteDraft.label,colors:ui.paletteDraft.colors});
      w.capabilities.palettes={...w.capabilities.palettes,...Object.fromEntries(out.presets.customPalettes.map(p=>[p.id,p]))};
      ui.paletteDraft=null;ui.colorPicker=null;
      toast('已更新分组配色并保存到自定义配色');
      return style({palette:out.paletteId});
    }else if(cmd==='palApplyLocal'){
      if(!ui.paletteDraft||!obj||!table())return;
      const localColors=[...ui.paletteDraft.colors];
      ui.modal=null;ui.paletteDraft=null;ui.colorPicker=null;
      toast('已仅应用到当前图表（未改动全局常用配色）');
      return style({palette:"local",localColors});
    }else if(cmd==='pickPlot'){
      const [plotProp,hex]=arg.split(':');
      const rect=ev.target.closest('.ps4-mini-swatch').getBoundingClientRect();
      ui.paletteDraft={id:'',label:'',colors:[hex]};
      ui.colorPicker={idx:0,rect,quickBar:true,plotProp,...hexToHsv(hex)};
    }else if(cmd==='plotColor'){
      const [prop,hx]=arg.split(':');
      return style(plotPatch(prop,hx||null));
    }else if(cmd==='resetPlot'){
      return style({plotStyles:{[arg]:null}});
    }else if(cmd==='chartType'){
      ui.selectedGroupId=null;ui.inspectorTarget='chart';ui.groupFoldOpen=false;
      ui.colorPicker=null;ui.pop=null;ui.lastExport=null;ui.path='';
      return style({chartType:arg});
    }else if(cmd==='inspMode'){
      ui.inspectorTarget=arg||'chart';
      ui.inspectorTab=arg==='series'?'series':(arg==='axis'?'axes':(arg==='sig'?'sig':'overview'));
      if(ui.inspectorTarget==='chart')ui.selectedGroupId=null;
    }else if(cmd==='seriesScope'){
      ui.seriesScope=arg==='all'?'all':'single';
      if(ui.seriesScope==='single'){
        ui.inspectorTarget='series';
        if(!ui.selectedGroupId&&table()){
          const tCur=table(),isXYCur=tCur.kind==='xy';
          const firstCol=tCur.columns.find((c,idx)=>!(isXYCur&&idx===0));
          if(firstCol){ui.selectedGroupId=firstCol[2];ui.selectedGroupName=firstCol[3]||'';}
        }
      }
    }else if(cmd==='toggleGroupFold'){
      ui.groupFoldOpen=!ui.groupFoldOpen;
    }else if(cmd==='grpMove'){
      if(!obj||!table())return;
      const [gid,deltaStr]=arg.split(':'),delta=Number(deltaStr);
      const tCur=table(),orig=[];
      for(const c of tCur.columns){if(tCur.kind==='xy'&&c[0]===tCur.columns[0][0])continue;if(!orig.includes(c[2]))orig.push(c[2]);}
      const cur=[...(obj.style.groupOrder||[]).filter(x=>orig.includes(x)),...orig.filter(x=>!(obj.style.groupOrder||[]).includes(x))];
      const idx=cur.indexOf(gid),nxt=idx+delta;
      if(idx>=0&&nxt>=0&&nxt<cur.length){[cur[idx],cur[nxt]]=[cur[nxt],cur[idx]];return style({groupOrder:cur});}
    }else if(cmd==='grpHide'){
      if(!obj)return;
      const cur=new Set(obj.style.hiddenGroups||[]);
      if(cur.has(arg))cur.delete(arg);else cur.add(arg);
      return style({hiddenGroups:[...cur]});
    }else if(cmd==='grpDivider'){
      if(!obj)return;
      const cur=new Set(obj.style.groupDividers||[]);
      if(cur.has(arg))cur.delete(arg);else cur.add(arg);
      return style({groupDividers:[...cur]});
    }else if(cmd==='resetSeriesOverride'){
      return style({seriesOverrides:{[arg]:null}});
    }else if(cmd==='quickColor'){
      const [role,hx,gid]=arg.split(':');
      const prop=role==='border'?'borderColor':(role==='line'?'lineColor':(role==='pointFill'?'pointFillColor':(role==='pointBorder'?'pointBorderColor':'fillColor')));
      if(gid)return style({seriesOverrides:{[gid]:{[prop]:hx}}});
      return style(barColorPatch(role,hx));
    }else if(cmd==='pickRoleColor'){
      const [role,gid]=arg.split(':');
      const anchor=ev?.target?.closest?.('.ps4-mini-swatch');
      const rect=anchor?.getBoundingClientRect?.()||{left:ev?.clientX||900,top:ev?.clientY||240,right:(ev?.clientX||900)+24,bottom:(ev?.clientY||240)+20,width:24,height:20};
      const tCur=table(),seenCols=[];
      if(tCur){for(const c of tCur.columns){if(tCur.kind==='xy'&&c[0]===tCur.columns[0][0])continue;if(!seenCols.some(x=>x[0]===c[2]))seenCols.push([c[2],c[3]]);}}
      const gIdx=Math.max(0,seenCols.findIndex(x=>x[0]===gid));
      const gName=seenCols[gIdx]?.[1]||'';
      const resolved=obj?resolveSeriesColors(obj.style,gIdx,gid||seenCols[0]?.[0],gName,gIdx===0):null;
      const curHex=resolved?(role==='border'?resolved.borderColor:(role==='line'?resolved.lineColor:(role==='pointFill'?resolved.pointFillColor:resolved.fillColor))):(role==='border'?(obj?.style?.barBorderColor||'#172033'):'#2B4C7E');
      const cleanHex=/^#[0-9a-f]{6}$/i.test(curHex)?curHex:'#2B4C7E';
      ui.paletteDraft={id:'',label:'',colors:[cleanHex]};
      ui.colorPicker={idx:0,rect:{left:rect.left,top:rect.top,right:rect.right,bottom:rect.bottom,width:rect.width,height:rect.height},quickBar:true,allBars:!gid,groupId:gid||'',targetRole:role,...hexToHsv(cleanHex)};
    }else if(cmd==='wandCopy'){
      if(!obj)return;
      const snap={};
      for(const [k,v] of Object.entries(obj.style||{})){
        if(STYLE_WAND_SKIP.has(k))continue;
        if(k==='yAxis'){snap.yAxis={scale:v?.scale||'linear',tickDecimals:v?.tickDecimals??'auto'};continue;}
        snap[k]=JSON.parse(JSON.stringify(v));
      }
      ui.styleClipboard=snap;
      toast('已复制当前图外观样式，可点击「套用到其他图…」应用');
    }else if(cmd==='wandOpen'){
      if(!ui.styleClipboard&&obj){
        const snap={};
        for(const [k,v] of Object.entries(obj.style||{})){
          if(STYLE_WAND_SKIP.has(k))continue;
          if(k==='yAxis'){snap.yAxis={scale:v?.scale||'linear',tickDecimals:v?.tickDecimals??'auto'};continue;}
          snap[k]=JSON.parse(JSON.stringify(v));
        }
        ui.styleClipboard=snap;
      }
      const others=(w.graphs||[]).filter(x=>x.graphId!==ui.id).map(x=>x.graphId);
      ui.wandTargets=others;
      ui.modal='styleWand';
    }else if(cmd==='wandApply'){
      if(!ui.styleClipboard)return;
      const targets=(ui.wandTargets||[]).filter(id=>id!==ui.id);
      if(!targets.length)throw Error('请至少勾选一张目标图表');
      const srcId=ui.id;
      for(const gid of targets){
        await call('prism.graph.update_style',{graphId:gid,style:ui.styleClipboard});
      }
      const nextWs=await call('prism.workspace');
      w=nextWs;
      ui.modal=null;
      toast(`已将外观样式套用到 ${targets.length} 张图表（标题与数据已保留）`);
      if(srcId===ui.id){await preview();}
    }else if(cmd==='methodsOpen'){
      const aid=ui.group==='analysis'?ui.id:(ui.group==='graph'?obj?.analysisId:null);
      const gid=ui.group==='graph'?ui.id:null;
      if(!aid)throw Error('请先运行统计分析后再生成论文描述');
      const aObj=(w?.analyses||[]).find(x=>x.analysisId===aid);
      if(ui.pending||aObj?.status==='stale')throw Error('统计结果已过期，请先点击「刷新结果」重算后再生成论文描述');
      await flushExportStyle();
      ui.methodsReport=await call('reports.methods_text',{analysisId:aid,graphId:gid});
      ui.modal='methods';
    }else if(cmd==='methodsLang'){
      ui.methodsLang=arg==='zh'?'zh':'en';
    }else if(cmd==='methodsCopy'){
      const lang=ui.methodsLang==='zh'?'zh':'en';
      const txt=ui.methodsReport?.[lang]?.[arg||'combined']||'';
      if(!txt)return;
      await writeClipboardText(txt,ev);
      const lbl=arg==='methods'?'Methods 统计描述':(arg==='legend'?'图注（Figure Legend）':'完整 Methods + 图注');
      toast(`已复制${lang==='en'?'英文':'中文'} ${lbl} 到剪贴板`);
      return;
    }else if(cmd==='tplSaveOpen'){
      if(!obj||ui.group!=='graph')throw Error('请先选中一张科研图表');
      ui.tplNameDraft=ui.tplNameDraft||`${obj.name||'课题组'} 样式模板`;
      ui.modal='saveTemplate';
    }else if(cmd==='tplSaveConfirm'){
      if(!obj||ui.group!=='graph')throw Error('请先选中一张科研图表');
      const rawName=String($('p-tpl-name')?.value??ui.tplNameDraft??'').trim();
      if(!rawName)throw Error('请输入模板名称');
      const snap={};
      for(const [k,v] of Object.entries(obj.style||{})){
        if(STYLE_WAND_SKIP.has(k)||k==='previewTheme')continue;
        if(k==='yAxis'){snap.yAxis={scale:v?.scale||'linear',tickDecimals:v?.tickDecimals??'auto'};continue;}
        snap[k]=JSON.parse(JSON.stringify(v));
      }
      const out=await call('presets.templates.save',{name:rawName,style:snap});
      state.userPresets=out.presets||state.userPresets;
      ui.tplNameDraft='';
      ui.modal='templateLib';
      toast(`已保存跨项目模板「${rawName}」`);
    }else if(cmd==='tplLibOpen'){
      try{state.userPresets=await call('presets.get');}catch(_){}
      ui.modal='templateLib';
    }else if(cmd==='tplApplyOne'){
      const tpl=(state.userPresets?.graphTemplates||[]).find(x=>x.id===arg);
      if(!tpl||!obj||ui.group!=='graph')throw Error('未找到模板或目标图表');
      await call('prism.graph.update_style',{graphId:ui.id,style:tpl.style});
      w=await call('prism.workspace');
      ui.modal=null;
      toast(`已将模板「${tpl.name}」套用到当前图表（标题与数据已保留）`);
      await preview();
      render();return;
    }else if(cmd==='tplApplyAll'){
      const tpl=(state.userPresets?.graphTemplates||[]).find(x=>x.id===arg);
      if(!tpl)throw Error('未找到该模板');
      const graphs=w.graphs||[];
      if(!graphs.length)throw Error('当前项目没有可套用的图表');
      for(const g of graphs){
        await call('prism.graph.update_style',{graphId:g.graphId,style:tpl.style});
      }
      w=await call('prism.workspace');
      ui.modal=null;
      toast(`已将模板「${tpl.name}」套用到本项目全部 ${graphs.length} 张图表（标题与数据已保留）`);
      if(ui.group==='graph')await preview();
      render();return;
    }else if(cmd==='tplDelete'){
      const out=await call('presets.templates.delete',{id:arg});
      state.userPresets=out.presets||state.userPresets;
      toast('已删除图表模板');
    }else if(cmd==='palDelColor'){
      if(ui.paletteDraft&&ui.paletteDraft.colors.length>1){ui.paletteDraft.colors.splice(Number(arg),1);ui.colorPicker=null;}
    }else if(cmd==='palSave'){
      if(!ui.paletteDraft)return;
      const out=await call('presets.palette',{action:'save',id:ui.paletteDraft.id||undefined,label:ui.paletteDraft.label,colors:ui.paletteDraft.colors});
      w.capabilities.palettes={...w.capabilities.palettes,...Object.fromEntries(out.presets.customPalettes.map(p=>[p.id,p]))};
      ui.modal=null;ui.paletteDraft=null;ui.colorPicker=null;
      toast('已保存自定义配色，可跨图表复用');
      return style({palette:out.paletteId});
    }else if(cmd==='palDelete'){
      await call('presets.palette',{action:'delete',id:arg});
      const fallback=obj?.style?.palette===arg?'nature':obj?.style?.palette;
      const nextWs=await call('prism.workspace');
      w=nextWs;
      toast('已删除自定义配色');
      if(obj&&obj.style.palette===arg)return style({palette:fallback});
    }else if(cmd==='range')return style({yAxis:{mode:'manual',min:num('min'),max:num('max'),step:num('step')}});
    else if(cmd==='xrange')return style({xAxis:{mode:'manual',min:num('xmin'),max:num('xmax')}});
    else if(cmd==='dark')return style({previewTheme:isDarkPreviewTheme(obj.style)?'paper':'dark_preview'});
    else if(cmd==='grayscale'){ui.grayscalePreview=!ui.grayscalePreview;render();return;}
    else if(cmd==='toggleTransparentBg')return style({transparentBg:!obj?.style?.transparentBg});
    else if(cmd==='locateRef'){
      const ref=obj.style.referenceLines[Number(arg)];
      if(!ref)return;
      ui.refDraft={...ref};render();openPrismPop('refLine',$('p-refline-trigger'));
      const line=document.querySelector(`.prism-paper-canvas [data-ref-index="${Number(arg)}"]`);
      if(line){
        line.scrollIntoView({block:'nearest',inline:'nearest'});
        line.animate?.([{strokeWidth:6,stroke:'#f59e0b'},{strokeWidth:ref.width}],{duration:1300});
      }else{
        const input=$('p-refDraft.value');input?.focus();input?.select();
      }
      return;
    }
    else if(cmd==='refLinePresetY1'){
      if(!obj)return;
      const cur=Array.isArray(obj.style.referenceLines)?[...obj.style.referenceLines]:[];
      if(!cur.some(r=>r.axis==='y'&&Math.abs(Number(r.value)-1.0)<1e-9)){
        cur.push({axis:'y',value:1.0,style:'dashed',color:'#64748B',width:1.2,label:'Y = 1.0'});
      }
      toast('已添加 Y = 1.0 基准虚线');
      return style({referenceLines:cur});
    }else if(cmd==='refLineAdd'){
      if(!obj)return;
      const rd=ui.refDraft||{axis:'y',value:'1.0',style:'dashed',color:'#64748B',label:''};
      const vNum=Number(rd.value);
      if(!Number.isFinite(vNum))throw Error('请输入有效的参考线数值');
      const cur=Array.isArray(obj.style.referenceLines)?[...obj.style.referenceLines]:[];
      cur.push({axis:rd.axis==='x'?'x':'y',value:vNum,style:rd.style||'dashed',color:rd.color||'#64748B',width:1.2,label:String(rd.label||'').trim()});
      return style({referenceLines:cur});
    }else if(cmd==='refLineDel'){
      if(!obj)return;
      const idx=Number(arg);
      const cur=Array.isArray(obj.style.referenceLines)?obj.style.referenceLines.filter((_,k2)=>k2!==idx):[];
      return style({referenceLines:cur});
    }else if(cmd==='sigOvMode'){
      const idxC=arg.lastIndexOf(':');
      const pk=arg.slice(0,idxC),mode=arg.slice(idxC+1);
      if(!pk)return;
      const curMode=obj?.style?.sigOverrides?.[pk]?.labelMode;
      return style({sigOverrides:{[pk]:{labelMode:curMode===mode?'auto':mode,hidden:false}}});
    }else if(cmd==='sigOvReset'){
      if(!arg)return;
      return style({sigOverrides:{[arg]:null}});
    }else if(cmd==='resetAllSigOverrides'){
      return style({sigOverrides:{},sigOffsetY:0.0});
    }
    else if(cmd==='zoom'){
      if(!i){ui.zoomMode='fit';ui.zoom=0;applyAutoFit();return;}
      ui.zoomMode='manual';ui.zoom=clampNum(i,0.25,4.0);
      applyCanvasScale(ui.zoom);syncDirectOverlay();
      return;
    }
    else if(cmd==='plus'||cmd==='minus'){
      const base=ui.zoomMode==='fit'?(ui.fitScale||1):(ui.zoom||1);
      ui.zoomMode='manual';
      ui.zoom=clampNum(Math.round((base+(cmd==='plus'?0.2:-0.2))*100)/100,0.25,4.0);
      applyCanvasScale(ui.zoom);syncDirectOverlay();
      return;
    }
    else if(cmd==='place'){
      const f=get('figure',val('dest'));
      if(!f)return mutate('prism.figure.create',{preset:'2x2',slots:[{row:1,col:1,graphId:ui.id}]});
      const slot=f.slots.find(x=>!x.graphId);
      if(!slot)throw Error('没有空槽位');
      return mutate('prism.figure.update',{figureId:f.figureId,op:'assign_slot',payload:{slotId:slot.slotId,graphId:ui.id}});
    }else if(cmd==='empty')return updateFig('clear_slot',{slotId:arg});
    else if(cmd==='swap')return updateFig('swap_slots',{slotA:obj.slots[i].slotId,slotB:obj.slots[(i+1)%obj.slots.length].slotId});
    else if(cmd==='deleteFig')return updateFig('delete_figure',{});
    else if(cmd==='exportMenu'){openExportDropdown(ev?.target?.closest?.('[data-pcmd="exportMenu"]')||$('p-export-trigger'));return;}
    else if(cmd==='export'){return runExportAction('exportSvg');
    }else if(cmd==='exportPng'||cmd==='exportPdf'||cmd==='copyPng'||cmd==='copyVector'||cmd==='copyBitmap'){
      return runExportAction(cmd);
    }else if(cmd==='revealExport'){
      if(ui.lastExport?.savedPath){try{await call('host.revealExport',{path:ui.lastExport.relativePath||ui.lastExport.savedPath});}catch(_){}}
      return;
    }else if(['exclude','restore','clear'].includes(cmd)){
      const rg=selRange(t);
      ui.modal=null;ui.ctx=null;
      if(cmd==='clear')return clearRange(rg);
      if(cmd==='restore'){
        const c=loc(i,j),cell=t.layout.cells[c.columnId][c.row];
        if(!cell){toast('空格没有可排除的数值');render();return;}
        return mutate('prism.table.exclude',{tableId:t.tableId,cells:[c],action:'include'},true);
      }
      const cells=rangeCells(t,rg).filter(c=>!!t.layout.cells[c.columnId][c.row]);
      if(!cells.length){toast('空格没有可排除的数值');render();return;}
      const anchorCell=t.layout.cells[t.columns[rg.anchor.c][0]][rg.anchor.r];
      return mutate('prism.table.exclude',{tableId:t.tableId,cells,action:anchorCell?.excluded?'include':'exclude'},true);
    }else if(cmd==='cutRange'){ui.ctx=null;return cutRange(selRange(t),ev);
    }else if(cmd==='copyRange'){ui.ctx=null;return copyRange(selRange(t),ev);
    }else if(cmd==='pasteRange'){ui.ctx=null;return pasteAtSelection(null,ev);
    }else if(cmd==='clearRange'){ui.ctx=null;return clearRange(selRange(t));
    }else if(cmd==='insertGrpBefore'){ui.ctx=null;return insertGroupRelative(Number(arg),0);
    }else if(cmd==='insertGrpAfter'){ui.ctx=null;return insertGroupRelative(Number(arg),1);
    }else if(cmd==='restoreAll'){
      const cells=[];
      for(const [cid] of t.columns){
        for(const [r,c] of Object.entries(t.layout.cells[cid]||{})){
          if(c?.excluded)cells.push({row:Number(r),columnId:cid});
        }
      }
      ui.outlierOpen=false;
      if(cells.length)return mutate('prism.table.exclude',{tableId:t.tableId,cells,action:'include'},true);
    }else if(cmd==='insertRow'){
      ui.ctx=null;return struct('insert_row',{row:Number(arg)});
    }else if(cmd==='removeRowAt'){
      ui.ctx=null;return struct('remove_row',{row:Number(arg)});
    }else if(cmd==='removeRow'){
      return struct('remove_row',{row:ui.row});
    }else{
      ui.ctx=null;
      const {gs,ids,type}=groupValues(t),groupId=ids[i];
      if(cmd==='delete')return struct('delete_table',{});
      if(cmd==='more')return struct('add_'+type,{name:uniqueName(gs,'G')});
      if(cmd==='row')return struct('add_rows',{count:1});
      if(cmd==='drop')return struct('remove_'+type,{groupId,seriesId:groupId});
      if(cmd==='left'||cmd==='right'){
        const n=i+(cmd==='left'?-1:1);
        [ids[i],ids[n]]=[ids[n],ids[i]];
        return struct('reorder_groups',{groupIds:ids});
      }
      if(cmd==='sub')return struct('add_subcolumn',{groupId,name:uniqueName(gs[i].subcolumns,'Rep ')});
      if(cmd==='unsub')return struct('remove_subcolumn',{groupId,subcolumnId:gs[i].subcolumns[j].subcolumnId});
      if(cmd==='subleft'||cmd==='subright'){
        const subcolumnIds=gs[i].subcolumns.map(s=>s.subcolumnId);
        const n=j+(cmd==='subleft'?-1:1);
        [subcolumnIds[j],subcolumnIds[n]]=[subcolumnIds[n],subcolumnIds[j]];
        return struct('reorder_subcolumns',{groupId,subcolumnIds});
      }
    }
    render();
  }
  function change(key,v){
    const t=table(),[group,k]=key.split('.');
    if(key.startsWith('palColor:')||key.startsWith('palHex:')){
      const idx=Number(key.split(':')[1]);
      if(ui.paletteDraft&&/^#[0-9a-fA-F]{6}$/.test(String(v||'').trim())){
        const hx=String(v).trim().toUpperCase();
        ui.paletteDraft.colors[idx]=hx;
        if(ui.colorPicker&&ui.colorPicker.idx===idx)Object.assign(ui.colorPicker,hexToHsv(hx));
        render();
      }
      return;
    }else if(key==='palLabel'){
      if(ui.paletteDraft)ui.paletteDraft.label=String(v||'');
      return;
    }else if(key==='tplNameDraft'){
      ui.tplNameDraft=String(v||'');
      return;
    }else if(key==='excelPolicy'){ui.excelPolicy=v;return;
    }else if(key==='excelStrategy'){
      ui.excelStrategy=String(v||'timepoint_merge');
      render();
      return;
    }else if(key==='excelTableName'){
      ui.excelTableName=String(v||'');
      return;
    }else if(key.startsWith('syncMetric:')){
      const mk=key.slice(11),mode=ui.mode||w.imageSourceMeta?.modes?.[0];
      const cur=new Set(ui.syncSelected?.mode===mode?ui.syncSelected.metrics:defaultSyncMetrics(mode));
      if(v)cur.add(mk);else cur.delete(mk);
      ui.syncSelected={mode,metrics:[...cur]};
    }else if(key.startsWith('pairTarget:')){
      const tk=key.slice(11),pairs=w.imageSourceMeta?.wbSuggestedPairs||[];
      const matching=pairs.filter(x=>x.internalProtein===ui.pairInternal);
      const cur=new Set(ui.pairTargets?.length?ui.pairTargets:matching.map(x=>x.targetProtein));
      if(v)cur.add(tk);else cur.delete(tk);
      ui.pairTargets=[...cur];
    }else if(key==='pairInternal'){ui.pairInternal=v;ui.pairTargets=[];ui.pairCtrl='';}
    else if(key==='pairNormMode'){ui.pairNormMode=v;}
    else if(key==='pairCtrl'){ui.pairCtrl=v;}
    else if(key==='mode'){
      ui.mode=v;ui.syncSelected={mode:v,metrics:defaultSyncMetrics(v)};ui.syncTime='';ui.syncCh='';
    }else if(key==='time')ui.syncTime=v;
    else if(key==='channel')ui.syncCh=v;
    else if(key==='kind')ui.syncKind=v;
    else if(key.startsWith('wandTarget:')){
      const gid=key.slice(11),cur=new Set(ui.wandTargets||[]);
      if(v)cur.add(gid);else cur.delete(gid);
      ui.wandTargets=[...cur];
    }else if(key==='selectedSeries'){
      const gid=String(v||'');
      ui.selectedGroupId=gid||null;
      ui.selectedGroupName=(t&&gid)?(t.columns.find(c=>c[2]===gid)?.[3]||''):'';
      ui.inspectorTarget='series';
      ui.inspectorTab='series';
      ui.seriesScope='single';
      render();
      return;
    }else if(key==='s.controlWhiteBar'){
      const first=seriesIds(t)[0];
      return style({controlWhiteBar:v,seriesOverrides:{[first]:{fillColor:null,borderColor:null}}});
    }else if(key==='s.showCiBand'){
      return style({showConfidenceBand:true,showCiBand:v});
    }else if(key.startsWith('cs.')){
      return style(plotPatch(k,k==='openMarker'?v==='open':v));
    }else if(key.startsWith('sr.')){
      const sub=key.slice(3),gid=ui.selectedGroupId;
      if(!gid)return;
      const prop=sub==='barPattern'?'pattern':sub;
      return style({seriesOverrides:{[gid]:{[prop]:v}}});
    }else if(key==='s.yAxis.scale'){
      return style({yAxis:{scale:v}});
    }else if(key==='s.yAxis.tickDecimals'){
      return style({yAxis:{tickDecimals:v==='auto'?'auto':Number(v)}});
    }else if(key==='s.yAxis.breakEnabled'){
      return style({yAxis:{breakEnabled:!!v}});
    }else if(key==='s.yAxis.breakFrom'||key==='s.yAxis.breakTo'||key==='s.yAxis.breakGapPct'){
      const sub=key.slice(8);
      return style({yAxis:{[sub]:v===''||v==null?null:Number(v)}});
    }else if(key==='s.xAxis.labelAngle'){
      return style({xAxis:{labelAngle:Number(v)||0}});
    }else if(key==='s.minorTickCount'){
      return style({minorTickCount:Number(v)||0});
    }else if(key==='s.barBaseline'){
      if(v==null||!Number.isFinite(Number(v)))return;
      return style({barBaseline:Number(v)});
    }else if(key.startsWith('refDraft.')){
      const sub=key.slice(9);
      ui.refDraft={...(ui.refDraft||{axis:'y',value:'1.0',style:'dashed',color:'#64748B',label:''}),[sub]:v};
      return;
    }else if(group==='s'){
      const prop=({barFillOpacity:'fillOpacity',barStrokeWidth:'borderWidth',barPattern:'pattern',
        barBorderStyle:'borderStyle',pointSize:'pointSize',pointOpacity:'pointOpacity',pointShape:'pointShape',
        pointBorderWidth:'pointBorderWidth',errorBarWidth:'errorBarWidth'})[k];
      const patch={[k]:v};
      if(prop){
        const overrides=selected().style.seriesOverrides||{};
        patch.seriesOverrides=Object.fromEntries(Object.keys(overrides).filter(id=>prop in overrides[id]).map(id=>[id,{[prop]:null}]));
      }
      return style(patch);
    }
    else if(group==='sig'){
      const cid=key.slice(4);
      const patch={significanceVisibility:{[cid]:v}};
      if(v&&selected()?.style?.sigOverrides?.[cid]?.hidden)patch.sigOverrides={[cid]:{hidden:false}};
      return style(patch);
    }
    else if(group==='f'||group==='l')return updateFig('update_meta',group==='l'?{labelStyle:{[k]:v}}:{[k]:['widthMm','heightMm','gapMm','marginMm'].includes(k)?Number(v):(k==='fontFamily'?v||null:v)});
    else if(group==='slot')return updateFig(v?'assign_slot':'clear_slot',{slotId:k,graphId:v});
    else if(key==='preset')return updateFig('set_preset',{preset:v});
    else if(key==='analysisId')return style({},{analysisId:v||null});
    else if(key==='logScale')return style({xAxis:{logScale:v}});
    else if(key==='range'){
      ui.manual=v;
      if(v==='auto')return style({yAxis:{mode:'auto'}});
    }else if(key==='xrange'){
      ui.xmanual=v;
      if(v==='auto')return style({xAxis:{mode:'auto'}});
    }else if(key==='width'){ui.width=v;if(v==='85'||v==='175')ui.printWidthMm=Number(v);}
    else if(key==='dpi'){ui.dpi=Number(v)>=450?600:300;return;}
    else if(key==='svgWidthPx'){const n=Number(v);if(Number.isFinite(n)&&n>0)ui.svgWidthPx=n;return;}
    else if(key==='printWidthMm'){const n=Number(v);if(Number.isFinite(n)&&n>0)ui.printWidthMm=n;return;}
    else if(key==='custom'){
      const n=Number(v);
      if(Number.isFinite(n)&&n>0){
        if(ui.width==='px')ui.svgWidthPx=n;
        else ui.printWidthMm=n;
      }
      return;
    }
    else if(key==='title')return struct('rename_table',{name:v});
    else if(key==='test'){ui.test=v;ui.params={};ui.pending=true;}
    else if(ui.group==='analysis'&&!ui.modal){
      if(key.startsWith('c.')){
        const ck=key.slice(2);
        ui.params.constraints={...(ui.params.constraints||{})};
        if(v===''||v==null)delete ui.params.constraints[ck];
        else ui.params.constraints[ck]=Number(v);
      }else if(key.startsWith('pick:')){
        const id=key.slice(5),fit=['linear_regression','four_pl'].includes(ui.test);
        const name=fit?'selectedYSeriesIds':'selectedGroups';
        const ids=new Set(ui.params[name]||t.columns.slice(fit?1:0).map(c=>c[2]));
        if(v)ids.add(id);else ids.delete(id);
        ui.params[name]=[...ids];if(!ids.size)throw Error('请至少选择一组');
      }else ui.params[key]=v;
      ui.pending=true;
    }else return;
    render();
  }
  document.addEventListener('click',event=>{
    const sigCtxBtn=event.target.closest?.('[data-psig-ctx]');
    if(sigCtxBtn&&sigCtxTarget&&selected()){
      const act=sigCtxBtn.dataset.psigCtx,pk=sigCtxTarget;
      closeExportMenus();
      if(act==='hide')return enqueue(()=>style({sigOverrides:{[pk]:{hidden:true}}}));
      if(act==='reset')return enqueue(()=>style({sigOverrides:{[pk]:null}}));
      if(act==='stars'||act==='p'||act==='both')return enqueue(()=>style({sigOverrides:{[pk]:{labelMode:act,hidden:false}}}));
      return;
    }
    const legCtxBtn=event.target.closest?.('[data-pleg-ctx]');
    if(legCtxBtn&&selected()){
      const pos=legCtxBtn.dataset.plegCtx;
      closeExportMenus();
      if(pos==='hide')return enqueue(()=>style({legendOn:false}));
      if(pos==='resetOffset')return enqueue(()=>style({legendOn:true,legendPosition:'inside',legendOffsetX:0,legendOffsetY:0}));
      return enqueue(()=>style({legendOn:true,legendPosition:pos}));
    }
    const barApplyBtn=event.target.closest?.('[data-pbar-apply]');
    if(barApplyBtn&&barCtxTarget&&selected()){
      const raw=barApplyBtn.dataset.pbarApply||'';
      const idxColon=raw.indexOf(':');
      const prop=raw.slice(0,idxColon),valStr=raw.slice(idxColon+1);
      const gid=barCtxTarget.groupId;
      closeBarCtxMenu();
      return enqueue(()=>style({seriesOverrides:{[gid]:{[prop]:valStr}}}));
    }
    const barCtxBtn=event.target.closest?.('[data-pbar-ctx]');
    if(barCtxBtn&&barCtxTarget){
      const act=barCtxBtn.dataset.pbarCtx;
      const target=barCtxTarget;
      closeBarCtxMenu();
      if(act==='classicWhite'){
        return enqueue(()=>style({seriesOverrides:{[target.groupId]:{fillColor:'#FFFFFF',fillOpacity:1.0,borderColor:'#172033',borderWidth:1.5,borderStyle:'solid',pointFillColor:'#172033',pointBorderColor:'#172033',pattern:'none'}}}));
      }else if(act==='openInspector'){
        ui.inspectorTarget='series';ui.inspectorTab='series';ui.selectedGroupId=target.groupId;ui.selectedGroupName=target.groupName;ui.seriesScope='single';render();
      }else if(act==='hideGroup'&&selected()){
        const cur=new Set(selected().style?.hiddenGroups||[]);cur.add(target.groupId);
        return enqueue(()=>style({hiddenGroups:[...cur]}));
      }else if(act==='toggleDivider'&&selected()){
        const cur=new Set(selected().style?.groupDividers||[]);
        if(cur.has(target.groupId))cur.delete(target.groupId);else cur.add(target.groupId);
        return enqueue(()=>style({groupDividers:[...cur]}));
      }else if(act==='rename'){
        const svg=$('stage')?.querySelector?.('.prism-paper-canvas svg');
        const labelNode=svg?.querySelector?.(`[data-role="group-label"][data-group-id="${target.groupId}"]`);
        if(labelNode)openCanvasEditorForNode(labelNode);
        else toast('当前图型不支持直接重命名该组');
      }else if((act==='color'||act==='borderColorPop')&&selected()){
        const st=selected().style;
        const ov=st.seriesOverrides?.[target.groupId]||{};
        const isBorder=act==='borderColorPop';
        const curHex=isBorder?(ov.borderColor||st.barBorderColor||'#172033'):(ov.fillColor||'#2B4C7E');
        const cleanHex=/^#[0-9a-f]{6}$/i.test(curHex)?curHex:'#2B4C7E';
        ui.paletteDraft={id:'',label:'',colors:[cleanHex]};
        const hsv=hexToHsv(cleanHex);
        ui.colorPicker={idx:0,rect:target.barRect,quickBar:true,groupId:target.groupId,targetRole:isBorder?'border':'fill',...hsv};
        render();
      }
      return;
    }
    const barSubBtn=event.target.closest?.('[data-pbar-sub]');
    if(barSubBtn&&barCtxTarget){openBarCtxSubmenu(barSubBtn.dataset.pbarSub,barSubBtn);return;}
    // Click-to-edit selection on Prism SVG canvas (blank / bar / box / violin / X or Y axis / sig brackets).
    if(state.scene==='data'&&ui.group==='graph'&&selected()&&!ui.canvasEdit&&!ui.modal&&event.target.closest?.('.prism-paper-canvas')&&!event.target.closest?.('[data-direct-handle]')&&!event.target.closest?.('[data-legend-drag]')){
      const barHit=event.target.closest?.('[data-series-id],[data-role="point"][data-group-id],rect[data-role="bar"],rect[data-role="box"],path[data-role="violin"]');
      const axHit=event.target.closest?.('line[data-role="x-axis"],line[data-role="y-axis"],[data-role="y-tick-max"]');
      const sigHit=event.target.closest?.('[data-role="sig-brackets"],[data-role="sig-star"]');
      const gid=barHit?.getAttribute?.('data-outcome-id')||barHit?.getAttribute?.('data-series-id')||barHit?.getAttribute?.('data-group-id');
      if(gid&&seriesIds(table()).includes(gid)){
        const gname=barHit.getAttribute('data-outcome-name')||barHit.getAttribute('data-group-name')||'';
        if(ui.inspectorTarget!=='series'||ui.selectedGroupId!==gid||ui.inspectorTab!=='series'||ui.seriesScope!=='single'){
          ui.inspectorTarget='series';ui.inspectorTab='series';ui.selectedGroupId=gid;ui.selectedGroupName=gname;ui.seriesScope='single';render();
        }
      }else if(axHit){
        if(ui.inspectorTarget!=='axis'||ui.inspectorTab!=='axes'){ui.inspectorTarget='axis';ui.inspectorTab='axes';ui.selectedGroupId=null;render();}
      }else if(sigHit){
        if(ui.inspectorTab!=='sig'){ui.inspectorTab='sig';render();}
      }else if(event.target.closest?.('svg')&&!event.target.closest?.('[data-role="chart-title"],[data-role="x-axis-title"],[data-role="y-axis-title"],[data-role="group-label"]')){
        if(ui.inspectorTarget!=='chart'||ui.inspectorTab!=='overview'){ui.inspectorTarget='chart';ui.inspectorTab='overview';ui.selectedGroupId=null;render();}
      }
    }
    const dpiBtn=event.target.closest?.('[data-pexport-dpi]');
    if(dpiBtn){
      ui.dpi=Number(dpiBtn.dataset.pexportDpi)>=450?600:300;
      for(const b of document.querySelectorAll?.('[data-pexport-dpi]')||[]){
        b.classList?.toggle('is-active',Number(b.dataset.pexportDpi)===ui.dpi);
      }
      return;
    }
    const subBtn=event.target.closest?.('[data-pexport-sub]');
    if(subBtn){openPaperCtxSubmenu(subBtn);return;}
    const expItem=event.target.closest?.('[data-pexport-cmd]');
    if(expItem){
      const k=expItem.dataset.pexportCmd;
      closeExportMenus();
      if(k==='openMethods')return enqueue(()=>command('methodsOpen','',event));
      if(k==='openExportSettings')return enqueue(()=>command('modal','export',event));
      return enqueue(()=>runExportAction(k));
    }
    const el=event.target.closest?.('[data-pcmd]');
    if(el&&!el.disabled){
      if(el.dataset.pcmd==='exportMenu'){openExportDropdown(el);return;}
      if(el.dataset.pcmd==='popToggle'){openPrismPop(el.dataset.arg,el);return;}
      const keepPopOpen=ui.pop==='view'&&['dark','grayscale','toggleTransparentBg'].includes(el.dataset.pcmd);
      if(!keepPopOpen)closeExportMenus();
      if(ui.ctx&&!event.target.closest?.('#p-ctx-menu')&&!['itemMenu','colMenu'].includes(el.dataset.pcmd))ui.ctx=null;
      if(['run','excelCommit','excelPickFiles','cleanupApply'].includes(el.dataset.pcmd)){
        if(ui.submitting)return;
        const current=ui;current.submitting=true;
        return enqueue(async()=>{
          try{await command(el.dataset.pcmd,el.dataset.arg||'',event);}
          finally{current.submitting=false;}
        });
      }
      return enqueue(()=>command(el.dataset.pcmd,el.dataset.arg||'',event));
    }
    if(event.target.closest?.('#p-ui-popover'))return;
    if(!event.target.closest?.('#p-export-menu')&&!event.target.closest?.('#p-paper-ctx-menu')&&!event.target.closest?.('#p-paper-ctx-sub')&&!event.target.closest?.('#p-bar-ctx-menu')&&!event.target.closest?.('#p-bar-ctx-sub')&&!event.target.closest?.('#p-legend-ctx-menu')&&!event.target.closest?.('#p-sig-ctx-menu'))closeExportMenus();
    if(ui.ctx&&!event.target.closest?.('#p-ctx-menu')){ui.ctx=null;render();}
  });
  document.addEventListener('pointerover',event=>{
    const barSubBtn=event.target.closest?.('[data-pbar-sub]');
    if(barSubBtn&&barCtxTarget){openBarCtxSubmenu(barSubBtn.dataset.pbarSub,barSubBtn);return;}
    if(document.getElementById?.('p-bar-ctx-menu')&&event.target.closest?.('#p-bar-ctx-menu')&&!event.target.closest?.('[data-pbar-sub]')){
      document.getElementById?.('p-bar-ctx-sub')?.remove?.();
    }
    const subBtn=event.target.closest?.('[data-pexport-sub]');
    if(subBtn){openPaperCtxSubmenu(subBtn);return;}
    if(document.getElementById?.('p-paper-ctx-menu')&&event.target.closest?.('#p-paper-ctx-menu')&&!event.target.closest?.('[data-pexport-sub]')){
      document.getElementById?.('p-paper-ctx-sub')?.remove?.();
      for(const el of document.querySelectorAll?.('[data-pexport-sub]')||[])el.classList?.remove('is-open');
    }
  });
  document.addEventListener('dblclick',event=>{
    if(state.scene!=='data'||!w)return;
    const item=event.target.closest?.('[data-ptree-ctx]');
    if(item){
      const [k,id]=item.dataset.ptreeCtx.split(':');
      ui.renaming={scope:'item',kind:k,id};ui.ctx=null;render();return;
    }
    const rowRn=event.target.closest?.('[data-prow-rename]');
    if(rowRn&&ui.group==='table'&&['grouped','contingency'].includes(table()?.kind)){
      ui.renaming={scope:'row',row:Number(rowRn.dataset.prowRename)};ui.ctx=null;render();return;
    }
    const col=event.target.closest?.('[data-pcol-ctx]');
    if(col){
      const parts=col.dataset.pcolCtx.split(':');
      ui.renaming=parts[0]==='sub'?{scope:'col',kind:'sub',index:Number(parts[1]),sub:Number(parts[2])}:
        {scope:'col',kind:'grp',index:Number(parts[1])};
      ui.ctx=null;render();return;
    }
    const roleNode=event.target.closest?.('[data-role]');
    if(roleNode&&ui.group==='graph'&&selected()){
      if(openCanvasEditorForNode(roleNode))return;
    }
    const cellTd=event.target.closest?.('[data-pcell-td]')||event.target.closest?.('[data-pcell]');
    if(cellTd&&ui.group==='table'&&table()){
      const key=cellTd.dataset.pcellTd||cellTd.dataset.pcell;
      if(key){const [r,c]=key.split(':').map(Number);enterEditMode(r,c,{selectAll:false});}
    }
  });
  document.addEventListener('input',e=>{
    if(state.scene!=='data'||!w)return;
    const el=e.target;
    if(el?.id==='p-tree-search'){
      ui.treeQuery=el.value||'';
      const tree=$('p-tree');
      if(tree)tree.innerHTML=treeGroupsHtml();
      const clr=document.querySelector?.('.ps5-tree-search-clear');
      if(!ui.treeQuery&&clr)clr.remove?.();
      else if(ui.treeQuery&&!clr&&el.parentElement?.appendChild){
        const btn=document.createElement('button');
        btn.type='button';btn.className='ps5-tree-search-clear';btn.dataset.pcmd='clearTreeSearch';
        btn.setAttribute?.('aria-label','清空筛选');btn.textContent='×';
        el.parentElement.appendChild(btn);
      }
      return;
    }
    if(el?.dataset?.pcanvasedit&&ui.group==='graph'&&selected()){
      if(ui.canvasEdit){
        ui.canvasEdit.value=el.value;
        const fs=ui.canvasEdit.typ?.fontSize||14;
        const vw=typeof window!=='undefined'&&window.innerWidth>0?window.innerWidth:1360;
        const nextW=Math.round(clampNum(Math.max(el.value.length*fs*1.02+28,76),76,Math.min(560,vw-32)));
        el.style.width=nextW+'px';
      }
      return;
    }
    const key=el?.dataset?.pfield;
    if(!key)return;
    if(key==='palLabel'&&ui.paletteDraft){ui.paletteDraft.label=el.value;return;}
    if(key.startsWith('refDraft.')){
      const sub=key.slice(9);
      ui.refDraft={...(ui.refDraft||{axis:'y',value:'1.0',style:'dashed',color:'#64748B',label:''}),[sub]:el.value};
      return;
    }
    if(key.startsWith('palHex:')&&ui.paletteDraft){
      const idx=Number(key.split(':')[1]);
      if(/^#[0-9a-fA-F]{6}$/.test(el.value.trim())){
        const hx=el.value.trim().toUpperCase();
        ui.paletteDraft.colors[idx]=hx;
        if(ui.colorPicker&&ui.colorPicker.idx===idx){
          Object.assign(ui.colorPicker,hexToHsv(hx));
          updateColorLiveDom();
        }
      }
      return;
    }
    if(ui.group==='graph'&&selected()&&key.startsWith('cs.')&&el.type==='range'){
      const num=Number(el.value),pv=$('pv-'+key.replace(/\./g,'-'));
      if(pv)pv.textContent=String(num);
      scheduleGraphSync(ui.id,plotPatch(key.slice(3),num));
    }else if(ui.group==='graph'&&selected()&&key.startsWith('s.')){
      const sub=key.slice(2);
      if(['title','xLabel','yLabel'].includes(sub)){
        selected().style[sub]=el.value;
        applyLiveGraphDom(key,el.value);
        scheduleGraphSync(ui.id,{[sub]:el.value},sub==='title'?{name:el.value}:{});
      }else if(['barFillOpacity','pointOpacity','pointSize','barStrokeWidth','titleFontSize','axisLabelFontSize','barWidthPct','errorBarWidth','errorBarCapWidth','lineWidth','axisLineWidth','tickLength','tickFontSize','groupLabelFontSize','pointBorderWidth'].includes(sub)){
        const numVal=el.value===''?null:Number(el.value);
        if(numVal==null||!Number.isFinite(numVal))return;
        selected().style[sub]=numVal;
        applyLiveGraphDom(key,numVal);
        scheduleGraphSync(ui.id,{[sub]:numVal});
      }
    }else if(ui.group==='graph'&&selected()&&key.startsWith('sr.')&&ui.selectedGroupId){
      const sub=key.slice(3),numVal=el.value===''?null:Number(el.value);
      if(['fillOpacity','borderWidth','lineWidth','pointSize','pointOpacity','pointBorderWidth','errorBarWidth'].includes(sub)&&numVal!=null&&Number.isFinite(numVal)){
        const pv=$('pv-'+key.replace(/\./g,'-'));if(pv)pv.textContent=trimNum(numVal.toFixed(sub==='fillOpacity'||sub==='pointOpacity'?2:1));
        scheduleGraphSync(ui.id,{seriesOverrides:{[ui.selectedGroupId]:{[sub]:numVal}}});
      }
    }else if(ui.group==='figure'&&selected()&&key==='f.title'){
      selected().title=el.value;
      const svg=$('stage')?.querySelector?.('.prism-figure-stage .prism-paper-canvas svg text');
      if(svg)svg.textContent=el.value;
      scheduleFigureTitleSync(ui.id,el.value);
    }
  });
  function commit(el,next,opts={}){
    const [row,i]=el.dataset.pcell.split(':').map(Number),t=table(),columnId=t.columns[i][0];
    const cell=t.layout.cells[columnId][row],rawStr=String(cell?.value??'');
    const unit=el.dataset.unit||t.source?.unit||'';
    const shownStr=cell?fmtCell(cell.value,unit):'';
    const value=el.value;
    // Never overwrite full raw precision when the user blurred an untouched formatted cell.
    if(value===rawStr||(el.dataset.editing!=='1'&&value===shownStr)){
      el.value=shownStr;delete el.dataset.editing;ui.sel.editing=false;
      if(next)move(...next,opts);else paintSelectionClasses();
      return;
    }
    el.dataset.committed=value;delete el.dataset.editing;ui.sel.editing=false;
    const origin={projectId:state.project?.projectId,projectSessionId:state.project?.projectSessionId};
    const key='cell:'+t.tableId+':'+columnId+':'+row;
    const write=async()=>{
      if(opts.growRow&&row===t.rowCount)await mutate('prism.table.structure',{tableId:t.tableId,op:'add_rows',payload:{count:1}},true);
      await mutate('prism.table.edit',{...origin,tableId:t.tableId,edits:[{row,columnId,value}]},true);
      if(state.scene==='data'&&table()?.tableId===t.tableId&&ui.group==='table')move(...(next||[ui.row,ui.col]),opts);
    };
    submitSync(key,write);
    return pendingSync;
  }
  document.addEventListener('change',e=>{
    const el=e.target,key=el.dataset?.pfield;
    if(e.isComposing)return;
    if(ui.modal==='cleanup'&&(el.dataset?.clean||key?.startsWith('clean.'))){
      const plan=ui.cleanup,top=document.querySelector('.p62-tree').scrollTop;
      if(el.dataset.clean)plan.chosen[el.checked?'add':'delete'](el.dataset.clean);
      else plan[key.slice(6)]=el.type==='checkbox'?el.checked:el.value;
      render();if(el.dataset.clean)document.querySelector('.p62-tree').scrollTop=top;
      return;
    }
    if(el.id==='p-excel-file-input'){
      const files=Array.from(el.files||[]);
      if(!files.length)return;
      Promise.all(files.map(async f=>{
        const buf=await f.arrayBuffer();
        const bytes=new Uint8Array(buf);
        let bin='';const chunk=0x8000;
        for(let i=0;i<bytes.length;i+=chunk)bin+=String.fromCharCode.apply(null,bytes.subarray(i,i+chunk));
        return {name:f.name,contentBase64:btoa(bin)};
      })).then(list=>{
        ui.excelQueuedFiles=list;ui.error='';render();
      }).catch(err=>{ui.error=err?.message||'读取文件失败';render();});
      return;
    }
    if(el.dataset?.pexportTransparent){
      return enqueue(()=>style({transparentBg:!!el.checked}));
    }
    if(el.dataset?.pcell&&el.dataset.committed!==el.value)return commit(el);
    if(el.dataset?.prename&&ui.renaming)return enqueue(()=>commitRename(el.dataset.prename,el.value));
    if(key){
      const value=el.type==='checkbox'?el.checked:(el.type==='number'||el.type==='range')?(el.value===''?null:Number(el.value)):el.value;
      return enqueue(()=>change(key,value));
    }
  });
  function move(row,col,opts={}){
    const t=table();if(!t)return;
    const p=clampRC(t,row,col);
    ui.sel.anchor=p;ui.sel.focus={...p};ui.sel.editing=false;syncSelToLegacy();
    revealRow(t,p.r);
    paintSelectionClasses();
    const el=$('pc-'+p.r+':'+p.c);
    if(el){
      suppressFocusEdit=!!opts.selectedOnly;
      try{el.focus();if(!opts.selectedOnly)el.select?.();}finally{suppressFocusEdit=false;}
    }
  }
  document.addEventListener('focusin',e=>{
    const el=e.target;
    if(el?.dataset?.pcell){
      const [r,c]=el.dataset.pcell.split(':').map(Number);
      if(suppressFocusEdit){ui.row=r;ui.col=c;return;}
      ui.sel.anchor={r,c};ui.sel.focus={r,c};ui.sel.editing=true;syncSelToLegacy();
      el.readOnly=false;
      delete el.dataset.committed;
      // Restore full IEEE-754 precision for editing.
      if(el.dataset.raw!==undefined){el.value=el.dataset.raw;el.dataset.editing='1';}
      paintSelectionClasses();
    }
  });
  document.addEventListener('focusout',e=>{
    const el=e.target;
    if(el?.dataset?.pcanvasedit&&ui.canvasEdit&&!e.isComposing){
      if(e.relatedTarget?.closest?.('#p-acad-bar'))return;
      closeCanvasEdit(true);return;
    }
    if(el?.dataset?.pcell&&el.dataset.editing==='1'){
      const t=table();if(!t)return;
      const [row,i]=el.dataset.pcell.split(':').map(Number),cid=t.columns[i]?.[0];
      const cell=cid&&t.layout.cells[cid][row];
      if(el.value===String(cell?.value??'')){
        el.value=cell?fmtCell(cell.value,el.dataset.unit||t.source?.unit||''):'';
        delete el.dataset.editing;
        ui.sel.editing=false;
        paintSelectionClasses();
      }
    }
  });
  document.addEventListener('copy',e=>{
    if(state.scene!=='data'||ui.group!=='table'||!table()||ui.sel.editing||ui.modal||ui.renaming)return;
    const tag=String(e.target?.tagName||'').toUpperCase();
    if(tag==='TEXTAREA'||(tag==='INPUT'&&!e.target.dataset?.pcell))return;
    copyRange(selRange(table()),e);
  });
  document.addEventListener('cut',e=>{
    if(state.scene!=='data'||ui.group!=='table'||!table()||ui.sel.editing||ui.modal||ui.renaming)return;
    const tag=String(e.target?.tagName||'').toUpperCase();
    if(tag==='TEXTAREA'||(tag==='INPUT'&&!e.target.dataset?.pcell))return;
    enqueue(()=>cutRange(selRange(table()),e));
  });
  document.addEventListener('paste',e=>{
    if(state.scene!=='data')return;
    const text=e.clipboardData?.getData?.('text/plain')||'';
    if(e.target?.dataset?.pcell&&(!ui.sel.editing||/[\n\r\t]/.test(text))){
      e.preventDefault();return enqueue(()=>pasteAtSelection(text,e));
    }
  });
  document.addEventListener('contextmenu',e=>{
    if(state.scene!=='data'||!w)return;
    const item=e.target.closest?.('[data-ptree-ctx]');
    if(item){e.preventDefault();const [k,id]=item.dataset.ptreeCtx.split(':');ui.ctx={scope:'item',kind:k,id,x:e.clientX,y:e.clientY};render();return;}
    const col=e.target.closest?.('[data-pcol-ctx]');
    if(col){
      e.preventDefault();const parts=col.dataset.pcolCtx.split(':');
      ui.ctx=parts[0]==='sub'?{scope:'col',index:Number(parts[1]),sub:Number(parts[2]),x:e.clientX,y:e.clientY}:{scope:'col',index:Number(parts[1]),x:e.clientX,y:e.clientY};
      render();return;
    }
    const rn=e.target.closest?.('[data-prow-ctx]');
    if(rn){e.preventDefault();ui.ctx={scope:'row',row:Number(rn.dataset.prowCtx),x:e.clientX,y:e.clientY};render();return;}
    const key=e.target.dataset?.pcell||e.target.closest?.('[data-pcell-ctx]')?.dataset?.pcellCtx;
    if(key&&table()){
      e.preventDefault();
      const [r,c]=key.split(':').map(Number),rg=selRange(table());
      const inside=r>=rg.rMin&&r<=rg.rMax&&c>=rg.cMin&&c<=rg.cMax;
      if(!inside){ui.sel={anchor:{r,c},focus:{r,c},editing:false};syncSelToLegacy();}
      ui.ctx={scope:'cell',row:r,col:c,x:e.clientX,y:e.clientY};render();return;
    }
    if((ui.group==='graph'||ui.group==='figure')&&!ui.canvasEdit&&e.target.closest?.('.prism-paper-canvas')){
      const sigHandle=ui.group==='graph'?(e.target.closest?.('[data-direct-handle="sig-single-bracket"]')||e.target.closest?.('[data-pair-key]')):null;
      if(sigHandle){
        const pk=sigHandle.dataset?.pairKey||sigHandle.getAttribute?.('data-pair-key')||'';
        if(pk){
          e.preventDefault();
          openSigCtxMenu(pk,e.clientX,e.clientY);
          return;
        }
      }
      const legNode=ui.group==='graph'?(e.target.closest?.('[data-legend-drag]')||e.target.closest?.('[data-role="legend"]')):null;
      if(legNode){
        e.preventDefault();
        openLegendCtxMenu(e.clientX,e.clientY);
        return;
      }
      const barNode=ui.group==='graph'?e.target.closest?.('[data-role="bar"]'):null;
      if(barNode){
        e.preventDefault();
        openBarCtxMenu(barNode,e.clientX,e.clientY);
        return;
      }
      e.preventDefault();
      openPaperCtxMenu(e.clientX,e.clientY);
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.isComposing||e.keyCode===229)return;
    const el=e.target;
    if(e.key==='Escape'&&panelDrag){panelDrag.cancelled=true;panelDrag.clear();return;}
    if(el?.dataset?.panel!=null&&ui.group==='figure'&&selected()){
      const f=selected(),i=Number(el.dataset.panel),c=i%f.cols;
      const d={ArrowLeft:c?-1:0,ArrowRight:c<f.cols-1?1:0,ArrowUp:-f.cols,ArrowDown:f.cols}[e.key];
      if(d!=null){e.preventDefault();if(d)swapPanels(f,i,i+d);return;}
    }
    if(el?.dataset?.pcanvasedit){
      if(e.key==='Escape'){e.preventDefault();closeCanvasEdit(false);return;}
      if(e.key==='Enter'){e.preventDefault();closeCanvasEdit(true);return;}
      return;
    }
    if(el?.dataset?.prename){
      if(e.key==='Escape'){e.preventDefault();ui.renaming=null;render();return;}
      if(e.key==='Enter'){e.preventDefault();return enqueue(()=>commitRename(el.dataset.prename,el.value));}
      return;
    }
    if(e.key==='Escape'&&ui.pop){
      e.preventDefault();closePrismPop(true);return;
    }
    if(e.key==='Escape'&&(ui.exportMenuOpen||ui.paperCtxOpen||ui.legendCtxOpen||ui.colorPicker||ui.modal||ui.ctx||ui.outlierOpen)){
      closeExportMenus();
      if(ui.colorPicker){ui.colorPicker=null;render();return;}
      ui.modal=null;ui.ctx=null;ui.outlierOpen=false;render();return;
    }
    if(state.scene==='data'&&(ui.group==='graph'||ui.group==='figure')&&!ui.modal&&!ui.renaming&&!ui.canvasEdit&&(e.metaKey||e.ctrlKey)&&e.shiftKey&&e.key.toLowerCase()==='c'){
      const tag=String(e.target?.tagName||'').toUpperCase();
      if(tag!=='INPUT'&&tag!=='TEXTAREA'&&tag!=='SELECT'&&!e.target?.isContentEditable){
        e.preventDefault();closeExportMenus();
        return enqueue(()=>runExportAction('copyVector'));
      }
    }
    const inTable=state.scene==='data'&&ui.group==='table'&&!ui.modal&&!ui.renaming&&!!table();
    if(inTable&&!ui.sel.editing&&(e.metaKey||e.ctrlKey)){
      const k=e.key.toLowerCase();
      if(k==='z'){e.preventDefault();return enqueue(()=>runHistory(e.shiftKey?'redo':'undo'));}
      if(k==='a'){e.preventDefault();const t=table();ui.sel={anchor:{r:1,c:0},focus:{r:t.rowCount,c:t.columns.length-1},editing:false};syncSelToLegacy();paintSelectionClasses();return;}
      if(k==='c'){e.preventDefault();return enqueue(()=>copyRange(selRange(table()),e));}
      if(k==='x'){e.preventDefault();return enqueue(()=>cutRange(selRange(table()),e));}
      if(k==='v'){e.preventDefault();return enqueue(()=>pasteAtSelection(null,e));}
    }
    if(!el?.dataset?.pcell)return;
    const t=table(),[r,c]=el.dataset.pcell.split(':').map(Number);
    if(e.key==='Escape'){
      e.preventDefault();
      const cell=t.layout.cells[t.columns[c][0]][r];
      el.value=cell?fmtCell(cell.value,el.dataset.unit||t.source?.unit||''):'';
      delete el.dataset.editing;ui.sel.editing=false;
      el.readOnly=true;paintSelectionClasses();
      el.select?.();return;
    }
    if(e.key==='F2'){e.preventDefault();enterEditMode(r,c,{selectAll:false});return;}
    if(!ui.sel.editing&&(e.key==='Delete'||e.key==='Backspace')){
      e.preventDefault();return enqueue(()=>clearRange(selRange(t)));
    }
    if(e.shiftKey&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)&&!ui.sel.editing){
      e.preventDefault();
      const sd={ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1]}[e.key];
      setSelection(ui.sel.focus.r+sd[0],ui.sel.focus.c+sd[1],{extend:true,editing:false,skipFocus:true});
      return;
    }
    if(!ui.sel.editing&&e.key.length===1&&!e.metaKey&&!e.ctrlKey&&!e.altKey){
      e.preventDefault();enterEditMode(r,c,{replaceChar:e.key});return;
    }
    if(ui.sel.editing&&el.selectionEnd===el.selectionStart&&((e.key==='ArrowLeft'&&el.selectionStart>0)||(e.key==='ArrowRight'&&el.selectionEnd<el.value.length)))return;
    const d=e.shiftKey?-1:1;
    const delta={Tab:[0,d],Enter:[d,0],ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1]}[e.key];
    if(!delta)return;
    e.preventDefault();
    let [row,col]=[r+delta[0],c+delta[1]];
    if(e.key==='Tab'&&(col<0||col>=t.columns.length)){row+=d;col=d===1?0:t.columns.length-1;}
    const growRow=e.key==='Enter'&&d===1&&r===t.rowCount&&el.dataset.editing==='1'&&el.value!==String(cellAt(t,r,c)?.value??'');
    const nextRow=growRow?t.rowCount+1:Math.min(t.rowCount,Math.max(1,row));
    const nextCol=Math.min(t.columns.length-1,Math.max(0,col));
    return commit(el,[nextRow,nextCol],{growRow,selectedOnly:!ui.sel.editing&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)});
  });
  document.addEventListener('pointerdown',e=>{
    const panel=e.target.closest?.('[data-panel]');
    if(panel&&ui.group==='figure'&&!e.target.closest('button,select,input')){
      const f=selected();
      if(beginDrag(e,panel,ok=>{
        const d=panelDrag;panelDrag=null;d.clear();
        if(ok&&!d.cancelled&&d.over)swapPanels(f,Number(panel.dataset.panel),Number(d.over.dataset.panel));
      })){
        panel.focus({preventScroll:true});
        panelDrag={id:e.pointerId,panel,clear(){
          panel.classList.remove('is-moving');this.over?.classList.remove('is-destination');
        }};
      }
      return;
    }
    const acadBtn=e.target.closest?.('[data-pacad]');
    if(acadBtn&&ui.canvasEdit){
      e.preventDefault();
      const spec=acadBtn.dataset.pacad||'';
      if(spec==='bold')insertAcadToken('bold');
      else if(spec==='sup')insertAcadToken('sup');
      else if(spec==='sub')insertAcadToken('sub');
      else if(spec.startsWith('ins:'))insertAcadToken('ins',spec.slice(4));
      return;
    }
    const legHandle=e.target.closest?.('[data-legend-drag]');
    if(legHandle&&ui.group==='graph'&&selected()&&e.button===0){
      const canvas=$('stage')?.querySelector?.('.prism-paper-canvas');
      const svg=canvas?.querySelector?.('svg');
      const legG=svg?.querySelector?.('g[data-role="legend"][data-legend-pos="inside"]');
      const geo=svgGeometryInfo(svg);
      const st=selected().style;
      if(legG&&geo&&beginDrag(e,legHandle,completed=>{
        const d=legendDrag;legendDrag=null;
        canvas?.classList?.remove('is-direct-dragging');
        legHandle.classList?.remove('is-dragging');
        hideDirectPill();
        if(completed&&d?.moved){
          void enqueue(()=>style({legendOffsetX:d.nextX,legendOffsetY:d.nextY}));
        }else if(d?.legG){
          if(d.prevTransform!=null)d.legG.setAttribute('transform',d.prevTransform);
          else d.legG.removeAttribute?.('transform');
          if(d.legHandle){
            d.legHandle.style.left=`${d.origLeft.toFixed(1)}px`;
            d.legHandle.style.top=`${d.origTop.toFixed(1)}px`;
          }
        }
      })){
        canvas?.classList?.add('is-direct-dragging');
        legHandle.classList?.add('is-dragging');
        const legRectEl=legG.querySelector?.('rect');
        let bx=0,by=0,bw=124,bh=60;
        if(legRectEl){
          bx=Number(legRectEl.getAttribute?.('x'))||0;
          by=Number(legRectEl.getAttribute?.('y'))||0;
          bw=Number(legRectEl.getAttribute?.('width'))||124;
          bh=Number(legRectEl.getAttribute?.('height'))||60;
        }else if(typeof legG.getBBox==='function'){
          try{const bb=legG.getBBox();bx=bb.x;by=bb.y;bw=bb.width;bh=bb.height;}catch(_){}
        }
        const minStepX=Math.min(0,6-bx),maxStepX=Math.max(0,geo.vbW-bw-6-bx);
        const minStepY=Math.min(0,6-by),maxStepY=Math.max(0,geo.vbH-bh-6-by);
        const origLeft=parseFloat(legHandle.style.left)||0;
        const origTop=parseFloat(legHandle.style.top)||0;
        legendDrag={
          id:e.pointerId,legG,legHandle,geo,startX:e.clientX,startY:e.clientY,
          baseX:Number(st.legendOffsetX||0),baseY:Number(st.legendOffsetY||0),
          minStepX,maxStepX,minStepY,maxStepY,origLeft,origTop,
          prevTransform:legG.getAttribute?.('transform'),nextX:Number(st.legendOffsetX||0),nextY:Number(st.legendOffsetY||0),moved:false,
        };
      }
      return;
    }
    if(ui.colorPicker&&!e.target.closest?.('#p-color-popover')&&!e.target.closest?.('.prism-swatch-btn')&&!e.target.closest?.('.ps4-mini-swatch')){
      ui.colorPicker=null;render();
    }
    const selAll=e.target.closest?.('[data-pselect-all]');
    if(selAll&&ui.group==='table'&&table()&&e.button===0){
      const t=table();ui.sel={anchor:{r:1,c:0},focus:{r:t.rowCount,c:t.columns.length-1},editing:false};
      syncSelToLegacy();paintSelectionClasses();e.preventDefault();return;
    }
    const colDragTh=e.target.closest?.('[data-pcol-drag]');
    if(colDragTh&&ui.group==='table'&&table()&&!e.target.closest?.('.pux-th-more')&&!e.target.closest?.('.pux-inline-rename')&&e.button===0){
      const fromIdx=Number(colDragTh.dataset.pcolDrag);
      const tCur=table(),gs=(tCur.layout.groups||tCur.layout.columns||tCur.layout.ySeries||[]);
      if(gs.length>1){
        const startX=e.clientX;
        const clearDropClasses=()=>{for(const el of document.querySelectorAll?.('[data-pcol-drag]')||[])el.classList?.remove('is-col-dragging','is-drop-before','is-drop-after');};
        beginDrag(e,colDragTh,completed=>{
          const d=colDrag;colDrag=null;clearDropClasses();
          if(completed&&d?.active&&d.toIndex!=null&&d.toIndex!==d.fromIndex){
            void enqueue(()=>struct('reorder_groups',{fromIndex:d.fromIndex,toIndex:d.toIndex}));
          }
        });
        colDrag={id:e.pointerId,fromIndex:fromIdx,startX,active:false,toIndex:fromIdx};
      }
    }
    const grpSel=e.target.closest?.('[data-pgrp-sel]');
    if(grpSel&&ui.group==='table'&&table()&&!e.target.closest?.('.pux-th-more')&&!e.target.closest?.('.pux-inline-rename')&&e.button===0){
      const t=table(),gi=Number(grpSel.dataset.pgrpSel),g=t.layout.groups?.[gi];
      if(g){
        const cIdxs=g.subcolumns.map(s=>t.columns.findIndex(c=>c[0]===s.subcolumnId)).filter(i=>i>=0);
        if(cIdxs.length){ui.sel={anchor:{r:1,c:Math.min(...cIdxs)},focus:{r:t.rowCount,c:Math.max(...cIdxs)},editing:false};syncSelToLegacy();paintSelectionClasses();e.preventDefault();return;}
      }
    }
    const colSel=e.target.closest?.('[data-pcol-sel]');
    if(colSel&&ui.group==='table'&&table()&&!e.target.closest?.('.pux-th-more')&&!e.target.closest?.('.pux-inline-rename')&&e.button===0){
      const t=table(),ci=Number(colSel.dataset.pcolSel);
      ui.sel={anchor:{r:1,c:ci},focus:{r:t.rowCount,c:ci},editing:false};
      syncSelToLegacy();paintSelectionClasses();e.preventDefault();return;
    }
    const rowSel=e.target.closest?.('[data-prow-sel]');
    if(rowSel&&ui.group==='table'&&table()&&!e.target.closest?.('.pux-row-del')&&e.button===0){
      const t=table(),ri=Number(rowSel.dataset.prowSel);
      ui.sel={anchor:{r:ri,c:0},focus:{r:ri,c:t.columns.length-1},editing:false};
      syncSelToLegacy();paintSelectionClasses();e.preventDefault();return;
    }
    const fh=e.target.closest?.('[data-pfill-handle]');
    if(fh&&ui.group==='table'&&table()&&e.button===0){
      const src=selRange(table());
      if(beginDrag(e,fh,completed=>{
        const d=fillDrag;fillDrag=null;clearFillPreview();
        if(completed&&d?.target)void enqueue(()=>commitFill(d.src,d.target));
      })){
        fillDrag={id:e.pointerId,src,target:null};
      }
      return;
    }
    const tdEl=e.target.closest?.('[data-pcell-td]')||(e.target.dataset?.pcell?$('pctd-'+e.target.dataset.pcell):null);
    if(tdEl&&ui.group==='table'&&table()&&e.button===0){
      const key=tdEl.dataset?.pcellTd||e.target.dataset?.pcell;
      if(key){
        const [r,c]=key.split(':').map(Number);
        if(ui.sel.editing&&ui.sel.anchor.r===r&&ui.sel.anchor.c===c)return;
        if(e.shiftKey){setSelection(r,c,{extend:true,editing:false});return;}
        setSelection(r,c,{extend:false,editing:false});
        if(beginDrag(e,tdEl,()=>{gridDrag=null;})){
          gridDrag={id:e.pointerId,anchor:{r,c}};
        }
        return;
      }
    }
    const dHandle=e.target.closest?.('[data-direct-handle]');
    if(dHandle&&ui.group==='graph'&&selected()&&e.button===0){
      const canvas=$('stage')?.querySelector?.('.prism-paper-canvas');
      const svg=canvas?.querySelector?.('svg');
      const geo=svgGeometryInfo(svg);
      const st=selected().style;
      const kind=dHandle.dataset.directHandle;
      if(svg&&geo&&beginDrag(e,dHandle,completed=>{
        const d=directDrag;directDrag=null;
        canvas?.classList?.remove('is-direct-dragging');
        dHandle.classList?.remove('is-active');
        hideDirectPill();
        if(!completed||!d||!d.moved){
          if(d?.snap){
            for(const b of d.snap.bars){
              if(b.x!=null)b.el.setAttribute('x',b.x);
              if(b.width!=null)b.el.setAttribute('width',b.width);
            }
            if(d.xAxis&&d.snap.x2!=null)d.xAxis.setAttribute('x2',d.snap.x2);
            if(d.yAxis&&d.snap.y1!=null)d.yAxis.setAttribute('y1',d.snap.y1);
            if(d.sigG){
              if(d.snap.sigTransform!=null)d.sigG.setAttribute('transform',d.snap.sigTransform);
              else d.sigG.removeAttribute?.('transform');
            }
            if(d.pairEls){
              for(const pe of d.pairEls){
                if(pe.prevTransform!=null)pe.el.setAttribute('transform',pe.prevTransform);
                else pe.el.removeAttribute?.('transform');
              }
            }
            const sl=$('p-s.barWidthPct');if(sl&&d.snap.barSliderVal!=null)sl.value=d.snap.barSliderVal;
            const pv=$('pv-s-barWidthPct');if(pv&&d.snap.barReadoutTxt!=null)pv.textContent=d.snap.barReadoutTxt;
          }
          return;
        }
        if(d.kind==='bar-left'||d.kind==='bar-right'){
          if(d.nextPct!=null)void enqueue(()=>style({barWidthPct:d.nextPct}));
        }else if(d.kind==='x-axis-end'){
          if(d.nextPlotW!=null)void enqueue(()=>style({plotWidth:d.nextPlotW}));
        }else if(d.kind==='y-axis-end'){
          if(d.nextPlotH!=null)void enqueue(()=>style({plotHeight:d.nextPlotH}));
        }else if(d.kind==='plot-corner'){
          const patch={};
          if(d.nextPlotW!=null)patch.plotWidth=d.nextPlotW;
          if(d.nextPlotH!=null)patch.plotHeight=d.nextPlotH;
          if(Object.keys(patch).length)void enqueue(()=>style(patch));
        }else if(d.kind==='sig-bracket'){
          if(d.nextSigY!=null)void enqueue(()=>style({sigOffsetY:d.nextSigY}));
        }else if(d.kind==='sig-single-bracket'){
          if(d.pairKey&&d.nextPairDy!=null&&d.nextPairDy!==d.basePairDy)void enqueue(()=>style({sigOverrides:{[d.pairKey]:{dy:d.nextPairDy}}}));
        }
      })){
        canvas?.classList?.add('is-direct-dragging');
        dHandle.classList?.add('is-active');
        const xAxis=svg.querySelector?.('line[data-role="x-axis"]');
        const yAxis=svg.querySelector?.('line[data-role="y-axis"]');
        const basePlotW=st.plotWidth!=null?Number(st.plotWidth):(xAxis?Number(xAxis.getAttribute('x2'))-Number(xAxis.getAttribute('x1')):geo.vbW-132);
        const basePlotH=st.plotHeight!=null?Number(st.plotHeight):(yAxis?Number(yAxis.getAttribute('y2'))-Number(yAxis.getAttribute('y1')):300);
        const bars=Array.from(svg.querySelectorAll?.('rect[data-role="bar"]')||[]).map(el=>({
          el,x:Number(el.getAttribute('x')),w:Number(el.getAttribute('width')),cx:Number(el.getAttribute('x'))+Number(el.getAttribute('width'))/2
        }));
        const sigG=svg.querySelector?.('g[data-role="sig-brackets"]');
        const pairKey=kind==='sig-single-bracket'?(dHandle.dataset.pairKey||''):'';
        const pairEls=pairKey?Array.from(sigG?.querySelectorAll?.('[data-pair-key]')||[]).filter(el=>el.getAttribute?.('data-pair-key')===pairKey).map(el=>({el,prevTransform:el.getAttribute?.('transform')})):null;
        const path=pairEls?.find(p=>p.el.localName==='path')?.el;
        const basePairDy=Number(path?.dataset.sigDy||0);
        const snap={
          bars:bars.map(b=>({el:b.el,x:b.el.getAttribute('x'),width:b.el.getAttribute('width')})),
          x2:xAxis?xAxis.getAttribute('x2'):null,
          y1:yAxis?yAxis.getAttribute('y1'):null,
          sigTransform:sigG?sigG.getAttribute('transform'):null,
          barSliderVal:$('p-s.barWidthPct')?.value??null,
          barReadoutTxt:$('pv-s-barWidthPct')?.textContent??null,
        };
        directDrag={
          id:e.pointerId,kind,svg,geo,startX:e.clientX,startY:e.clientY,moved:false,
          basePct:Number(st.barWidthPct??62),basePlotW,basePlotH,
          baseSigY:Number(st.sigOffsetY||0),pairKey,pairEls,basePairDy,nextPairDy:null,
          horizontal:path?.dataset.axis==='x',min:Number(path?.dataset.min??-160),max:Number(path?.dataset.max??160),
          baseX2:xAxis?Number(xAxis.getAttribute('x2')):null,
          baseY1:yAxis?Number(yAxis.getAttribute('y1')):null,
          xAxis,yAxis,bars,sigG,snap,
          nextPct:null,nextPlotW:null,nextPlotH:null,nextSigY:null,
        };
      }
      return;
    }
    const sv=e.target.closest?.('[data-cp-sv]');
    if(sv&&ui.colorPicker&&beginDrag(e,sv,()=>{cpDrag=null;})){
      const r=sv.getBoundingClientRect();
      ui.colorPicker.s=clamp01((e.clientX-r.left)/Math.max(1,r.width));
      ui.colorPicker.v=clamp01(1-(e.clientY-r.top)/Math.max(1,r.height));
      updateColorLiveDom();
      cpDrag={kind:'sv',el:sv,id:e.pointerId};
      return;
    }
    const hue=e.target.closest?.('[data-cp-hue]');
    if(hue&&ui.colorPicker&&beginDrag(e,hue,()=>{cpDrag=null;})){
      const r=hue.getBoundingClientRect();
      ui.colorPicker.h=clamp01((e.clientX-r.left)/Math.max(1,r.width))*360;
      updateColorLiveDom();
      cpDrag={kind:'hue',el:hue,id:e.pointerId};
      return;
    }
    const side=e.target.dataset?.rail;
    if(!side||!beginDrag(e,e.target,()=>{drag=null;}))return;
    drag={side,id:e.pointerId};
  });
  document.addEventListener('pointermove',e=>{
    if(panelDrag?.id===e.pointerId&&!panelDrag.cancelled){
      const d=panelDrag;
      d.clear();
      d.over=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-panel]');
      if(d.over&&d.over!==d.panel){
        d.panel.classList.add('is-moving');d.over.classList.add('is-destination');
      }
      return;
    }
    if(legendDrag&&legendDrag.id===e.pointerId){
      const d=legendDrag;
      const rawDx=(e.clientX-d.startX)/d.geo.sx,rawDy=(e.clientY-d.startY)/d.geo.sy;
      if(Math.hypot(rawDx,rawDy)>=1)d.moved=true;
      const stepX=clampNum(rawDx,d.minStepX,d.maxStepX);
      const stepY=clampNum(rawDy,d.minStepY,d.maxStepY);
      const nextX=Math.round(clampNum(d.baseX+stepX,-800,800));
      const nextY=Math.round(clampNum(d.baseY+stepY,-800,800));
      const appliedDx=nextX-d.baseX,appliedDy=nextY-d.baseY;
      d.nextX=nextX;
      d.nextY=nextY;
      d.legG.setAttribute('transform',`translate(${appliedDx.toFixed(1)} ${appliedDy.toFixed(1)})`);
      if(d.legHandle){
        d.legHandle.style.left=`${(d.origLeft+appliedDx*d.geo.sx).toFixed(1)}px`;
        d.legHandle.style.top=`${(d.origTop+appliedDy*d.geo.sy).toFixed(1)}px`;
      }
      showDirectPill(`图例偏移 (${nextX>=0?'+':''}${nextX}, ${nextY>=0?'+':''}${nextY})`,e.clientX,e.clientY);
      return;
    }
    if(directDrag&&directDrag.id===e.pointerId){
      const d=directDrag;
      const dxPx=e.clientX-d.startX,dyPx=e.clientY-d.startY;
      if(Math.hypot(dxPx,dyPx)>=1)d.moved=true;
      const dxSvg=dxPx/d.geo.sx,dySvg=dyPx/d.geo.sy;
      if(d.kind==='bar-left'||d.kind==='bar-right'){
        const sign=d.kind==='bar-right'?1:-1;
        const deltaPct=(sign*dxSvg*2)/Math.max(20,d.basePlotW/Math.max(1,d.bars.length))*100;
        const nextPct=Math.round(clampNum(d.basePct+deltaPct,25,95));
        d.nextPct=nextPct;
        const ratio=nextPct/Math.max(1,d.basePct);
        for(const b of d.bars){
          const nw=b.w*ratio;
          b.el.setAttribute('x',(b.cx-nw/2).toFixed(2));
          b.el.setAttribute('width',nw.toFixed(2));
        }
        const sl=$('p-s.barWidthPct');if(sl)sl.value=String(nextPct);
        const pv=$('pv-s-barWidthPct');if(pv)pv.textContent=String(nextPct);
        showDirectPill(`柱宽 ${nextPct}%`,e.clientX,e.clientY);
      }else if(d.kind==='x-axis-end'||d.kind==='y-axis-end'||d.kind==='plot-corner'){
        const nw=d.kind==='y-axis-end'?Math.round(d.basePlotW):Math.round(clampNum(d.basePlotW+dxSvg,240,760));
        const nh=d.kind==='x-axis-end'?Math.round(d.basePlotH):Math.round(clampNum(d.basePlotH-dySvg,160,540));
        if(d.kind!=='y-axis-end'){
          d.nextPlotW=nw;
          if(d.xAxis&&d.baseX2!=null)d.xAxis.setAttribute('x2',String(Math.round(d.baseX2+(nw-d.basePlotW))));
        }
        if(d.kind!=='x-axis-end'){
          d.nextPlotH=nh;
          if(d.yAxis&&d.baseY1!=null)d.yAxis.setAttribute('y1',String(Math.round(d.baseY1-(nh-d.basePlotH))));
        }
        showDirectPill(`轴长 ${nw} × ${nh} px`,e.clientX,e.clientY);
      }else if(d.kind==='sig-bracket'){
        const nextY=Math.round(clampNum(d.baseSigY+dySvg,-120,120));
        d.nextSigY=nextY;
        if(d.sigG)d.sigG.setAttribute('transform',`translate(0 ${(nextY-d.baseSigY).toFixed(1)})`);
        showDirectPill(`显著性偏移 ${nextY>=0?'+':''}${nextY} px`,e.clientX,e.clientY);
      }else if(d.kind==='sig-single-bracket'){
        const nextDy=clampNum(Math.round(d.basePairDy+(d.horizontal?dxSvg:dySvg)),d.min,d.max);
        d.nextPairDy=nextDy;
        const delta=(nextDy-d.basePairDy).toFixed(1);
        for(const pe of (d.pairEls||[]))pe.el.setAttribute('transform',d.horizontal?`translate(${delta} 0)`:`translate(0 ${delta})`);
        showDirectPill(`单条括号微调 ${nextDy>=0?'+':''}${nextDy} px`,e.clientX,e.clientY);
      }
      return;
    }
    if(colDrag&&colDrag.id===e.pointerId&&table()){
      if(!colDrag.active&&Math.abs(e.clientX-colDrag.startX)>=6){
        colDrag.active=true;
        const srcEl=document.querySelector?.(`[data-pcol-drag="${colDrag.fromIndex}"]`);
        srcEl?.classList?.add('is-col-dragging');
      }
      if(colDrag.active){
        const ths=[...(document.querySelectorAll?.('[data-pcol-drag]')||[])];
        for(const el of ths)el.classList?.remove('is-drop-before','is-drop-after');
        let best=null;
        for(const el of ths){
          const r=el.getBoundingClientRect?.();
          if(!r)continue;
          const idx=Number(el.dataset.pcolDrag),mid=r.left+r.width/2;
          if(e.clientX>=r.left&&e.clientX<=r.right){best={el,idx,before:e.clientX<mid};break;}
        }
        if(best){
          best.el.classList?.add(best.before?'is-drop-before':'is-drop-after');
          let to=best.idx;
          if(colDrag.fromIndex<best.idx&&best.before)to=best.idx-1;
          else if(colDrag.fromIndex>best.idx&&!best.before)to=best.idx+1;
          colDrag.toIndex=to;
        }
      }
      return;
    }
    if(fillDrag&&fillDrag.id===e.pointerId&&table()){
      const hit=document.elementFromPoint?.(e.clientX,e.clientY)?.closest?.('[data-pcell-td]');
      if(!hit?.dataset?.pcellTd)return;
      const [r,c]=hit.dataset.pcellTd.split(':').map(Number),s=fillDrag.src;
      const dr=r>s.rMax?r-s.rMax:(r<s.rMin?s.rMin-r:0);
      const dc=c>s.cMax?c-s.cMax:(c<s.cMin?s.cMin-c:0);
      let target=null;
      if(dr>0&&dr>=dc)target={rMin:Math.min(s.rMin,r),rMax:Math.max(s.rMax,r),cMin:s.cMin,cMax:s.cMax};
      else if(dc>0)target={rMin:s.rMin,rMax:s.rMax,cMin:Math.min(s.cMin,c),cMax:Math.max(s.cMax,c)};
      fillDrag.target=target;
      paintFillPreview(s,target);
      return;
    }
    if(gridDrag&&gridDrag.id===e.pointerId&&table()){
      const wrap=$('p-scroll'),rect=wrap?.getBoundingClientRect?.();
      if(rect){
        const edge=rect.top+(wrap.querySelector('thead')?.offsetHeight||0);
        const step=e.clientY>rect.bottom-12?1:e.clientY<edge+12?-1:0;
        if(step){
          const d=gridDrag;
          d.step=step;d.x=e.clientX;
          if(!d.scrolling){
            d.scrolling=true;
            const tick=()=>{
              if(d!==gridDrag||!d.step){d.scrolling=false;return;}
              wrap.scrollTop+=d.step*rowHeight;
              updateWindow(wrap,table());
              const cell=document.elementFromPoint(d.x,d.step>0?rect.bottom-16:edge+16)?.closest('[data-pcell-td]');
              if(cell){
                const [r,c]=cell.dataset.pcellTd.split(':').map(Number);
                ui.sel.focus={r,c};paintSelectionClasses();
              }
              requestAnimationFrame(tick);
            };
            requestAnimationFrame(tick);
          }
        }else gridDrag.step=0;
      }
      const hit=document.elementFromPoint?.(e.clientX,e.clientY)?.closest?.('[data-pcell-td]');
      if(!hit?.dataset?.pcellTd)return;
      const [r,c]=hit.dataset.pcellTd.split(':').map(Number);
      if(ui.sel.focus.r!==r||ui.sel.focus.c!==c){
        ui.sel.focus=clampRC(table(),r,c);
        paintSelectionClasses();
      }
      return;
    }
    if(cpDrag&&cpDrag.id===e.pointerId&&ui.colorPicker){
      const r=cpDrag.el.getBoundingClientRect();
      if(cpDrag.kind==='sv'){
        ui.colorPicker.s=clamp01((e.clientX-r.left)/Math.max(1,r.width));
        ui.colorPicker.v=clamp01(1-(e.clientY-r.top)/Math.max(1,r.height));
      }else{
        ui.colorPicker.h=clamp01((e.clientX-r.left)/Math.max(1,r.width))*360;
      }
      updateColorLiveDom();
      return;
    }
    if(!drag||drag.id!==e.pointerId)return;
    e.preventDefault();
    const el=$('prism'),rect=el.getBoundingClientRect(),left=drag.side==='nav';
    const size=Math.min(left?340:380,Math.max(left?180:220,left?e.clientX-rect.left:rect.right-e.clientX));
    const key='--prism-'+drag.side+'-w';
    ui.widths[drag.side]=key+':'+size+'px';el.style.setProperty(key,size+'px');
  });
  document.addEventListener('wheel',e=>{
    if(state.scene!=='data'||ui.group!=='graph'||!(e.ctrlKey||e.metaKey))return;
    const vp=e.target.closest?.('.prism-canvas-viewport');
    if(!vp)return;
    e.preventDefault();
    const cur=ui.zoomMode==='fit'?(ui.fitScale||1):(ui.zoom||1);
    const next=clampNum(cur*Math.exp(-e.deltaY*0.0025),0.25,4.0);
    ui.zoomMode='manual';
    ui.zoom=Math.round(next*1000)/1000;
    applyCanvasScale(ui.zoom);
    syncDirectOverlay();
  },{passive:false});
  if(typeof window!=='undefined'&&window.addEventListener){
    window.addEventListener('resize',()=>{repositionCanvasEditor();if(ui.zoomMode==='fit')scheduleAutoFit();else syncDirectOverlay();closeExportMenus();});
  }
  document.addEventListener('scroll',repositionCanvasEditor,true);
  function bindingStatus(){
    return '';
  }
  const fmtPLabel=p=>{
    const s=p!=null?fmtP(p):'—';
    return s.startsWith('<')?`P ${s}`:`P = ${s}`;
  };
  function activeSummary(){
    if(!w||ui?.legacy)return '';
    if(ui?.group==='table'){
      const t=table();
      if(!t)return '尚未建表';
      const rg=selRange(t);
      const isSummary=t.entryFormat==='mean_sd_n';
      const emptyCnt=Math.max(0,t.rowCount*(t.columns?.length||0)-t.validCount-t.excludedCount-(t.textCount||0));
      if(rg.multi){
        const values=selectionValues(t,rg);
        const key=values.length>=2?JSON.stringify([t.tableId,t.documentVersion,rg,values]):'';
        const st=(key&&selectionJob?.key===key)?selectionJob.result:null;
        return st?.count?`选区 ${st.count} 项 · 均值 ${fmtCell(st.mean,t?.source?.unit||'')} · 求和 ${fmtCell(st.sum,t?.source?.unit||'')} · ${t.name}`:`${t.name} · 有效 ${t.validCount} · 排除 ${t.excludedCount} · 空 ${emptyCnt}`;
      }
      return `${t.name} · ${isSummary?'汇总直录 · ':''}有效 ${t.validCount} · 排除 ${t.excludedCount} · 空 ${emptyCnt}`;
    }
    if(ui?.group==='analysis'&&ui?.id){
      const a=get('analysis',ui.id);
      if(a){
        const tb=w?.tables?.find(x=>x.tableId===a.tableId);
        const rawLbl=humanObjTitle('analysis',a);
        const pv=a.headline?.pValue!=null?fmtPLabel(a.headline.pValue):(a.headline?.pFormatted||'—');
        return `${tb&&!rawLbl.includes(tb.name)?`${rawLbl}（来自 ${tb.name}）`:rawLbl} · ${pv}`;
      }
      return '未关联统计分析';
    }
    if(ui?.group==='graph'&&ui?.id){
      const g=get('graph',ui.id);
      const a=g?.analysisId?get('analysis',g.analysisId):null;
      if(a){
        const pv=a.headline?.pValue!=null?fmtPLabel(a.headline.pValue):(a.headline?.pFormatted||'—');
        return `${humanObjTitle('analysis',a)} · ${pv}`;
      }
      return '未关联统计分析';
    }
    if(ui?.group==='figure'&&ui?.id){
      const f=get('figure',ui.id);
      if(f){
        const filled=(f.slots||[]).filter(s=>s.graphId).length;
        return `拼版 · ${filled} 个子图 · ${f.widthMm}×${f.heightMm} mm`;
      }
    }
    return '';
  }
  function listAnalyses(){
    if(!w?.analyses)return [];
    return w.analyses.map(a=>{
      const tb=w.tables?.find(x=>x.tableId===a.tableId);
      const pv=a.headline?.pValue;
      return {
        analysisId:a.analysisId,
        label:humanObjTitle('analysis',a),
        tableId:a.tableId,
        tableName:tb?.name||'未命名表',
        test:a.test,
        pValue:pv!=null?Number(pv):null,
        pFormatted:pv!=null?fmtP(pv):(a.headline?.pFormatted||'—'),
        stars:a.headline?.stars||'',
        status:a.status||'ok',
        isPaperSource:!!a.isPaperSource,
        updatedAt:a.updatedAt||tb?.updatedAt||'',
      };
    });
  }
  function paperSyncInfo(){
    const items=listAnalyses();
    const b=w?.paperBinding||{};
    const bound=b.analysisId?(items.find(x=>x.analysisId===b.analysisId)||null):null;
    const valid=items.filter(x=>x.status==='ok'&&x.pValue!=null);
    let latest=null;
    if(ui?.group==='analysis'&&ui?.id){
      latest=valid.find(x=>x.analysisId===ui.id)||null;
    }
    if(!latest&&valid.length){
      latest=[...valid].sort((a,b2)=>String(b2.updatedAt||'').localeCompare(String(a.updatedAt||'')))[0];
    }
    const outOfSync=!!(b.stale||(latest&&(!bound||bound.analysisId!==latest.analysisId)));
    const reason=b.stale?'stale':(latest&&!bound?'unbound_latest':(latest&&bound&&bound.analysisId!==latest.analysisId?'different_active':'synced'));
    return {bound,latest,stale:!!b.stale,outOfSync,reason,analyses:items};
  }
  async function selectForPaper(analysisId){
    if(!analysisId){
      const next=await call('prism.analysis.select_for_paper',{});
      return next;
    }
    const res=await call('prism.analysis.select_for_paper',{analysisId});
    if(res?.workspace)w=res.workspace;
    else w=await call('prism.workspace');
    return res;
  }
  function historyHint(){
    return w?{undo:w.undo||0,redo:w.redo||0}:null;
  }
  function openTarget(group,id,nextWorkspace){
    if(nextWorkspace)w=nextWorkspace;
    choose(group,id);
    if(nextWorkspace && table()?.source?.mode==='wb'){
      ui.syncedTable=ui.table;
      ui.treeQuery='';
      ui.css.nav='';
      window.requestAnimationFrame?.(()=>document.querySelector?.('.wb-updated')?.scrollIntoView?.({block:'nearest'}));
    }
    ui.legacy=false;
    return preview();
  }
  function openExcelImportModal(defaultStrategy='timepoint_merge', preloadedSources=null){
    ui.excelStrategy=defaultStrategy;ui.excelPolicy='update';
    ui.excelQueuedFiles=[];
    ui.excelPreloadedSources=Array.isArray(preloadedSources)?preloadedSources.filter(Boolean):[];
    ui.excelTableName='';
    ui.error='';
    ui.modal='importExcel';
    ui.legacy=false;
    render();
  }
  return {load,reset,flushDrafts,active,render:paint,stopObservers:stopFitObserver,bindingStatus,activeSummary,listAnalyses,paperSyncInfo,selectForPaper,historyHint,runHistory,fmtCell,fmtP,openTarget,openExcelImportModal,computePopoverPos,hexToHsv,hsvToHex,computeCanvasEditPos,selectionToTsv,parseTabular,computeFillEdits,computeSelectionStats,syncDirectOverlay,runExportAction,exportPrefs:()=>({width:ui.width,svgWidthPx:ui.svgWidthPx,printWidthMm:ui.printWidthMm,dpi:ui.dpi})};
};
