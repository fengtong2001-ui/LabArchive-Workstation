'use strict';
window.createPrism = ({state,beginDrag,call,esc,$,render,showError,configureStats,toast}) => {
  const TREE = {table:['数据表','tables'],analysis:['统计分析','analyses'],graph:['科研图表','graphs'],figure:['多图拼版','figures']};
  const KINDS = {column:'单因素列',grouped:'分组重复',xy:'XY 曲线'};
  const KIND_BADGE = {grouped:'G',xy:'XY'};
  const CHARTS = {bar_scatter:'柱状 + 散点',scatter_mean:'散点 + 均值',box_whisker:'箱线图',grouped_bar_scatter:'分组柱 + 散点',xy_line_fit:'XY 折线 + 拟合'};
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
    two_way_anova_balanced:'双因素方差分析',two_way_anova:'双因素方差分析',
    ttest_independent_two_sample:'独立双样本 t 检验',ttest_independent:'独立双样本 t 检验',
    ttest_welch:'Welch t 检验',ttest_paired:'配对 t 检验',
    mann_whitney:'Mann–Whitney U 检验',kruskal_wallis:'Kruskal–Wallis 检验',
    linear_regression:'线性回归',four_pl:'4PL 剂量曲线拟合',
    multiple_comparisons_holm:'ANOVA + Holm 多重比较',
    multiple_comparisons_bonferroni:'ANOVA + Bonferroni 多重比较',
    multiple_comparisons_tukey:'ANOVA + Tukey 多重比较',
    multiple_comparisons_dunnett:'ANOVA + Dunnett 多重比较'
  };
  const METHODS = {
    ttest_independent:['独立 t · 等方差','column'],ttest_welch:['Welch t','column'],
    ttest_paired:['配对 t','column grouped xy'],mann_whitney:['Mann–Whitney U','column'],
    one_way_anova:['单因素方差分析','column grouped'],
    ...Object.fromEntries(['Holm','Bonferroni','Tukey','Dunnett'].map(x=>['multiple_comparisons_'+x.toLowerCase(),['方差分析 + '+x,'column grouped']])),
    kruskal_wallis:['Kruskal–Wallis + Dunn','column grouped'],two_way_anova:['双因素方差分析','grouped'],
    linear_regression:['线性回归','xy'],four_pl:['4PL 剂量曲线','xy']
  };
  const PRESETS = ['1x2','2x1','1x3','2x2','2x3'];
  let w,ui,epoch=0,queue=Promise.resolve(),drag=null,liveTimer=null,livePatch={},liveGraphId=null,figTimer=null,figLiveId=null,figLiveTitle=null;
  function reset() {
    epoch++;
    if(liveTimer){clearTimeout(liveTimer);liveTimer=null;}
    if(figTimer){clearTimeout(figTimer);figTimer=null;}
    livePatch={};liveGraphId=null;figLiveId=null;figLiveTitle=null;
    w=null;
    ui={group:'table',id:null,table:null,row:1,col:0,css:{},widths:{},mode:null,modal:null,zoom:0,width:85,
        legacy:false,legacyOpen:false,outlierOpen:false,ctx:null,renaming:null,syncSelected:null,
        syncTab:'metric',pairTargets:[],pairInternal:'',pairNormMode:'fold_change_per_blot',pairCtrl:'',pairBlots:[],
        paletteDraft:null,canvasEdit:null,svg:'',thumbs:{},path:'',params:{},test:null,error:'',dark:false};
  }
  reset();
  const active=()=>!!w&&!ui.legacy;
  const get=(kind,id)=>w?.[TREE[kind][1]].find(x=>x[kind+'Id']===id);
  const selected=()=>get(ui.group,ui.id);
  const table=()=>get('table',ui.table)||w?.tables[0];
  const metricLabel=m=>METRIC_LABELS[m]||w?.imageSourceMeta?.metricLabels?.[m]||m;
  const methodLabel=code=>METHOD_LABELS[code]||METHODS[code]?.[0]||code||'统计检验';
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
  function fmtStat(v,key=''){
    if(v==null)return '—';
    if(typeof v!=='number'||!Number.isFinite(v))return String(v);
    if(/pValue/i.test(key))return fmtP(v);
    if(key==='df'){return Math.abs(v-Math.round(v))<1e-9?String(Math.round(v)):v.toFixed(2);}
    if(['stat','effectSize','difference','F'].includes(key))return trimNum(v.toFixed(3));
    return fmtCell(v);
  }
  function choose(group,id){
    ui.group=group; ui.id=id; ui.legacy=false; ui.path=''; ui.modal=null; ui.ctx=null;
    ui.renaming=null; ui.outlierOpen=false; ui.svg=''; ui.error='';
    const obj=selected();
    if(obj?.tableId) ui.table=obj.tableId;
    if(group==='table'){ui.row=1;ui.col=0;}
    if(group==='analysis'){ui.test=obj?.test||null;ui.params={...obj?.params};}
    if(group==='graph')ui.zoom=0;
  }
  async function preview(){
    const here=ui;
    here.svg='';here.thumbs={};
    if(!selected()||here.legacy)return;
    if(ui.group==='graph') here.svg=(await call('prism.graph.render',{graphId:ui.id})).svg;
    if(here.group==='figure'){
      const fig=selected();
      here.svg=(await call('prism.figure.export_svg',{figureId:here.id,writeToProject:false})).svg;
      for(const graphId of new Set(fig.slots.map(v=>v.graphId).filter(Boolean))){
        if(ui!==here)return;
        here.thumbs[graphId]=(await call('prism.graph.render',{graphId})).svg;
      }
    }
  }
  async function load(){
    const rev=epoch;
    const next=await call('prism.workspace');
    if(rev!==epoch||!next?.tables)return;
    w=next;
    if(!selected()&&!ui.legacy)choose(w.activeSelection.group,w.activeSelection.id);
    if(ui.group==='analysis'&&selected()&&!ui.pending){ui.test=selected().test;ui.params={...selected().params};}
    if(ui.table&&!get('table',ui.table))ui.table=table()?.tableId;
    if(ui.group==='table'&&table()){
      ui.row=Math.min(ui.row,Math.max(1,table().rowCount));
      ui.col=Math.min(ui.col,Math.max(0,table().columns.length-1));
    }
    try{await preview();}catch(e){ui.error=e.message;ui.svg='';}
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
  const path=()=>ui.path?`<div class="prism-code-out">${esc(ui.path)}</div>`:'';
  const names=(items,key)=>Object.fromEntries(items.map(x=>[x[key],x.name||x.title]));
  const createButtons=()=>Object.entries(KINDS).map(([k,v])=>pbtn('create','＋ '+v,'secondary',k)).join('');
  const viewKey=()=>ui.legacy?'legacy':(!table()&&ui.group!=='figure'?'table':ui.group);
  function humanObjTag(k,obj){
    if(obj.status==='error'||obj.warning)return ['异常','is-err'];
    if(obj.status==='stale')return ['待重算','is-stale'];
    if(obj.isPaperSource)return ['论文','is-paper'];
    if(k==='figure')return [obj.preset||'2×2',''];
    return ['',''];
  }
  function defaultSyncMetrics(mode){
    const meta=w?.imageSourceMeta||{};
    const rec=meta.recommendedMetricByMode?.[mode]||meta.metricsByMode?.[mode]?.[0]||null;
    return rec?[rec]:[];
  }
  function nav(){
    const t=table(),b=w.paperBinding;
    const renameActive=(kind,id)=>ui.renaming?.scope==='item'&&ui.renaming.kind===kind&&ui.renaming.id===id;
    const pText=b.stale?'论文：待刷新':b.analysisId?`论文：已同步 P = ${fmtP(b.pValue)}`:'论文：尚未绑定';
    return `<aside class="prism-nav"><div class="prism-pane-hd">Prism 目录 ${pbtn('nav','‹','ghost pux-btn-icon','',false,'收起目录')}</div>
      <div class="prism-nav-scroll" id="p-tree">
      ${Object.entries(TREE).map(([k,[title,key]])=>`<section class="prism-tree-group"><div class="prism-tree-group-hd"><span>${title}</span><button class="prism-tree-add" type="button" data-pcmd="new" data-arg="${k}" title="新建${title}">＋</button></div>
        ${w[key].map(obj=>{
          const id=obj[k+'Id'],label=obj.name||obj.title,[tag,tagCls]=humanObjTag(k,obj);
          const isEditing=renameActive(k,id);
          const isOpen=ui.ctx?.scope==='item'&&ui.ctx.kind===k&&ui.ctx.id===id;
          const kindBadge=k==='table'&&KIND_BADGE[obj.kind]?`<span class="pux-kind-dot" title="${esc(KINDS[obj.kind])}">${KIND_BADGE[obj.kind]}</span>`:'';
          if(isEditing)return `<div class="prism-tree-item is-active"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="item:${k}:${esc(id)}" value="${esc(label)}"></div>`;
          return `<div class="prism-tree-item ${id===ui.id&&!ui.legacy?'is-active':''} ${isOpen?'is-menu-open':''}" data-pcmd="go" data-arg="${esc(k+':'+id)}" data-ptree-ctx="${esc(k+':'+id)}" title="${esc(label)}（双击重命名）">
            ${kindBadge}<span class="prism-tree-name">${esc(label)}</span>
            ${tag?`<span class="prism-tree-tag ${tagCls}">${esc(tag)}</span>`:''}
            <button class="pux-tree-more" type="button" data-pcmd="itemMenu" data-arg="${esc(k+':'+id)}" title="更多操作" aria-label="更多操作">⋯</button>
          </div>`;
        }).join('')}</section>`).join('')}
      <section class="pux-legacy-fold">
        <button class="pux-legacy-toggle" type="button" data-pcmd="legacyFold" aria-expanded="${ui.legacyOpen?'true':'false'}">
          <span>兼容旧视图</span><span>${ui.legacyOpen?'▾':'▸'}</span>
        </button>
        ${ui.legacyOpen?`<div class="pux-legacy-list">
          <button class="prism-tree-item ${ui.legacy&&state.statsSource==='workbook'?'is-active':''}" type="button" data-pcmd="legacy">旧版实验组 / 对照组工作簿</button>
          <button class="prism-tree-item ${ui.legacy&&state.statsSource==='image'?'is-active':''}" type="button" data-pcmd="records">旧版图像定量原始表</button>
          <div class="pux-legacy-note">仅用于核对早期 Excel 记录；正式分析与成图请使用上方目录。</div>
        </div>`:''}
      </section>
      </div>
      <div class="prism-nav-foot">
        <div class="prism-nav-foot-row"><span>${t?esc(KINDS[t.kind]+' · 有效 '+t.validCount+' · 排除 '+t.excludedCount):'尚未建表'}</span></div>
        <div class="prism-nav-foot-row"><span>${esc(pText)}</span></div>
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
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="delItem" data-arg="${k}:${esc(id)}">删除</button>`;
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
      body=`<button class="pux-ctx-item" type="button" data-pcmd="insertRow" data-arg="${c.row}">在上方插入一行</button>
        <button class="pux-ctx-item" type="button" data-pcmd="insertRow" data-arg="${c.row+1}">在下方插入一行</button>
        <div class="pux-ctx-sep"></div>
        <button class="pux-ctx-item is-danger" type="button" data-pcmd="removeRowAt" data-arg="${c.row}" ${t.rowCount<=1?'disabled':''}>删除此行</button>`;
    }else if(c.scope==='cell'&&t){
      const col=t.columns[c.col],cell=col&&t.layout.cells[col[0]][c.row];
      const src=cell?.sourceRef?.imageFile?`来源：${cell.sourceRef.imageFile}${cell.sourceRef.roiId?' · '+cell.sourceRef.roiId:''}`:'';
      body=`<button class="pux-ctx-item" type="button" data-pcmd="exclude" ${!cell?'disabled':''}>${cell?.excluded?'恢复参与统计':'排除此值（不参与统计）'}</button>
        <button class="pux-ctx-item" type="button" data-pcmd="clear" ${!cell?'disabled':''}>清空单元格</button>
        ${src?`<div class="pux-ctx-sep"></div><div class="pux-ctx-hint">${esc(src)}</div>`:''}`;
    }
    return `<div class="pux-ctx-menu" id="p-ctx-menu" ${style}>${body}</div>`;
  }
  function modal(){
    const m=ui.modal,meta=w.imageSourceMeta||{};
    if(!m)return '';
    const modes=meta.modes||[];
    const mode=modes.includes(ui.mode)?ui.mode:modes[0];
    const opts=key=>meta[key]?.[mode]||[];
    let content='';
    if(m==='create')content=`<div class="pux-tb-zone">${createButtons()}</div>`;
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
      content=field('','导出宽度',select('width',{85:'期刊单栏 85 mm',175:'期刊双栏 175 mm',mm:'自定义 mm',px:'自定义 px'},ui.width))+
        (isNaN(ui.width)?field('','数值',input('custom',ui.custom||(ui.width==='mm'?85:600),'number')):'')+
        `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('export','导出纯矢量 SVG','primary')}</div>`;
    }else if(m==='palette'){
      const pd=ui.paletteDraft||{id:'',label:'我的配色',colors:['#2B4C7E','#B84231','#0E7C6B']};
      const rows=pd.colors.map((hex,idx)=>`<div class="prism-color-row">
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="color" data-pfield="palColor:${idx}" value="${esc(hex)}">
        <input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" type="text" data-pfield="palHex:${idx}" value="${esc(hex)}" maxlength="7" aria-label="色值 ${idx+1}">
        ${pbtn('palDelColor','×','ghost pux-btn-icon',idx,pd.colors.length<=1,'删除颜色')}
      </div>`).join('');
      content=field('','方案名称',`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-palette-edit-name" id="p-pal-label" data-pfield="palLabel" type="text" value="${esc(pd.label)}" placeholder="例如：课题组蓝红">`)+
        `<div class="prism-insp-stack"><span class="prism-insp-label">分组色值（1–12 色，实时保存后跨图复用）</span>${rows}</div>`+
        `<div class="pux-tb-zone">${pbtn('palAddColor','＋ 添加颜色','secondary','',pd.colors.length>=12)}</div>`+
        `<div class="prism-modal-ft" style="padding:10px 0 0;background:none;border:none">${pbtn('close','取消','secondary')}${pbtn('palSave','保存并应用','primary')}</div>`;
    }
    const title={create:'新建数据表',paste:'粘贴 Excel / TSV',import:'从第 1 步同步',add:'加入多图拼版',export:'导出纯矢量 SVG',palette:ui.paletteDraft?.id?'编辑自定义配色':'新建自定义配色'}[m]||'操作';
    return `<div class="prism-modal"><div class="prism-modal-hd"><span>${title}</span>${pbtn('close','×','ghost pux-btn-icon')}</div><div class="prism-modal-bd">${content}${ui.error?`<div class="error-line">${esc(ui.error)}</div>`:''}</div></div>`;
  }
  function dataView(t){
    const l=t.layout,cols=t.columns,groups=l.groups||l.columns||l.ySeries,ex=[],unit=t.source?.unit||'';
    const curCell=cols[ui.col]?l.cells[cols[ui.col][0]][ui.row]:null;
    const grid=Array.from({length:t.rowCount},(_,j)=>{
      const r=j+1,values=cols.map(([cid])=>l.cells[cid][r]);
      const count=values.filter(v=>v&&!v.excluded).length;
      return `<tr class="${count&&count<cols.length?'is-paired-warn':''}"><td class="prism-rn" data-prow-ctx="${r}"><span class="pux-rn-num">${esc(t.rowLabels?.[r]||r)}</span><button class="pux-row-del" type="button" data-pcmd="removeRowAt" data-arg="${r}" title="删除第 ${r} 行" ${t.rowCount<=1?'disabled':''}>×</button></td>${values.map((cell,i)=>{
        if(cell?.excluded)ex.push({label:`${cols[i][1]} · 第 ${r} 行`,val:fmtCell(cell.value,unit),raw:cell.value,arg:`${r}:${i}`});
        const id=r+':'+i,raw=cell?.value??'',shown=cell?fmtCell(cell.value,unit):'';
        const tip=cell?[
          raw!==shown?`原始值：${raw}`:'',
          cell.excluded?'已排除（不参与统计）':'',
          cell.excludedReason?`备注：${cell.excludedReason}`:'',
          cell.sourceRef?.imageFile?`来源：${cell.sourceRef.imageFile}${cell.sourceRef.roiId?' · '+cell.sourceRef.roiId:''}`:''
        ].filter(Boolean).join(' · '):'';
        return `<td class="prism-cell ${cell?.excluded?'is-excluded':cell?'':'is-empty'} ${ui.row===r&&ui.col===i?'is-selected':''}" data-pcell-ctx="${id}"><input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-cell-input ${typeof cell?.value==='number'?'is-formatted-num':''}" id="pc-${id}" data-pcell="${id}" data-raw="${esc(raw)}" data-unit="${esc(unit)}" value="${esc(shown)}" ${tip?`title="${esc(tip)}"`:''}></td>`;
      }).join('')}<td class="pux-col-add-spacer"></td></tr>`;
    }).join('');
    const colRenaming=(scope,idx,sub)=>ui.renaming?.scope==='col'&&ui.renaming.kind===scope&&ui.renaming.index===idx&&(sub==null||ui.renaming.sub===sub);
    const groupHeader=l.groups?`<tr class="prism-group-row"><th class="prism-rn-hd"></th>${groups.map((g,i)=>
      `<th class="pux-editable-th" colspan="${g.subcolumns.length}" data-pcol-ctx="grp:${i}" data-pcmd-dbl="renameStart:col:grp:${i}" title="${esc(g.name)}（双击改名）">${
        colRenaming('grp',i)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:grp:${i}" value="${esc(g.name)}">`:
        `<span>${esc(g.name)}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="grp:${i}" title="列操作">⋯</button>`}</th>`).join('')}
      <th class="pux-col-add" rowspan="2"><button class="pux-col-add-btn" type="button" data-pcmd="more" title="新增组">＋ 新增组</button></th></tr>`:'';
    const subHeader=`<tr class="${l.groups?'prism-sub-row':''}"><th class="prism-rn-hd">行</th>${cols.map((c,i)=>{
      if(l.groups){
        const gi=groups.findIndex(g=>g.groupId===c[2]),si=groups[gi].subcolumns.findIndex(s=>s.subcolumnId===c[0]);
        return `<th class="pux-editable-th" data-pcol-ctx="sub:${gi}:${si}" title="${esc(c[1])}（双击改名）">${
          colRenaming('sub',gi,si)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:sub:${gi}:${si}" value="${esc(c[1])}">`:
          `<span>${esc(c[1])}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="sub:${gi}:${si}" title="子列操作">⋯</button>`}</th>`;
      }
      if(l.xColumn&&i===0)return `<th class="prism-x-col">${esc(c[1])}</th>`;
      const gi=l.xColumn?i-1:i;
      return `<th class="pux-editable-th" data-pcol-ctx="grp:${gi}" title="${esc(c[1])}（双击改名）">${
        colRenaming('grp',gi)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:grp:${gi}" value="${esc(c[1])}">`:
        `<span>${esc(c[1])}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="grp:${gi}" title="列操作">⋯</button>`}</th>`;
    }).join('')}${l.groups?'':`<th class="pux-col-add"><button class="pux-col-add-btn" type="button" data-pcmd="more" title="新增组/列">＋ 新增组</button></th>`}</tr>`;
    const outlierBar=ex.length?`<div class="pux-outlier-bar" id="p-outlier-bar"><span>已排除 ${ex.length} 个异常值（不参与统计与绘图）</span>
      <span class="pux-outlier-actions"><button class="pux-outlier-link" type="button" data-pcmd="outlierPop">${ui.outlierOpen?'收起清单 ▴':'查看清单 ▾'}</button>
      <button class="pux-outlier-link" type="button" data-pcmd="restoreAll">全部恢复</button></span></div>
      ${ui.outlierOpen?`<div class="pux-ctx-menu" style="position:relative;margin:4px 14px 6px;box-shadow:var(--shadow-sm);max-width:none">
        ${ex.map(x=>`<div class="pux-ctx-item"><span class="pux-outlier-val">${esc(x.label)} · ${esc(x.val)}</span>${pbtn('restore','恢复','secondary',x.arg)}</div>`).join('')}
      </div>`:''}`:'';
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+
      '<span class="pux-tb-divider"></span>'+
      pbtn('modal','同步第 1 步','secondary','import')+
      pbtn('modal','粘贴 Excel','secondary','paste'));
    const tbRight=zone(
      pbtn('exclude',curCell?.excluded?'恢复':'排除','ghost','',!curCell,'将当前选中值标为异常值或恢复')+
      pbtn('new','生成图','ghost','graph')+
      pbtn('new','运行分析','primary','analysis'));
    const body=`${outlierBar}<div class="prism-grid-wrap" id="p-scroll"><table class="prism-grid"><thead>${groupHeader}${subHeader}</thead><tbody>${grid}
      <tr class="pux-row-add"><td colspan="${cols.length+2}"><button class="pux-row-add-btn" type="button" data-pcmd="row">＋ 新增一行</button></td></tr></tbody></table></div>
      <div class="prism-grid-foot"><span>${esc(t.name)} · 有效 ${t.validCount} · 排除 ${t.excludedCount} · 空 ${Math.max(0,t.rowCount*cols.length-t.validCount-t.excludedCount-t.textCount)}</span>
      <span>双击列头改名 · 右键排除异常值 · Tab / Enter / 方向键移格</span></div>`;
    return [tbLeft,tbRight,body,''];
  }
  function resultTable(title,rows,labels){
    if(!rows?.length)return '';
    const keys=Object.keys(labels);
    return `<section class="prism-result-card"><div class="prism-result-hd">${esc(title)}</div><div class="prism-result-table-wrap"><table class="prism-result-table"><thead><tr>${Object.values(labels).map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>
      ${rows.map(r=>`<tr class="${r.reject?'is-significant':''}">${keys.map(k=>{
        const raw=r[k],shown=k==='method'?methodLabel(raw):fmtStat(raw,k);
        const tip=typeof raw==='number'&&Number.isFinite(raw)&&String(raw)!==shown?`title="原始值：${esc(raw.toPrecision(12))}"`:'';
        return `<td ${typeof raw==='number'?'class="num"':''}><span class="prism-selectable" ${tip}>${esc(shown)}</span></td>`;
      }).join('')}</tr>`).join('')}</tbody></table></div></section>`;
  }
  function analysisView(t,a){
    const test=ui.test||({column:'ttest_independent',grouped:'two_way_anova',xy:'linear_regression'})[t.kind];
    ui.test=test;
    const p=ui.params,gs=Object.fromEntries(t.columns.map(c=>[c[2],c[3]]));
    const fit=['four_pl','linear_regression'].includes(test);
    const bad=k=>!METHODS[k][1].includes(t.kind);
    let settings=field('','α',input('alpha',p.alpha??.05,'number'));
    if(test==='one_way_anova')settings+=field('','比较',select('multipleComparison',['none','holm','bonferroni','tukey','dunnett'],p.multipleComparison||'holm'));
    if(test.endsWith('dunnett')||p.multipleComparison==='dunnett')settings+=field('','对照',select('controlGroupId',gs,p.controlGroupId||Object.keys(gs)[0]));
    if(test==='kruskal_wallis')settings+=field('','Dunn',select('dunnCorrection',['holm','bonferroni'],p.dunnCorrection));
    if(test==='linear_regression')settings+=check('forceOrigin','强制过原点',p.forceOrigin);
    if(test==='four_pl')settings+=check('logX','对正浓度 X 取 log10',p.logX!==false)+['bottomFixed','topFixed'].map(k=>field('',k==='bottomFixed'?'下界固定':'上界固定',input(k,p[k],'number'))).join('')+'<span class="work-muted">留空表示自由拟合</span>';
    const picks=fit?'selectedYSeriesIds':'selectedGroups';
    settings+=Object.entries(gs).slice(fit?1:0).map(([id,name])=>check('pick:'+id,name,!p[picks]||p[picks].includes(id))).join('');
    const mcTag=p.multipleComparison&&p.multipleComparison!=='none'?` · ${p.multipleComparison}`:'';
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+'<span class="pux-tb-divider"></span>'+
      select('test',Object.fromEntries(Object.entries(METHODS).map(([k,[l,kind]])=>[k,l+(bad(k)?'（仅 '+kind+'）':'')])),test,bad)+
      `<span class="prism-chip">α=${esc(p.alpha??0.05)}${esc(mcTag)}</span>`);
    const staleBtn=ui.pending||a?.status==='stale';
    const bindBtn=a?.isPaperSource?`<span class="prism-chip is-paper">★ 论文来源</span>`:pbtn('bind','设为论文来源','ghost','',!a||a.headline?.pValue==null);
    const tbRight=zone(pbtn('run','重新计算',staleBtn?'secondary is-active':'secondary')+bindBtn+
      pbtn('new','生成科研图','primary','graph',!a)+pbtn('insp','参数','ghost pux-insp-toggle'));
    const inspector=sec('分析参数 · '+t.name,settings+pbtn('run','应用并重算','primary'))+sec('显著性规则','ns ≥ 0.05 · * < 0.05 · ** < 0.01 · *** < 0.001 · **** < 0.0001');
    if(!a||a.test!==test||ui.pending)return [tbLeft,tbRight,'<div class="prism-empty-state"><h3>准备运行统计分析</h3><p>确认左侧检验方法与右侧参数后点击「重新计算」。</p>'+
      `<div class="pux-tb-zone">${pbtn('run','立即计算','primary')}${fit?pbtn('raw','查看原始散点','secondary'):''}</div></div>`,inspector];
    const h=a.headline;
    const series=a.curveFit?.seriesFits||[];
    const fitRows=series.flatMap(f=>Object.entries(f.parameters).map(([key,stat])=>({series:gs[f.seriesId],key,stat})));
    const pDisplay=h.pValue!=null?fmtP(h.pValue):(h.pFormatted||'—');
    const body=`<section class="prism-headline ${a.status!=='ok'?'is-err':h.tone==='ns'?'':'is-sig'}"><div class="prism-headline-top"><h3 class="prism-headline-text">${esc(h.summary||'需要重算')} · ${esc(h.statLabel)}</h3>
      ${a.unverifiedExternal?'<span class="prism-chip is-unverified">内部标准库实现·待外部对拍</span>':''}</div><div class="prism-headline-stats">
      ${[['P 值',pDisplay,h.pValue!=null?Number(h.pValue).toPrecision(12):''],['显著性',h.stars,''],['效应量',h.effectSizeLabel,''],['有效 / 排除',t.validCount+' / '+t.excludedCount,'']].map(([k,v,tip])=>
        `<div class="prism-stat-tile"><div class="prism-stat-k">${k}</div><div class="prism-headline-stat" ${tip?`title="精确值：${esc(tip)}"`:''}>${esc(v??'—')}</div></div>`).join('')}</div>
      ${a.isPaperSource?`<span class="prism-chip is-paper">★ 已设为第 3 步论文来源 · ${w.paperBinding.stale?'待刷新':'已同步'}</span>`:''}</section>
      <div class="prism-diag-box">${esc(a.diagnostics.join(' '))} ${esc(a.curveFit?.equation||'')}</div>`+
      (series.length?resultTable('拟合参数',fitRows,{series:'系列',key:'参数',stat:'值'}):
        resultTable('分析汇总',a.summaryTable,a.summaryTable.some(r=>r.ss!=null)?
          {rowLabel:'项目',ss:'SS',df:'df',ms:'MS',stat:'F',pValue:'P 值',effectSize:'效应量'}:{rowLabel:'项目',stat:'估计 / 统计量'}))+
      resultTable('多重比较',a.comparisons.map(c=>({...c,groups:gs[c.groupA]+' vs '+gs[c.groupB],yes:c.reject?'显著':'否'})),{groups:'组对',method:'方法',difference:'差值',stat:'统计量',df:'df',rawPValue:'原始 P',adjustedPValue:'校正 P',stars:'星号',yes:'显著'})+
      resultTable('样本概览',a.groupSummaries,{name:'组',n:'n',excludedN:'排除',mean:'均值',sd:'SD',sem:'SEM',median:'中位数',ci95Low:'95% 下限',ci95High:'95% 上限'});
    return [tbLeft,tbRight,body,inspector];
  }
  function graphView(t,g){
    const st=g.style,a=get('analysis',g.analysisId),fits=w.analyses.filter(v=>v.tableId===t.tableId);
    const choices=Object.fromEntries(Object.entries(CHARTS).filter(([k])=>t.kind==='xy'?k==='xy_line_fit':k!=='xy_line_fit'&&(k!=='grouped_bar_scatter'||t.kind==='grouped')));
    const noPts=st.pointShape==='none';
    const isBar=st.chartType.includes('bar')||st.chartType==='box_whisker';
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+'<span class="pux-tb-divider"></span>'+
      select('s.chartType',choices,st.chartType)+
      pbtn('minus','−','ghost pux-btn-icon')+pbtn('zoom','适应','ghost',0)+pbtn('zoom','100%','ghost',1)+pbtn('plus','＋','ghost pux-btn-icon'));
    const tbRight=zone(pbtn('dark',st.previewTheme==='dark'?'白纸':'夜间','ghost')+pbtn('modal','加入拼版','secondary','add')+
      pbtn('modal','导出 SVG','primary','export')+pbtn('insp','样式','ghost pux-insp-toggle'));
    const palettes=Object.entries(w.capabilities.palettes).map(([k,v])=>{
      const btnHtml=`<button class="prism-palette-opt ${k===st.palette?'is-active':''}" type="button" data-pcmd="palette" data-arg="${esc(k)}"><span class="truncate">${esc(v.label)}</span><span class="prism-swatch-strip">${v.colors.slice(0,6).map(color=>`<i class="prism-swatch-dot" style="background:${color}"></i>`).join('')}</span></button>`;
      if(v.custom)return `<div class="prism-palette-row">${btnHtml}<button class="prism-palette-act" type="button" data-pcmd="palEdit" data-arg="${esc(k)}" title="编辑配色">✎</button><button class="prism-palette-act is-danger" type="button" data-pcmd="palDelete" data-arg="${esc(k)}" title="删除配色">×</button></div>`;
      return btnHtml;
    }).join('');
    const namesById=Object.fromEntries(t.columns.map(c=>[c[2],c[3]]));
    const ce=ui.canvasEdit;
    const canvasEditor=ce?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="prism-canvas-inline-edit" id="p-canvas-edit" data-pcanvasedit="${esc(ce.field)}" value="${esc(ce.value)}" style="left:${Math.max(12,ce.x)}px;top:${Math.max(12,ce.y)}px">`:'';
    const inspector=path()+(g.warning?sec('提示',esc(g.warning)):'')+
      sec('外观与配色',field('','关联分析',select('analysisId',{'':'无分析',...names(fits,'analysisId')},g.analysisId))+
        `<div class="prism-palette-list">${palettes}</div>`+
        pbtn('palNew','＋ 自定义配色…','secondary'))+
      sec('柱与误差线',
        slider('s.barFillOpacity','柱透明度',st.barFillOpacity??0.75,0,1,0.05,!isBar)+
        slider('s.barWidthPct','柱宽 %',st.barWidthPct??62,25,95,1,!isBar)+
        slider('s.barStrokeWidth','边框粗细',st.barStrokeWidth??1.2,0,4,0.2,!isBar)+
        field('','误差线',select('s.errorBars',{sd:'SD',sem:'SEM',ci95:'95% CI',none:'无'},st.errorBars))+
        field('','误差方向',select('s.errorBarDirection',{auto:'自动（柱向上）',up:'仅向上',both:'双向'},st.errorBarDirection||'auto'))+
        slider('s.errorBarWidth','误差线宽',st.errorBarWidth??1.4,0.6,4,0.2)+
        slider('s.errorBarCapWidth','帽宽 px',st.errorBarCapWidth??7,0,16,1))+
      sec('散点',
        field('','点型',select('s.pointShape',{none:'无（不显示散点）',by_group:'按组自动',circle:'实心圆',hollow_circle:'空心圆',square:'方形',diamond:'菱形',triangle:'三角形',cross:'十字'},st.pointShape))+
        slider('s.pointSize','点大小',st.pointSize??3.6,1,10,0.2,noPts)+
        slider('s.pointOpacity','点透明度',st.pointOpacity??0.85,0,1,0.05,noPts)+
        slider('s.lineWidth','线条粗细',st.lineWidth??1.8,0.6,4.5,0.2))+
      sec('坐标轴与标题',
        liveField('s.title','主标题',st.title)+
        liveField('s.xLabel','X 轴标题',st.xLabel)+
        liveField('s.yLabel','Y 轴标题',st.yLabel)+
        slider('s.titleFontSize','标题字号',st.titleFontSize??18,10,28,1)+
        slider('s.axisLabelFontSize','轴字号',st.axisLabelFontSize??14,9,24,1)+
        check('s.showGrid','显示水平网格线',st.showGrid)+
        check('s.legendOn','显示图例',st.legendOn)+
        (t.kind==='xy'?check('s.showFittedCurve','显示拟合曲线',st.showFittedCurve)+check('s.showConfidenceBand','显示 95% 置信带',st.showConfidenceBand):'')+
        field('','Y 轴范围',select('range',{auto:'自动',manual:'手动'},ui.manual||st.yAxis.mode))+
        ((ui.manual||st.yAxis.mode)==='manual'?['min','max','step'].map(k=>field('',k,input(k,st.yAxis[k],'number'))).join('')+pbtn('range','应用 Y 范围','secondary'):'')+
        (t.kind==='xy'?check('logScale','X 轴 log10',st.xAxis.logScale)+field('','X 轴范围',select('xrange',{auto:'自动',manual:'手动'},ui.xmanual||st.xAxis.mode))+((ui.xmanual||st.xAxis.mode)==='manual'?['xmin','xmax'].map(k=>field('',k,input(k,st.xAxis[k==='xmin'?'min':'max'],'number'))).join('')+pbtn('xrange','应用 X 范围','secondary'):''):''))+
      sec('显著性标注',
        field('','标注形式',select('s.bracketStyle',{stars:'仅星号',p_value:'仅 P 值',both:'星号与 P 值'},st.bracketStyle))+
        check('s.showNs','显示 ns 括号',st.showNs)+
        (a?.comparisons||[]).map(c=>check('sig.'+c.comparisonId,namesById[c.groupA]+' / '+namesById[c.groupB]+' '+c.stars+' P='+fmtP(c.adjustedPValue),st.significanceVisibility[c.comparisonId]??(c.reject||(st.showNs&&c.stars==='ns')))).join(''));
    const body=`<div class="prism-svg-stage ${ui.zoom?'is-zoomed':''}" style="position:relative">${canvasEditor}<div class="prism-paper-canvas ${st.previewTheme==='dark'?'is-dark-preview':''}" style="width:${ui.zoom?Math.round(620*ui.zoom)+'px':'100%'};${ui.zoom?'max-width:none;flex:none':''}">${ui.svg}</div></div>`;
    return [tbLeft,tbRight,body,inspector];
  }
  function figureView(f){
    const style=f.labelStyle;
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+'<span class="pux-tb-divider"></span>'+
      select('preset',PRESETS,f.preset)+input('f.title',f.title)+select('f.widthMm',{85:'85 mm 单栏',175:'175 mm 双栏',[f.widthMm]:f.widthMm+' mm'},f.widthMm));
    const tbRight=zone(pbtn('export','导出拼版 SVG','primary')+pbtn('insp','布局','ghost pux-insp-toggle'));
    const slots=f.slots.map((v,i)=>`<div class="prism-fig-slot ${v.graphId?'is-filled':''}"><div class="prism-fig-slot-hd"><span class="prism-fig-label">${esc(v.label)}</span>
      <span class="pux-tb-zone">${pbtn('swap','⇄','ghost pux-btn-icon',i,false,'与下一格交换')}${v.graphId?pbtn('go','编辑','ghost','graph:'+v.graphId)+pbtn('empty','×','ghost pux-btn-icon',v.slotId):''}</span></div>
      <div class="prism-fig-slot-body">${v.graphId?ui.thumbs[v.graphId]||'':'放入已有单图'}${select('slot.'+v.slotId,{'':'空槽',...names(w.graphs,'graphId')},v.graphId)}</div></div>`).join('');
    const body=`<div class="prism-figure-stage"><section class="prism-figure-sheet"><div class="prism-fig-grid" data-preset="${esc(f.preset)}">${slots}</div></section><div class="prism-paper-canvas" style="width:100%">${ui.svg}</div></div>`;
    const inspector=path()+sec('拼版尺寸',['widthMm','heightMm','gapMm','marginMm'].map((k,i)=>field('',['宽 mm','高 mm','间距 mm','边距 mm'][i],input('f.'+k,f[k],'number'))).join(''))+
      sec('子图角标',select('l.case',{upper:'大写',lower:'小写'},style.case)+select('l.position',{'top-left':'左上外','inside-left':'左上内'},style.position)+field('','字号 pt',input('l.fontSizePt',style.fontSizePt,'number'))+check('l.bold','粗体',style.bold))+
      sec('危险操作',pbtn('deleteFig','删除此拼版','secondary'));
    return [tbLeft,tbRight,body,inspector];
  }
  function paint(legacy){
    if(!w){$('stage').innerHTML=legacy();return;}
    const t=table(),obj=selected(),vk=viewKey();
    const empty=`<div class="prism-empty-state"><h3>新建 Prism 数据表</h3><p>可直接创建标准表型，或从第 1 步同步已完成的定量结果。</p><div class="pux-tb-zone">${createButtons()}${pbtn('modal','同步第 1 步','primary','import')}</div></div>`;
    let view;
    if(ui.legacy)view=[zone(pbtn('nav','≡','ghost pux-btn-icon')+'<span class="pux-tb-divider"></span><span class="prism-chip">兼容旧视图</span>'),
      zone(w.paperBinding.analysisId?pbtn('legacyBind','改用当前旧来源更新论文','secondary'):''),legacy(),''];
    else if(ui.group==='figure'&&obj)view=figureView(obj);
    else if(!t)view=[zone(pbtn('nav','≡','ghost pux-btn-icon')),'',empty+(state.grid?legacy():''),''];
    else if(ui.group==='analysis')view=analysisView(t,obj);
    else if(ui.group==='graph'&&obj)view=graphView(t,obj);
    else view=dataView(t);
    const [tbLeft,tbRight,body,inspector]=view;
    const offsets=['p-tree','p-insp','p-scroll'].map(id=>[$(id)?.scrollTop||0,$(id)?.scrollLeft||0]);
    $('stage').innerHTML=`<div id="prism" class="prism-workbench ${Object.values(ui.css).join(' ')}" data-view="${esc(vk)}" style="${Object.values(ui.widths).join(';')}">
      ${nav()}<div class="prism-resizer prism-resizer-left" data-rail="nav"></div>
      <div class="prism-main"><div class="prism-toolbar">${tbLeft}${tbRight}</div>
      ${ui.error?`<div class="error-line" style="margin:6px 14px 0">${esc(ui.error)}</div>`:''}
      <div class="prism-view-body ${ui.group==='analysis'||!t||ui.legacy?'':'is-flush'}">${body}</div></div>
      <div class="prism-resizer prism-resizer-right" data-rail="insp"></div><aside class="prism-inspector"><div class="prism-pane-hd"><span>${({analysis:'分析参数',graph:'图表样式',figure:'拼版布局'})[vk]||'属性'}</span>${pbtn('insp','×','ghost pux-btn-icon','',false,'收起')}</div><div class="prism-insp-scroll" id="p-insp">${inspector}</div></aside>${modal()}${ctxMenu()}</div>`;
    ['p-tree','p-insp','p-scroll'].forEach((id,i)=>{if($(id))[$(id).scrollTop,$(id).scrollLeft]=offsets[i];});
    if(ui.renaming){const rn=$('p-rename-input');if(rn){rn.focus();rn.select?.();}}
    if(ui.canvasEdit){const ce=$('p-canvas-edit');if(ce){ce.focus();ce.select?.();}}
  }
  function enqueue(fn){
    const rev=epoch;
    queue=queue.then(async()=>{
      if(rev!==epoch||state.scene!=='data')return;
      ui.error='';
      try{await fn();}catch(error){
        if(rev===epoch){ui.error=error.message;showError(error);render();}
      }
    });
    return queue;
  }
  async function mutate(method,params,keep=false){
    const rev=epoch;
    const res=await call(method,params);
    if(rev!==epoch)return;
    w=res.workspace;
    if(res.projectSaveStage)state.project.saveStage=res.projectSaveStage;
    if(!keep){ui.pending=false;ui.manual=null;choose(w.activeSelection.group,w.activeSelection.id);}
    if(!selected())choose('table',w.tables[0]?.tableId||null);
    if(ui.group==='graph')ui.svg=res.svg;
    if(ui.group==='table'&&table()){
      ui.row=Math.min(ui.row,Math.max(1,table().rowCount));
      ui.col=Math.min(ui.col,Math.max(0,table().columns.length-1));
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
  function scheduleGraphSync(graphId,patch,extra={}){
    liveGraphId=graphId;
    livePatch={...livePatch,...patch};
    if(liveTimer)clearTimeout(liveTimer);
    const rev=epoch;
    liveTimer=setTimeout(async()=>{
      const gid=liveGraphId,payload={...livePatch};
      liveTimer=null;livePatch={};
      if(rev!==epoch||!gid)return;
      try{
        const res=await call('prism.graph.update_style',{graphId:gid,style:payload,...extra});
        if(rev!==epoch)return;
        w=res.workspace;
        if(ui.group==='graph'&&ui.id===gid){
          ui.svg=res.svg;
          const canvas=$('stage')?.querySelector?.('.prism-paper-canvas');
          if(canvas){canvas.innerHTML=res.svg;}
          else if(state.scene==='data')render();
        }
      }catch(e){if(rev===epoch)ui.error=e.message;}
    },180);
  }
  function scheduleFigureTitleSync(figId,title){
    figLiveId=figId;figLiveTitle=title;
    if(figTimer)clearTimeout(figTimer);
    const rev=epoch;
    figTimer=setTimeout(async()=>{
      const id=figLiveId,val=figLiveTitle;
      figTimer=null;
      if(rev!==epoch||!id)return;
      try{
        const res=await call('prism.figure.update',{figureId:id,op:'update_meta',payload:{title:val}});
        if(rev!==epoch)return;
        w=res.workspace;
        if(ui.group==='figure'&&ui.id===id){
          ui.svg=res.svg;
          const canvas=$('stage')?.querySelector?.('.prism-figure-stage .prism-paper-canvas');
          if(canvas)canvas.innerHTML=res.svg;
        }
      }catch(_){}
    },220);
  }
  const updateFig=(op,payload)=>mutate('prism.figure.update',{figureId:ui.id,op,payload});
  const style=(patch,extra={})=>{
    if(liveTimer){clearTimeout(liveTimer);liveTimer=null;livePatch={};}
    return mutate('prism.graph.update_style',{graphId:ui.id,style:patch,...extra},true);
  };
  const struct=(op,payload,tid=table().tableId)=>mutate('prism.table.structure',{tableId:tid,op,payload});
  function paste(text,mode='overwrite',hasHeaderRow=false){
    ui.modal=null;
    return mutate('prism.table.paste',{tableId:table().tableId,text,anchor:loc(),mode,hasHeaderRow},true);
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
    return mutate('prism.analysis.run',{analysisId:ui.id,tableId:t.tableId,test,params,name:methodLabel(test)+' · '+t.name});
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
  async function command(cmd,arg,ev){
    const t=table(),obj=selected(),parts=arg.split(':'),[i,j]=parts.map(Number);
    if(cmd==='nav'||cmd==='insp'){
      if(cmd==='insp'&&['table','legacy'].includes(viewKey()))return;
      const narrow=window.matchMedia?.('(max-width:980px)').matches;
      ui.css[cmd]=ui.css[cmd]?'':'is-'+cmd+(narrow?'-drawer-open':'-collapsed');
      if(narrow)ui.css[cmd==='nav'?'insp':'nav']='';
    }else if(cmd==='modal'||cmd==='close'){
      ui.ctx=null;ui.modal=cmd==='close'?null:(arg||null);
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
        parts[1]==='sub'?{scope:'col',kind:'sub',index:Number(parts[2]),sub:Number(parts[3])}:
        {scope:'col',kind:'grp',index:Number(parts[2])};
    }else if(cmd==='dupItem'){
      ui.ctx=null;const [k,id]=parts;
      if(k==='table')return mutate('prism.table.structure',{tableId:id,op:'duplicate_table',payload:{}});
      if(k==='analysis')return mutate('prism.analysis.run',{analysisId:id,action:'duplicate'});
      if(k==='graph')return mutate('prism.graph.update_style',{graphId:id,action:'duplicate'});
      if(k==='figure')return mutate('prism.figure.update',{figureId:id,op:'duplicate_figure',payload:{}});
    }else if(cmd==='delItem'){
      ui.ctx=null;const [k,id]=parts;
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
      ui.ctx=null;ui.legacy=true;ui.legacyOpen=true;
      if(cmd==='legacy')state.gridRole='experiment';
      return configureStats({source:cmd==='legacy'?'workbook':'image',keepBinding:true});
    }else if(cmd==='create')return mutate('prism.table.create',{kind:arg,name:KINDS[arg]+' '+(w.tables.length+1)});
    else if(cmd==='sync'){
      const meta=w.imageSourceMeta||{},mode=ui.mode||meta.modes?.[0];
      const chosen=ui.syncSelected?.mode===mode?ui.syncSelected.metrics:defaultSyncMetrics(mode);
      if(!chosen.length)throw Error('请至少勾选一项要同步的指标');
      const timepoint=val('time')||ui.syncTime||'';
      const channel=val('channel')||ui.syncCh||'';
      const tableKind=val('kind')||ui.syncKind||'auto';
      let last=null;
      for(const metric of chosen){
        last=await mutate('prism.table.import_image',{mode,metric,timepoint,channel,tableKind});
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
    else if(cmd==='palette')return style({palette:arg});
    else if(cmd==='palNew'){
      ui.paletteDraft={id:'',label:'自定义配色',colors:['#2B4C7E','#B84231','#0E7C6B']};
      ui.modal='palette';
    }else if(cmd==='palEdit'){
      const p=w.capabilities.palettes[arg];
      if(!p?.custom)return;
      ui.paletteDraft={id:arg,label:p.label,colors:[...p.colors]};
      ui.modal='palette';
    }else if(cmd==='palAddColor'){
      if(ui.paletteDraft&&ui.paletteDraft.colors.length<12)ui.paletteDraft.colors.push('#4A6FA5');
    }else if(cmd==='palDelColor'){
      if(ui.paletteDraft&&ui.paletteDraft.colors.length>1)ui.paletteDraft.colors.splice(Number(arg),1);
    }else if(cmd==='palSave'){
      if(!ui.paletteDraft)return;
      const out=await call('presets.palette',{action:'save',id:ui.paletteDraft.id||undefined,label:ui.paletteDraft.label,colors:ui.paletteDraft.colors});
      w.capabilities.palettes={...w.capabilities.palettes,...Object.fromEntries(out.presets.customPalettes.map(p=>[p.id,p]))};
      ui.modal=null;ui.paletteDraft=null;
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
    else if(cmd==='dark')return style({previewTheme:obj.style.previewTheme==='dark'?'paper':'dark'});
    else if(cmd==='zoom')ui.zoom=i;
    else if(cmd==='plus'||cmd==='minus')ui.zoom=Math.max(.25,Math.min(4,(ui.zoom||1)+(cmd==='plus'?.25:-.25)));
    else if(cmd==='place'){
      const f=get('figure',val('dest'));
      if(!f)return mutate('prism.figure.create',{preset:'2x2',slots:[{row:1,col:1,graphId:ui.id}]});
      const slot=f.slots.find(x=>!x.graphId);
      if(!slot)throw Error('没有空槽位');
      return mutate('prism.figure.update',{figureId:f.figureId,op:'assign_slot',payload:{slotId:slot.slotId,graphId:ui.id}});
    }else if(cmd==='empty')return updateFig('clear_slot',{slotId:arg});
    else if(cmd==='swap')return updateFig('swap_slots',{slotA:obj.slots[i].slotId,slotB:obj.slots[(i+1)%obj.slots.length].slotId});
    else if(cmd==='deleteFig')return updateFig('delete_figure',{});
    else if(cmd==='export'){
      const here=ui;
      const result=ui.group==='figure'?await call('prism.figure.export_svg',{figureId:ui.id}):
        await call('prism.graph.export_svg',{graphId:ui.id,...(ui.width==='px'?{widthPx:num('custom')}:{widthMm:ui.width==='mm'?num('custom'):Number(ui.width)})});
      here.path=result.savedPath;here.modal=null;toast('已导出 '+here.path);
    }else if(['exclude','restore','clear'].includes(cmd)){
      const c=cmd==='restore'?loc(i,j):loc(),cell=t.layout.cells[c.columnId][c.row];
      ui.modal=null;ui.ctx=null;
      if(!cell){toast('空格没有可排除的数值');render();return;}
      return mutate('prism.table.exclude',{tableId:t.tableId,cells:[c],action:cmd==='clear'?'clear':cell.excluded?'include':'exclude'},true);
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
        ui.paletteDraft.colors[idx]=String(v).trim().toUpperCase();
        render();
      }
      return;
    }else if(key==='palLabel'){
      if(ui.paletteDraft)ui.paletteDraft.label=String(v||'');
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
    else if(group==='s')return style({[k]:v},k==='title'?{name:v}:{});
    else if(group==='sig')return style({significanceVisibility:{[k]:v}});
    else if(group==='f'||group==='l')return updateFig('update_meta',group==='l'?{labelStyle:{[k]:v}}:{[k]:k==='widthMm'?Number(v):v});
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
    }else if(key==='width'){ui.width=v;ui.custom=null;}
    else if(key==='custom'){ui.custom=v;return;}
    else if(key==='title')return struct('rename_table',{name:v});
    else if(key==='test'){ui.test=v;ui.params={};ui.pending=true;}
    else if(ui.group==='analysis'&&!ui.modal){
      if(key.startsWith('pick:')){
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
    const el=event.target.closest?.('[data-pcmd]');
    if(el&&!el.disabled){
      if(ui.ctx&&!event.target.closest?.('#p-ctx-menu')&&!['itemMenu','colMenu'].includes(el.dataset.pcmd))ui.ctx=null;
      return enqueue(()=>command(el.dataset.pcmd,el.dataset.arg||'',event));
    }
    if(ui.ctx&&!event.target.closest?.('#p-ctx-menu')){ui.ctx=null;render();}
  });
  document.addEventListener('dblclick',event=>{
    if(state.scene!=='data'||!w)return;
    const item=event.target.closest?.('[data-ptree-ctx]');
    if(item){
      const [k,id]=item.dataset.ptreeCtx.split(':');
      ui.renaming={scope:'item',kind:k,id};ui.ctx=null;render();return;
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
      const role=roleNode.dataset.role;
      const map={'chart-title':'title','x-axis-title':'xLabel','y-axis-title':'yLabel'};
      const fieldName=map[role];
      if(fieldName){
        ui.canvasEdit={field:fieldName,value:selected().style[fieldName]||'',x:role==='y-axis-title'?20:180,y:role==='chart-title'?18:role==='x-axis-title'?380:160};
        render();
      }
    }
  });
  document.addEventListener('input',e=>{
    if(state.scene!=='data'||!w)return;
    const el=e.target;
    if(el?.dataset?.pcanvasedit&&ui.group==='graph'&&selected()){
      const fld=el.dataset.pcanvasedit;
      selected().style[fld]=el.value;
      ui.canvasEdit.value=el.value;
      applyLiveGraphDom('s.'+fld,el.value);
      const inspIn=$('p-s.'+fld);if(inspIn)inspIn.value=el.value;
      scheduleGraphSync(ui.id,{[fld]:el.value},fld==='title'?{name:el.value}:{});
      return;
    }
    const key=el?.dataset?.pfield;
    if(!key)return;
    if(key==='palLabel'&&ui.paletteDraft){ui.paletteDraft.label=el.value;return;}
    if(key.startsWith('palHex:')&&ui.paletteDraft){
      const idx=Number(key.split(':')[1]);
      if(/^#[0-9a-fA-F]{6}$/.test(el.value.trim()))ui.paletteDraft.colors[idx]=el.value.trim().toUpperCase();
      return;
    }
    if(ui.group==='graph'&&selected()&&key.startsWith('s.')){
      const sub=key.slice(2);
      if(['title','xLabel','yLabel'].includes(sub)){
        selected().style[sub]=el.value;
        applyLiveGraphDom(key,el.value);
        scheduleGraphSync(ui.id,{[sub]:el.value},sub==='title'?{name:el.value}:{});
      }else if(['barFillOpacity','pointOpacity','pointSize','barStrokeWidth','titleFontSize','axisLabelFontSize','barWidthPct','errorBarWidth','errorBarCapWidth','lineWidth'].includes(sub)){
        const numVal=el.value===''?null:Number(el.value);
        if(numVal==null||!Number.isFinite(numVal))return;
        selected().style[sub]=numVal;
        applyLiveGraphDom(key,numVal);
        scheduleGraphSync(ui.id,{[sub]:numVal});
      }
    }else if(ui.group==='figure'&&selected()&&key==='f.title'){
      selected().title=el.value;
      const svg=$('stage')?.querySelector?.('.prism-figure-stage .prism-paper-canvas svg text');
      if(svg)svg.textContent=el.value;
      scheduleFigureTitleSync(ui.id,el.value);
    }
  });
  function commit(el,next){
    const [row,i]=el.dataset.pcell.split(':').map(Number),t=table(),columnId=t.columns[i][0];
    const cell=t.layout.cells[columnId][row],rawStr=String(cell?.value??'');
    const unit=el.dataset.unit||t.source?.unit||'';
    const shownStr=cell?fmtCell(cell.value,unit):'';
    const value=el.value;
    // Never overwrite full raw precision when the user blurred an untouched formatted cell.
    if(value===rawStr||(el.dataset.editing!=='1'&&value===shownStr)){
      el.value=shownStr;delete el.dataset.editing;
      if(next)move(...next);
      return;
    }
    el.dataset.committed=value;delete el.dataset.editing;
    return enqueue(async()=>{
      await mutate('prism.table.edit',{tableId:t.tableId,edits:[{row,columnId,value}]},true);
      if(state.scene==='data'&&table()?.tableId===t.tableId&&ui.group==='table')move(...(next||[ui.row,ui.col]));
    });
  }
  document.addEventListener('change',e=>{
    const el=e.target,key=el.dataset?.pfield;
    if(e.isComposing)return;
    if(el.dataset?.pcell&&el.dataset.committed!==el.value)return commit(el);
    if(el.dataset?.prename&&ui.renaming)return enqueue(()=>commitRename(el.dataset.prename,el.value));
    if(key){
      const value=el.type==='checkbox'?el.checked:(el.type==='number'||el.type==='range')?(el.value===''?null:Number(el.value)):el.value;
      return enqueue(()=>change(key,value));
    }
  });
  function move(row,col){
    const el=$('pc-'+row+':'+col);
    if(el){el.focus();el.select();}
  }
  document.addEventListener('focusin',e=>{
    const el=e.target;
    if(el?.dataset?.pcell){
      [ui.row,ui.col]=el.dataset.pcell.split(':').map(Number);
      delete el.dataset.committed;
      // Restore full IEEE-754 precision for editing.
      if(el.dataset.raw!==undefined){el.value=el.dataset.raw;el.dataset.editing='1';}
    }
  });
  document.addEventListener('focusout',e=>{
    const el=e.target;
    if(el?.dataset?.pcell&&el.dataset.editing==='1'){
      const t=table();if(!t)return;
      const [row,i]=el.dataset.pcell.split(':').map(Number),cid=t.columns[i]?.[0];
      const cell=cid&&t.layout.cells[cid][row];
      if(el.value===String(cell?.value??'')){
        el.value=cell?fmtCell(cell.value,el.dataset.unit||t.source?.unit||''):'';
        delete el.dataset.editing;
      }
    }
  });
  document.addEventListener('paste',e=>{
    const text=e.clipboardData?.getData('text/plain');
    if(e.target.dataset?.pcell&&/[\n\r\t]/.test(text)){
      e.preventDefault();return enqueue(()=>paste(text));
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
    if(e.target.dataset?.pcell){
      e.preventDefault();[ui.row,ui.col]=e.target.dataset.pcell.split(':').map(Number);
      ui.ctx={scope:'cell',row:ui.row,col:ui.col,x:e.clientX,y:e.clientY};render();
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.isComposing||e.keyCode===229)return;
    const el=e.target;
    if(el?.dataset?.pcanvasedit){
      if(e.key==='Escape'||e.key==='Enter'){
        e.preventDefault();
        const fld=el.dataset.pcanvasedit,v=el.value;
        ui.canvasEdit=null;
        if(e.key==='Enter'&&selected()){
          selected().style[fld]=v;
          return enqueue(()=>style({[fld]:v},fld==='title'?{name:v}:{}));
        }
        render();
      }
      return;
    }
    if(el?.dataset?.prename){
      if(e.key==='Escape'){e.preventDefault();ui.renaming=null;render();return;}
      if(e.key==='Enter'){e.preventDefault();return enqueue(()=>commitRename(el.dataset.prename,el.value));}
      return;
    }
    if(e.key==='Escape'&&(ui.modal||ui.ctx||ui.outlierOpen)){ui.modal=null;ui.ctx=null;ui.outlierOpen=false;render();return;}
    if(!el?.dataset?.pcell)return;
    const t=table(),[r,c]=el.dataset.pcell.split(':').map(Number);
    if(e.key==='Escape'){
      const raw=t.layout.cells[t.columns[c][0]][r]?.value??'';
      el.value=String(raw);el.dataset.editing='1';el.select();return;
    }
    if(el.selectionEnd===el.selectionStart&&((e.key==='ArrowLeft'&&el.selectionStart>0)||(e.key==='ArrowRight'&&el.selectionEnd<el.value.length)))return;
    const d=e.shiftKey?-1:1;
    const delta={Tab:[0,d],Enter:[d,0],ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1]}[e.key];
    if(!delta)return;
    e.preventDefault();
    let [row,col]=[r+delta[0],c+delta[1]];
    if(e.key==='Tab'&&(col<0||col>=t.columns.length)){row+=d;col=d===1?0:t.columns.length-1;}
    return commit(el,[Math.min(t.rowCount,Math.max(1,row)),Math.min(t.columns.length-1,Math.max(0,col))]);
  });
  document.addEventListener('pointerdown',e=>{
    const side=e.target.dataset?.rail;
    if(!side||!beginDrag(e,e.target,()=>{drag=null;}))return;
    drag={side,id:e.pointerId};
  });
  document.addEventListener('pointermove',e=>{
    if(!drag||drag.id!==e.pointerId)return;
    e.preventDefault();
    const el=$('prism'),rect=el.getBoundingClientRect(),left=drag.side==='nav';
    const size=Math.min(left?340:380,Math.max(left?180:220,left?e.clientX-rect.left:rect.right-e.clientX));
    const key='--prism-'+drag.side+'-w';
    ui.widths[drag.side]=key+':'+size+'px';el.style.setProperty(key,size+'px');
  });
  function bindingStatus(){
    const b=w?.paperBinding;
    if(!b?.analysisId)return '';
    if(b.stale)return '论文 · 待刷新';
    const a=get('analysis',b.analysisId);
    return `论文 · P = ${fmtP(b.pValue)}${b.stars?' · '+b.stars:''} · ${methodLabel(a?.test)}`;
  }
  function historyHint(){
    return w?{undo:w.undo||0,redo:w.redo||0}:null;
  }
  function openTarget(group,id,nextWorkspace){
    if(nextWorkspace)w=nextWorkspace;
    choose(group,id);
    ui.legacy=false;
    return preview();
  }
  return {load,reset,active,render:paint,bindingStatus,historyHint,fmtCell,fmtP,openTarget};
};
