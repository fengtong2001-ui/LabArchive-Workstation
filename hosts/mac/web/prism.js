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
  const SCI_SWATCHES = [
    '#2B4C7E','#B84231','#0E7C6B','#D97706','#6D3FA8','#1E3A5F','#7C2D12','#14532D','#4C1D95',
    '#E64B35','#4DBBD5','#00A087','#3C5488','#F39B7F','#8491B4','#91D1C2','#DC0000','#7E6148',
    '#0072B2','#D55E00','#009E73','#CC79A7','#E69F00','#56B4E9','#F0E442','#3B82F6','#10B981',
    '#111827','#334155','#64748B','#94A3B8','#CBD5E1','#E2E8F0','#475569','#BE185D','#0F766E'
  ];
  let w,ui,epoch=0,queue=Promise.resolve(),drag=null,cpDrag=null,gridDrag=null,fillDrag=null,directDrag=null,barCtxTarget=null,suppressFocusEdit=false,liveTimer=null,livePatch={},liveExtra={},liveGraphId=null,figTimer=null,figLiveId=null,figLiveTitle=null;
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
    if(roleNode.style)roleNode.style.visibility='hidden';
    ui.canvasEdit={role,field:fieldName,value:origValue,origValue,pos:computeCanvasEditPos(rect,role,vw,vh),typ,hiddenNode:roleNode,...extra};
    syncCanvasEditorPortal();
    const ce=$('p-canvas-edit');
    if(ce){suppressFocusEdit=true;try{ce.focus();ce.select?.();}finally{suppressFocusEdit=false;}}
    return true;
  }
  function removeCanvasEditorPortal(){
    const host=typeof document!=='undefined'?document.getElementById?.('p-canvas-edit-host'):null;
    if(host){host.innerHTML='';host.remove?.();}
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
  }
  function repositionCanvasEditor(){
    const ce=ui?.canvasEdit;
    if(!ce)return;
    const el=$('p-canvas-edit');
    const node=findCanvasEditNode(ce)||ce.hiddenNode;
    if(!el||!node?.getBoundingClientRect)return;
    const vw=typeof window!=='undefined'&&window.innerWidth>0?window.innerWidth:1360;
    const vh=typeof window!=='undefined'&&window.innerHeight>0?window.innerHeight:900;
    const pos=computeCanvasEditPos(node.getBoundingClientRect(),ce.role,vw,vh);
    ce.pos=pos;
    el.style.left=pos.left+'px';el.style.top=pos.top+'px';el.style.width=pos.width+'px';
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
      return enqueue(()=>style({[ce.field]:valNow},ce.field==='title'?{name:valNow}:{}));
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
    const chips=SCI_SWATCHES.map(c=>`<button type="button" class="prism-cp-chip" data-pcmd="pickSwatch" data-arg="${c}" style="background:${c}" title="${c}" aria-label="选择 ${c}"></button>`).join('');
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
    if(cp.quickBar){
      const svg=$('stage')?.querySelector?.('.prism-paper-canvas svg');
      if(svg){
        for(const b of svg.querySelectorAll?.(`[data-palette-index="${cp.idx}"]`)||[]){
          b.setAttribute('fill',hex);b.setAttribute('stroke',hex);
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
  function reset() {
    epoch++; syncError=null;
    if(liveTimer){clearTimeout(liveTimer);liveTimer=null;}
    if(figTimer){clearTimeout(figTimer);figTimer=null;}
    if(ui?.canvasEdit)closeCanvasEdit(false,{silent:true});
    removeCanvasEditorPortal();
    livePatch={};liveExtra={};liveGraphId=null;figLiveId=null;figLiveTitle=null;
    w=null;
    ui={group:'table',id:null,table:null,row:1,col:0,sel:{anchor:{r:1,c:0},focus:{r:1,c:0},editing:false},internalClipboard:'',
        css:{},widths:{},mode:null,modal:null,zoom:0,width:85,dpi:300,lastExport:null,colorPicker:null,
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
  function computeSelectionStats(t,range=selRange(t)){
    if(!t)return {count:0,sum:0,mean:0};
    let count=0,sum=0;
    for(let r=range.rMin;r<=range.rMax;r++){
      for(let c=range.cMin;c<=range.cMax;c++){
        const cell=cellAt(t,r,c);
        if(cell&&!cell.excluded&&typeof cell.value==='number'&&Number.isFinite(cell.value)){count++;sum+=cell.value;}
      }
    }
    return {count,sum,mean:count?sum/count:0};
  }
  function selectionStatsHtml(t,range=selRange(t)){
    const st=computeSelectionStats(t,range);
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
    for(let r=1;r<=t.rowCount;r++){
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
  }
  function clearFillPreview(){
    const t=table();if(!t)return;
    for(let r=1;r<=t.rowCount;r++)for(let c=0;c<t.columns.length;c++)$('pctd-'+r+':'+c)?.classList?.toggle('is-fill-preview',false);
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
  function choose(group,id){
    if(ui?.canvasEdit)closeCanvasEdit(false,{silent:true});
    ui.group=group; ui.id=id; ui.legacy=false; ui.path=''; ui.modal=null; ui.ctx=null;
    ui.renaming=null; ui.outlierOpen=false; ui.canvasEdit=null; removeCanvasEditorPortal(); ui.svg=''; ui.error='';
    const obj=selected();
    if(obj?.tableId) ui.table=obj.tableId;
    if(group==='table'){ui.row=1;ui.col=0;ui.sel={anchor:{r:1,c:0},focus:{r:1,c:0},editing:false};}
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
      syncSelToLegacy();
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
  const path=()=>ui.lastExport?.savedPath?`<div class="prism-export-bar"><span class="truncate" title="${esc(ui.lastExport.savedPath)}">✓ ${esc(ui.lastExport.fileName||ui.lastExport.savedPath)}${ui.lastExport.widthPx?` · ${ui.lastExport.dpi} DPI (${ui.lastExport.widthPx}×${ui.lastExport.heightPx})`:''}</span>${pbtn('revealExport','在访达中显示','ghost')}</div>`:(ui.path?`<div class="prism-code-out">${esc(ui.path)}</div>`:'');
  function svgViewBoxAspect(svgText){
    const m=String(svgText||'').match(/viewBox\s*=\s*"([^"]+)"/);
    if(m){const parts=m[1].trim().split(/[\s,]+/).map(Number);if(parts.length===4&&parts[2]>0&&parts[3]>0)return {vw:parts[2],vh:parts[3],aspect:parts[3]/parts[2]};}
    return {vw:600,vh:420,aspect:0.7};
  }
  async function rasterizeSvgPng(svgText,widthMm,dpi){
    try{
      if(typeof document==='undefined'||!document.createElement||typeof Image==='undefined'||typeof Blob==='undefined'||typeof URL==='undefined'||!URL.createObjectURL)return '';
      const {aspect}=svgViewBoxAspect(svgText);
      const pxW=Math.max(64,Math.round(Math.max(20,Number(widthMm||85))/25.4*dpi));
      const pxH=Math.max(64,Math.round(pxW*aspect));
      const canvas=document.createElement('canvas');
      canvas.width=pxW;canvas.height=pxH;
      const ctx=canvas.getContext?.('2d');
      if(!ctx)return '';
      ctx.fillStyle='#ffffff';
      ctx.fillRect(0,0,pxW,pxH);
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
        <button type="button" class="prism-swatch-btn ${ui.colorPicker?.idx===idx?'is-active':''}" id="p-swatch-${idx}" data-pcmd="pickOpen" data-arg="${idx}" style="background:${esc(hex)}" aria-label="选择颜色 ${idx+1}" title="点击展开取色板"></button>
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
  function rangeCells(t,rg=selRange(t)){
    const out=[];
    for(let r=rg.rMin;r<=rg.rMax;r++)for(let c=rg.cMin;c<=rg.cMax;c++)out.push({row:r,columnId:t.columns[c][0]});
    return out;
  }
  function dataView(t){
    const l=t.layout,cols=t.columns,groups=l.groups||l.columns||l.ySeries,ex=[],unit=t.source?.unit||'';
    const rg=selRange(t),curCell=cellAt(t,rg.anchor.r,rg.anchor.c);
    const grid=Array.from({length:t.rowCount},(_,j)=>{
      const r=j+1,values=cols.map(([cid])=>l.cells[cid][r]);
      const count=values.filter(v=>v&&!v.excluded).length;
      return `<tr class="${count&&count<cols.length?'is-paired-warn':''}"><td class="prism-rn" data-prow-ctx="${r}" data-prow-sel="${r}" title="点击选中第 ${r} 行"><span class="pux-rn-num">${esc(t.rowLabels?.[r]||r)}</span><button class="pux-row-del" type="button" data-pcmd="removeRowAt" data-arg="${r}" title="删除第 ${r} 行" ${t.rowCount<=1?'disabled':''}>×</button></td>${values.map((cell,i)=>{
        if(cell?.excluded)ex.push({label:`${cols[i][1]} · 第 ${r} 行`,val:fmtCell(cell.value,unit),raw:cell.value,arg:`${r}:${i}`});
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
    }).join('');
    const colRenaming=(scope,idx,sub)=>ui.renaming?.scope==='col'&&ui.renaming.kind===scope&&ui.renaming.index===idx&&(sub==null||ui.renaming.sub===sub);
    const groupHeader=l.groups?`<tr class="prism-group-row"><th class="prism-rn-hd is-select-all" data-pselect-all="1" title="全选表格"></th>${groups.map((g,i)=>
      `<th class="pux-editable-th is-col-sel" colspan="${g.subcolumns.length}" data-pgrp-sel="${i}" data-pcol-ctx="grp:${i}" data-pcmd-dbl="renameStart:col:grp:${i}" title="${esc(g.name)}（单击选整组 · 双击改名）">${
        colRenaming('grp',i)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:grp:${i}" value="${esc(g.name)}">`:
        `<span>${esc(g.name)}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="grp:${i}" title="列操作">⋯</button>`}</th>`).join('')}
      <th class="pux-col-add" rowspan="2"><button class="pux-col-add-btn" type="button" data-pcmd="more" title="新增组">＋ 新增组</button></th></tr>`:'';
    const subHeader=`<tr class="${l.groups?'prism-sub-row':''}"><th class="prism-rn-hd ${l.groups?'':'is-select-all'}" ${l.groups?'':'data-pselect-all="1" title="全选表格"'}>${l.groups?'行':''}</th>${cols.map((c,i)=>{
      if(l.groups){
        const gi=groups.findIndex(g=>g.groupId===c[2]),si=groups[gi].subcolumns.findIndex(s=>s.subcolumnId===c[0]);
        return `<th class="pux-editable-th is-col-sel" data-pcol-sel="${i}" data-pcol-ctx="sub:${gi}:${si}" title="${esc(c[1])}（单击选整列 · 双击改名）">${
          colRenaming('sub',gi,si)?`<input autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" class="pux-inline-rename" id="p-rename-input" data-prename="col:sub:${gi}:${si}" value="${esc(c[1])}">`:
          `<span>${esc(c[1])}</span><button class="pux-th-more" type="button" data-pcmd="colMenu" data-arg="sub:${gi}:${si}" title="子列操作">⋯</button>`}</th>`;
      }
      if(l.xColumn&&i===0)return `<th class="prism-x-col is-col-sel" data-pcol-sel="${i}" title="单击选中 X 轴整列">${esc(c[1])}</th>`;
      const gi=l.xColumn?i-1:i;
      return `<th class="pux-editable-th is-col-sel" data-pcol-sel="${i}" data-pcol-ctx="grp:${gi}" title="${esc(c[1])}（单击选整列 · 双击改名）">${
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
      <span id="p-sel-stats-wrap">${selectionStatsHtml(t,rg)}</span>
      <span>拖选矩形 · ⌘C/⌘X/⌘V 双向粘贴 · ⌘Z 撤销 · F2 编辑</span></div>`;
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
    const tbRight=zone(pbtn('dark',st.previewTheme==='dark'?'白纸':'夜间','ghost','',false,'切换预览底色')+pbtn('modal','拼版','secondary','add',false,'加入多图拼版')+
      `<button type="button" class="btn btn-primary pux-btn-primary prism-export-trigger" id="p-export-trigger" data-pcmd="exportMenu" aria-haspopup="menu">导出 ▾</button>`+
      pbtn('insp','样式','ghost pux-insp-toggle'));
    const palettes=Object.entries(w.capabilities.palettes).map(([k,v])=>{
      const btnHtml=`<button class="prism-palette-opt ${k===st.palette?'is-active':''}" type="button" data-pcmd="palette" data-arg="${esc(k)}"><span class="truncate">${esc(v.label)}</span><span class="prism-swatch-strip">${v.colors.slice(0,6).map(color=>`<i class="prism-swatch-dot" style="background:${color}"></i>`).join('')}</span></button>`;
      if(v.custom)return `<div class="prism-palette-row">${btnHtml}<button class="prism-palette-act" type="button" data-pcmd="palEdit" data-arg="${esc(k)}" title="编辑配色">✎</button><button class="prism-palette-act is-danger" type="button" data-pcmd="palDelete" data-arg="${esc(k)}" title="删除配色">×</button></div>`;
      return btnHtml;
    }).join('');
    const namesById=Object.fromEntries(t.columns.map(c=>[c[2],c[3]]));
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
    const body=`<div class="prism-svg-stage ${ui.zoom?'is-zoomed':''}" style="position:relative"><div class="prism-paper-canvas ${st.previewTheme==='dark'?'is-dark-preview':''}" style="width:${ui.zoom?Math.round(620*ui.zoom)+'px':'100%'};${ui.zoom?'max-width:none;flex:none':''}">${ui.svg}<div class="prism-direct-overlay" id="p-direct-overlay"></div></div></div>`;
    return [tbLeft,tbRight,body,inspector];
  }
  function figureView(f){
    const style=f.labelStyle;
    const tbLeft=zone(pbtn('nav','≡','ghost pux-btn-icon','',false,'折叠/展开目录')+'<span class="pux-tb-divider"></span>'+
      select('preset',PRESETS,f.preset)+input('f.title',f.title)+select('f.widthMm',{85:'85 mm 单栏',175:'175 mm 双栏',[f.widthMm]:f.widthMm+' mm'},f.widthMm));
    const tbRight=zone(`<button type="button" class="btn btn-primary pux-btn-primary prism-export-trigger" id="p-export-trigger" data-pcmd="exportMenu" aria-haspopup="menu">导出 ▾</button>`+
      pbtn('insp','布局','ghost pux-insp-toggle'));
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
    else if(!t)view=[zone(pbtn('nav','≡','ghost pux-btn-icon')),'',empty,''];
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
      <div class="prism-resizer prism-resizer-right" data-rail="insp"></div><aside class="prism-inspector"><div class="prism-pane-hd"><span>${({analysis:'分析参数',graph:'图表样式',figure:'拼版布局'})[vk]||'属性'}</span>${pbtn('insp','×','ghost pux-btn-icon','',false,'收起')}</div><div class="prism-insp-scroll" id="p-insp">${inspector}</div></aside>${modal()}${colorPopoverHtml()}${ctxMenu()}</div>`;
    ['p-tree','p-insp','p-scroll'].forEach((id,i)=>{if($(id))[$(id).scrollTop,$(id).scrollLeft]=offsets[i];});
    if(ui.renaming){const rn=$('p-rename-input');if(rn){rn.focus();rn.select?.();}}
    syncDirectOverlay();
    syncCanvasEditorPortal();
    if(ui.canvasEdit){const ce=$('p-canvas-edit');if(ce){suppressFocusEdit=true;try{ce.focus();ce.select?.();}finally{suppressFocusEdit=false;}}}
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
  function submitSync(job) {
    const rev=epoch;
    pendingSync = pendingSync.then(job).catch(error => {
      if(rev===epoch){syncError=error;ui.error=error.message;}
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
    livePatch={...livePatch,...patch};
    liveExtra={...liveExtra,...extra};
    if(liveTimer)clearTimeout(liveTimer);
    const rev=epoch;
    graphFlush=()=>{
      const gid=liveGraphId,payload={...livePatch},mergedExtra={...liveExtra};
      liveTimer=null;livePatch={};liveExtra={};
      if(rev!==epoch||!gid)return;
      submitSync(async()=>{
        if(rev!==epoch)return;
        syncError=null;
        const res=await call('prism.graph.update_style',{graphId:gid,style:payload,...mergedExtra});
        if(rev!==epoch)return;
        w=res.workspace;
        if(ui.group==='graph'&&ui.id===gid){
          ui.svg=res.svg;
          const canvas=$('stage')?.querySelector?.('.prism-paper-canvas');
          if(canvas){canvas.innerHTML=res.svg+'<div class="prism-direct-overlay" id="p-direct-overlay"></div>';syncDirectOverlay();applyCanvasEditHidden(ui.canvasEdit);}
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
    const rev=epoch;
    figureFlush=()=>{
      const id=figLiveId,val=figLiveTitle;
      figTimer=null;
      if(rev!==epoch||!id)return;
      submitSync(async()=>{
        if(rev!==epoch)return;
        syncError=null;
        const res=await call('prism.figure.update',{figureId:id,op:'update_meta',payload:{title:val}});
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
    let mergedPatch={...patch},mergedExtra={...extra};
    if(liveTimer){
      clearTimeout(liveTimer);
      if(liveGraphId===ui.id){
        mergedPatch={...livePatch,...patch};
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
    if(table())syncSelToLegacy();
    toast(kind==='redo'?'已重做表格操作':'已撤销表格操作');
    render();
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
    const bars=Array.from(svg.querySelectorAll?.('rect[data-role="bar"],rect[data-role="box"]')||[]);
    bars.forEach((b,idx)=>{
      const r=rel(b.getBoundingClientRect());
      if(!(r.width>4)||!(r.height>4))return;
      parts.push(`<span class="prism-direct-handle is-bar-edge" data-direct-handle="bar-left" data-bar-idx="${idx}" style="left:${r.left.toFixed(1)}px;top:${r.top.toFixed(1)}px;height:${r.height.toFixed(1)}px" title="左右拖动调整柱宽"></span>`);
      parts.push(`<span class="prism-direct-handle is-bar-edge" data-direct-handle="bar-right" data-bar-idx="${idx}" style="left:${(r.left+r.width).toFixed(1)}px;top:${r.top.toFixed(1)}px;height:${r.height.toFixed(1)}px" title="左右拖动调整柱宽"></span>`);
    });
    const xAxis=svg.querySelector?.('line[data-role="x-axis"]');
    const yAxis=svg.querySelector?.('line[data-role="y-axis"]');
    if(xAxis&&yAxis){
      const xr=rel(xAxis.getBoundingClientRect());
      const yr=rel(yAxis.getBoundingClientRect());
      const xEnd=xr.left+xr.width, yTop=yr.top, yBot=yr.top+yr.height;
      parts.push(`<span class="prism-direct-handle is-axis-x" data-direct-handle="x-axis-end" style="left:${xEnd.toFixed(1)}px;top:${yBot.toFixed(1)}px" title="左右拖动调整 X 轴长度"></span>`);
      parts.push(`<span class="prism-direct-handle is-axis-y" data-direct-handle="y-axis-end" style="left:${xr.left.toFixed(1)}px;top:${yTop.toFixed(1)}px" title="上下拖动调整 Y 轴高度"></span>`);
      parts.push(`<span class="prism-direct-handle is-plot-corner" data-direct-handle="plot-corner" style="left:${xEnd.toFixed(1)}px;top:${yTop.toFixed(1)}px" title="拖动调整坐标系宽高"></span>`);
    }
    const sigG=svg.querySelector?.('g[data-role="sig-brackets"]');
    if(sigG&&sigG.querySelector?.('path')){
      const br=rel(sigG.getBoundingClientRect());
      if(br.width>8&&br.height>4){
        parts.push(`<span class="prism-direct-handle is-sig-bracket" data-direct-handle="sig-bracket" style="left:${br.left.toFixed(1)}px;top:${(br.top+br.height/2).toFixed(1)}px;width:${br.width.toFixed(1)}px" title="上下拖动调整显著性括号高度"></span>`);
      }
    }
    ov.innerHTML=parts.join('');
  }
  function closeBarCtxMenu(){
    barCtxTarget=null;
    if(typeof document==='undefined')return;
    document.getElementById?.('p-bar-ctx-menu')?.remove?.();
  }
  function openBarCtxMenu(barNode,clientX,clientY){
    if(typeof document==='undefined'||!document.createElement||!selected())return;
    closeExportMenus();
    const gId=barNode.getAttribute?.('data-group-id')||'';
    const gName=barNode.getAttribute?.('data-group-name')||'此组';
    const palIdx=Number(barNode.getAttribute?.('data-palette-index')||0);
    const barRect=barNode.getBoundingClientRect?.()||{left:clientX,top:clientY,right:clientX+24,bottom:clientY+24,width:24,height:24};
    barCtxTarget={groupId:gId,groupName:gName,palIdx,barRect:{left:barRect.left,top:barRect.top,right:barRect.right,bottom:barRect.bottom,width:barRect.width,height:barRect.height}};
    const menu=document.createElement('div');
    menu.id='p-bar-ctx-menu';
    menu.className='prism-bar-ctx-menu';
    menu.setAttribute?.('role','menu');
    menu.innerHTML=`<button type="button" class="prism-export-item" data-pbar-ctx="color"><span>修改「${esc(gName)}」颜色…</span></button>
      <button type="button" class="prism-export-item" data-pbar-ctx="rename"><span>重命名「${esc(gName)}」</span></button>`;
    document.body?.appendChild?.(menu);
    const vw=(typeof window!=='undefined'&&window.innerWidth)||1360;
    const vh=(typeof window!=='undefined'&&window.innerHeight)||900;
    const mw=menu.offsetWidth||210,mh=menu.offsetHeight||78;
    menu.style.left=`${Math.round(clampNum(clientX,8,Math.max(8,vw-mw-8)))}px`;
    menu.style.top=`${Math.round(clampNum(clientY,8,Math.max(8,vh-mh-8)))}px`;
  }
  function closeExportMenus(){
    ui.exportMenuOpen=false;ui.paperCtxOpen=false;
    closeBarCtxMenu();
    if(typeof document==='undefined')return;
    document.getElementById?.('p-export-menu')?.remove?.();
    document.getElementById?.('p-paper-ctx-menu')?.remove?.();
    document.getElementById?.('p-paper-ctx-sub')?.remove?.();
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
      <div class="wb-nb-ctx-sep"></div>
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
    const widthMm=isFig?Number(obj?.widthMm||175):(isNaN(ui.width)?Number(ui.custom||85):Number(ui.width||85));
    const baseName=(isFig?obj?.title:obj?.style?.title)||'prism-figure';
    let svgText=normalizeExportSvg(ui.svg);
    if(kind==='exportSvg'){
      const result=isFig?await call('prism.figure.export_svg',{figureId:ui.id}):
        await call('prism.graph.export_svg',{graphId:ui.id,...(ui.width==='px'?{widthPx:num('custom')}:{widthMm:ui.width==='mm'?num('custom'):Number(ui.width)})});
      here.path=result.savedPath;here.lastExport={savedPath:result.savedPath,fileName:(result.savedPath||'').split('/').pop(),format:'svg'};here.modal=null;toast('已导出 '+here.path);render();return;
    }
    if(!svgText){
      const rendered=isFig?await call('prism.figure.export_svg',{figureId:ui.id,writeToProject:false}):
        await call('prism.graph.render',{graphId:ui.id});
      svgText=normalizeExportSvg(rendered.svg||'');
    }
    const {vw,vh,aspect}=svgViewBoxAspect(svgText);
    if(kind==='copyVector'){
      const pngDataUrl=await rasterizeSvgPng(svgText,widthMm,dpi);
      const res=await call('host.copyToClipboard',{mode:'vector',svgText,pngBase64:pngDataUrl||'',dpi,width:vw,height:vh,widthMm,aspect});
      if(res?.copied)toast('已复制矢量图到剪贴板，可直接 ⌘V 粘贴到 Adobe Illustrator（可编辑）或 PPT');
      return;
    }
    if(kind==='copyBitmap'||kind==='copyPng'){
      const pngDataUrl=await rasterizeSvgPng(svgText,widthMm,dpi);
      if(!pngDataUrl){toast('当前环境不支持离屏位图复制，请改用「导出 PNG」');return;}
      const res=await call('host.copyToClipboard',{mode:'bitmap',pngBase64:pngDataUrl,dpi,width:vw,height:vh,widthMm,aspect});
      if(res?.copied)toast(`已复制 ${dpi} DPI 高清位图到剪贴板，可直接 ⌘V 粘贴到 PPT / Word`);
      return;
    }
    if(kind==='exportPng'){
      const dataBase64=await rasterizeSvgPng(svgText,widthMm,dpi);
      const res=await call('export.save_asset',{projectId,format:'png',name:baseName,dpi,widthMm,svg:svgText,dataBase64});
      here.path=res.savedPath;here.lastExport=res;
      toast(`已导出 ${res.fileName}（${res.dpi} DPI · ${res.widthPx}×${res.heightPx} px）`);
      render();return;
    }
    if(kind==='exportPdf'){
      let pdfBase64='';
      try{
        const nativePdf=await call('host.exportPdfFromSvg',{svg:svgText,widthMm,aspect});
        pdfBase64=nativePdf?.pdfBase64||'';
      }catch(_){pdfBase64='';}
      const res=await call('export.save_asset',{projectId,format:'pdf',name:baseName,dpi,widthMm,svg:svgText,dataBase64:pdfBase64});
      here.path=res.savedPath;here.lastExport=res;
      toast(`已导出矢量 PDF：${res.fileName}`);
      render();return;
    }
  }
  async function command(cmd,arg,ev){
    const t=table(),obj=selected(),parts=arg.split(':'),[i,j]=parts.map(Number);
    if(cmd==='nav'||cmd==='insp'){
      if(cmd==='insp'&&['table','legacy'].includes(viewKey()))return;
      const narrow=window.matchMedia?.('(max-width:980px)').matches;
      ui.css[cmd]=ui.css[cmd]?'':'is-'+cmd+(narrow?'-drawer-open':'-collapsed');
      if(narrow)ui.css[cmd==='nav'?'insp':'nav']='';
    }else if(cmd==='modal'||cmd==='close'){
      ui.ctx=null;ui.colorPicker=null;ui.modal=cmd==='close'?null:(arg||null);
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
      if(ui.canvasEdit)closeCanvasEdit(false,{silent:true});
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
      const out=await call('presets.palette',{action:'save',id:ui.paletteDraft.id||undefined,label:ui.paletteDraft.label,colors:ui.paletteDraft.colors});
      w.capabilities.palettes={...w.capabilities.palettes,...Object.fromEntries(out.presets.customPalettes.map(p=>[p.id,p]))};
      ui.paletteDraft=null;ui.colorPicker=null;
      toast('已更新分组配色并保存到自定义配色');
      return style({palette:out.paletteId});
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
    else if(cmd==='exportMenu'){openExportDropdown(ev?.target?.closest?.('[data-pcmd="exportMenu"]')||$('p-export-trigger'));return;}
    else if(cmd==='export'){return runExportAction('exportSvg');
    }else if(cmd==='exportPng'||cmd==='exportPdf'||cmd==='copyPng'||cmd==='copyVector'||cmd==='copyBitmap'){
      return runExportAction(cmd);
    }else if(cmd==='revealExport'){
      if(ui.lastExport?.savedPath){try{await call('host.revealExport',{path:ui.lastExport.savedPath});}catch(_){}}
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
    else if(key==='dpi'){ui.dpi=Number(v)>=450?600:300;return;}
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
    const barCtxBtn=event.target.closest?.('[data-pbar-ctx]');
    if(barCtxBtn&&barCtxTarget){
      const act=barCtxBtn.dataset.pbarCtx;
      const target=barCtxTarget;
      closeBarCtxMenu();
      if(act==='rename'){
        const svg=$('stage')?.querySelector?.('.prism-paper-canvas svg');
        const labelNode=svg?.querySelector?.(`[data-role="group-label"][data-group-id="${target.groupId}"]`);
        if(labelNode)openCanvasEditorForNode(labelNode);
        else toast('当前图型不支持直接重命名该组');
      }else if(act==='color'&&selected()){
        const st=selected().style;
        const curPal=w.capabilities.palettes[st.palette]||w.capabilities.palettes.nature;
        const colors=[...(curPal?.colors||['#2B4C7E','#B84231','#0E7C6B'])];
        const idx=Math.abs(target.palIdx||0)%Math.max(1,colors.length);
        ui.paletteDraft={id:curPal?.custom?st.palette:'',label:curPal?.custom?curPal.label:(curPal?.label||'自定义')+' · 自定义',colors};
        const hsv=hexToHsv(colors[idx]||'#2B4C7E');
        ui.colorPicker={idx,rect:target.barRect,quickBar:true,...hsv};
        render();
      }
      return;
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
      return enqueue(()=>runExportAction(k));
    }
    const el=event.target.closest?.('[data-pcmd]');
    if(el&&!el.disabled){
      if(el.dataset.pcmd==='exportMenu'){openExportDropdown(el);return;}
      closeExportMenus();
      if(ui.ctx&&!event.target.closest?.('#p-ctx-menu')&&!['itemMenu','colMenu'].includes(el.dataset.pcmd))ui.ctx=null;
      return enqueue(()=>command(el.dataset.pcmd,el.dataset.arg||'',event));
    }
    if(!event.target.closest?.('#p-export-menu')&&!event.target.closest?.('#p-paper-ctx-menu')&&!event.target.closest?.('#p-paper-ctx-sub')&&!event.target.closest?.('#p-bar-ctx-menu'))closeExportMenus();
    if(ui.ctx&&!event.target.closest?.('#p-ctx-menu')){ui.ctx=null;render();}
  });
  document.addEventListener('pointerover',event=>{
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
    return enqueue(async()=>{
      if(opts.growRow&&row===t.rowCount)await mutate('prism.table.structure',{tableId:t.tableId,op:'add_rows',payload:{count:1}},true);
      await mutate('prism.table.edit',{tableId:t.tableId,edits:[{row,columnId,value}]},true);
      if(state.scene==='data'&&table()?.tableId===t.tableId&&ui.group==='table')move(...(next||[ui.row,ui.col]),opts);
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
  function move(row,col,opts={}){
    const t=table();if(!t)return;
    const p=clampRC(t,row,col);
    ui.sel.anchor=p;ui.sel.focus={...p};ui.sel.editing=false;syncSelToLegacy();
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
    const text=e.clipboardData?.getData('text/plain');
    if(e.target.dataset?.pcell&&(!ui.sel.editing||/[\n\r\t]/.test(text))){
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
      const barNode=ui.group==='graph'?e.target.closest?.('[data-role="bar"],[data-role="box"]'):null;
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
    if(e.key==='Escape'&&(ui.exportMenuOpen||ui.paperCtxOpen||ui.colorPicker||ui.modal||ui.ctx||ui.outlierOpen)){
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
      const raw=t.layout.cells[t.columns[c][0]][r]?.value??'';
      el.value=String(raw);el.dataset.editing='1';ui.sel.editing=false;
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
    if(ui.colorPicker&&!e.target.closest?.('#p-color-popover')&&!e.target.closest?.('.prism-swatch-btn')){
      ui.colorPicker=null;render();
    }
    const selAll=e.target.closest?.('[data-pselect-all]');
    if(selAll&&ui.group==='table'&&table()&&e.button===0){
      const t=table();ui.sel={anchor:{r:1,c:0},focus:{r:t.rowCount,c:t.columns.length-1},editing:false};
      syncSelToLegacy();paintSelectionClasses();e.preventDefault();return;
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
        }
      })){
        canvas?.classList?.add('is-direct-dragging');
        dHandle.classList?.add('is-active');
        const xAxis=svg.querySelector?.('line[data-role="x-axis"]');
        const yAxis=svg.querySelector?.('line[data-role="y-axis"]');
        const basePlotW=st.plotWidth!=null?Number(st.plotWidth):(xAxis?Number(xAxis.getAttribute('x2'))-Number(xAxis.getAttribute('x1')):geo.vbW-132);
        const basePlotH=st.plotHeight!=null?Number(st.plotHeight):(yAxis?Number(yAxis.getAttribute('y2'))-Number(yAxis.getAttribute('y1')):300);
        const bars=Array.from(svg.querySelectorAll?.('rect[data-role="bar"],rect[data-role="box"]')||[]).map(el=>({
          el,x:Number(el.getAttribute('x')),w:Number(el.getAttribute('width')),cx:Number(el.getAttribute('x'))+Number(el.getAttribute('width'))/2
        }));
        const sigG=svg.querySelector?.('g[data-role="sig-brackets"]');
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
          baseSigY:Number(st.sigOffsetY||0),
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
  if(typeof window!=='undefined'&&window.addEventListener){
    window.addEventListener('resize',()=>{repositionCanvasEditor();syncDirectOverlay();closeExportMenus();});
  }
  document.addEventListener('scroll',repositionCanvasEditor,true);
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
  return {load,reset,active,render:paint,bindingStatus,historyHint,fmtCell,fmtP,openTarget,computePopoverPos,hexToHsv,hsvToHex,computeCanvasEditPos,selectionToTsv,parseTabular,computeFillEdits,computeSelectionStats,syncDirectOverlay};
};
