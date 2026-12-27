'use strict';
// Real packaged RPC, synthetic projects and a dedicated headless Edge profile.
const {runEdgeVerify}=require('./edge_headless_verify');
const fs=require('fs'),path=require('path');
const {execFileSync}=require('child_process');

async function verify({cdp,created,callBridge,sleep,checks,assertCheck:check,saveShot,bridgeErrors,rootDir}){
  const ev=expr=>cdp.eval(expr);
  const rpc=async(method,p={})=>{
    const r=await callBridge('prism.'+method,p);
    if(!r.ok)throw Error(method+' '+JSON.stringify(r.error));
    return r.result;
  };
  const wait=async expr=>{
    for(let n=0;n<220;n++){if(await ev(expr))return;await sleep(20);}
    throw Error('Timeout '+expr+' '+await ev("document.querySelector('.prism-inspector')?.innerText.slice(0,140)"));
  };
  const table=async(kind,name,text,opts={})=>{
    const {table:{tableId}}=await rpc('table.create',{kind,name,...opts});
    return (await rpc('table.paste',{tableId,text,mode:'replace',hasHeaderRow:false})).table;
  };
  const graph=async(t,chartType,title,style={},analysisId=null)=>{
    const r=await rpc('graph.render',{tableId:t.tableId,analysisId,style:{chartType,title,...style}});
    return r.graph.graphId;
  };
  const analyze=async(t,test)=>(await rpc('analysis.run',{tableId:t.tableId,test,params:{}})).analysis.analysisId;
  const col=await table('column','样本分布','1.2\t2.6\n1.5\t2.3\n1.6\t2.8\n1.8\t3.6\n1.9\t3.1\n1.4\t2.8\n2.1\t3.7\n2.3\t3.3',
    {groups:[{name:'对照组'},{name:'处理组'}]});
  const group=await table('grouped','增殖观测','1\t1.2\t1.1\t1.4\n1.4\t1.8\t2.1\t2.6\n1.8\t2.2\t3.4\t4\n2.1\t2.6\t4.4\t5.3\n2.6\t3.1\t5.8\t6.7',
    {groups:['对照组','处理组'].map(name=>({name,subcolumns:['重复 1','重复 2']}))});
  for(let i=1;i<=5;i++)await rpc('table.structure',{tableId:group.tableId,op:'rename_row',payload:{rowIndex:i,label:(i-1)*12+' h'}});
  const counts=await table('contingency','事件频数','12\t5\n6\t13',{rowLabels:['观察一','观察二'],groups:[{name:'阳性'},{name:'阴性'}]});
  const summary=await table('column','均值与标准差','2\t3\n0.3\t0.4\n6\t5',{entryFormat:'mean_sd_n'});
  const rows=[];
  for(let i=0;i<14;i++){
    const x=Math.pow(10,-2+i*.35);
    for(const delta of [-.13,.13])rows.push([x,1+8/(1+Math.pow(2/x,1.1))+delta,1+7/(1+Math.pow(12/x,1.3))-delta].join('\t'));
  }
  const xy=await table('xy','剂量响应',rows.join('\n'),{xColumn:{name:'浓度'},yColumns:[{name:'系列 A'},{name:'系列 B'}]});
  const lineId=await graph(group,'grouped_line','细胞增殖随时间的变化',{xLabel:'培养时间',yLabel:'相对增殖水平',palette:'nature'});
  const colId=await graph(col,'bar_scatter','两组样本的响应分布',{yLabel:'相对响应'},await analyze(col,'ttest_welch'));
  const countId=await graph(counts,'contingency_bar','事件构成',{stackedPercent:true},await analyze(counts,'contingency_test'));
  const aggId=await graph(summary,'scatter_mean','均值与误差');
  const rawId=await graph(xy,'xy_line_fit','XY 观测值');
  const olsId=await graph(xy,'xy_line_fit','线性回归',{},await analyze(xy,'linear_regression'));
  const doseId=await graph(xy,'xy_line_fit','剂量响应 · 四参数拟合',{xLabel:'浓度 (nM)',yLabel:'相对响应',xAxis:{logScale:true}},await analyze(xy,'four_pl'));
  await ev(`(async()=>{window.h=window.__edgeHook; await h.startup.catch(()=>{});h.acceptProject(${JSON.stringify(created.result)});
    h.state.scene='data';await h.refreshActiveScene();
    window.q=s=>document.querySelector(s);window.all=s=>[...document.querySelectorAll(s)];
    window.paper=()=>q('.prism-paper-canvas svg');
    window.roles=r=>[...paper().querySelectorAll('[data-role="'+r+'"]')];
    window.insp=()=>q('.ps62-insp-tabs').parentNode;window.ctrl=k=>document.getElementById('p-'+k);
    window.command=(k,v)=>all('[data-pcmd="'+k+'"]').find(b=>v===undefined||b.dataset.arg===v);
  })()`);
  const viewport=async(width,height,dark=false)=>{
    await cdp.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:2,mobile:false});
    await ev(`h.setTheme('${dark?'dark':'light'}',false)`);await sleep(90);
  };
  const open=async id=>{
    await ev(`(async()=>{await h.prism.openTarget('graph','${id}');h.render()})()`);
    await wait("!!paper()&&!!insp()");
  };
  const cmd=async(k,v)=>{
    const expr=`command('${k}',${JSON.stringify(v)})`;
    await wait('!!'+expr);
    await ev(expr+'.click()');
    await sleep(25);
  };
  const change=async(k,v)=>{
    await wait(`!!ctrl('${k}')`);
    await ev(`(()=>{const el=ctrl('${k}');window.lastControl=el;
      if(el.type==='checkbox')el.checked=${JSON.stringify(v)};else el.value=${JSON.stringify(v)};
      if(el.type==='range')el.dispatchEvent(new Event('input',{bubbles:true}));
      el.dispatchEvent(new Event('change',{bubbles:true}));})()`);
    await wait('!lastControl.isConnected');
  };
  const tab=async key=>{await cmd('inspTab',key);await wait(`command('inspTab','${key}').getAttribute('aria-selected')==='true'`);};
  const pop=async(k,v)=>{await cmd('popToggle',k);await cmd(k,v);await wait("!q('#p-ui-popover')");};
  const switchTo=async typ=>{await tab('overview');await pop('chartType',typ);await sleep(50);};
  const shot=async name=>{
    if(!process.env.EDGE_SHOT_DIR)return;
    await wait("!q('.toast')");await ev("insp().scrollTop=0");await sleep(240);await saveShot(name+'.png');
  };
  const seen=new Set();let panes=0;
  async function inspect(typ,variant=''){
    seen.add(typ);
    for(const key of ['overview','axes','sig','series']){
      await tab(key);
      const r=await ev(`(()=>{const el=insp();return {txt:el.textContent,fields:[...el.querySelectorAll('[data-pfield]')].map(x=>x.dataset.pfield),
        w:el.clientWidth,sw:el.scrollWidth,tabs:el.querySelectorAll('[role=tab]').length}})()`);
      const id=typ+' '+variant+' '+key;
      check(r.tabs===4&&r.w>0&&r.sw<=r.w+1,id+' visible and fits',JSON.stringify([r.tabs,r.w,r.sw]));
      if(!typ.includes('bar'))check(!/柱|填充图案|对照白|散点图层/.test(r.txt)&&
        !r.fields.some(k=>/^s\.(bar|controlWhite|dataLabel|sigLayout|scatterLayer)/.test(k)),id+' no bar options',r.txt);
      if(typ==='grouped_line'||typ==='xy_line_fit')check(!r.fields.includes('s.bracketStyle'),id+' no brackets');
      if(variant==='raw')check(!r.fields.some(k=>/show(Fit|Ci|Confidence)/.test(k)),id+' no fit options');
      if(variant==='summary'||typ==='bar_only'||typ==='contingency_bar')
        check(!r.fields.some(k=>/point|jitter/i.test(k)),id+' no raw marker options');
      if(key==='series'){
        const expected={box_whisker:'cs.whiskers',violin:'cs.widthPct',before_after:'cs.lineOpacity',
          grouped_line:'cs.openMarker',xy_line_fit:'cs.lineStyle',scatter_mean:'cs.errorBars'};
        check(r.fields.includes(expected[typ]||'s.barWidthPct'),id+' specific fields',r.txt);
      }
      panes++;
    }
  }
  const clickGeometry=async expr=>{
    const p=await ev(`(()=>{const e=${expr},r=e.getBoundingClientRect();if(e.tagName==='path'){
      const pt=e.getPointAtLength(e.getTotalLength()*.36).matrixTransform(e.getScreenCTM());return {x:pt.x,y:pt.y}}
      return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
    await cdp.clickAt(p.x,p.y);await sleep(75);
  };
  await viewport(1440,1000);
  await open(lineId);await inspect('grouped_line');
  const ids=await ev("roles('grouped-line').map(n=>n.dataset.seriesId)");
  await clickGeometry("roles('point').at(-1)");
  check(await ev("ctrl('series-select').value")===ids[1],'direct node series selection');
  await clickGeometry("roles('grouped-line')[0]");
  check(await ev("ctrl('series-select').value")===ids[0],'direct path series selection');
  await change('series-select',ids[1]);
  await change('cs.lineWidth',3.2);await change('cs.lineStyle','dashdot');await change('cs.pointShape','diamond');
  await change('cs.pointSize',5);await change('cs.openMarker','open');await change('cs.errorBars','sem');
  await change('cs.errorBarCapWidth',10);await change('cs.errorBarWidth',2);
  await cmd('plotColor','lineColor:#0E7C6B');
  await wait("roles('grouped-line')[1].getAttribute('stroke')==='#0E7C6B'");
  check(await ev(`roles('grouped-line')[0].getAttribute('stroke')==='#2B4C7E'&&roles('grouped-line')[1].getAttribute('stroke-width')==='3.2'
    &&roles('grouped-line')[1].getAttribute('stroke-dasharray')==='7,3,2,3'&&roles('point').at(-1).tagName==='polygon'
    &&roles('point').at(-1).getAttribute('fill')==='#FFFFFF'&&roles('error-bars')[0].lastChild.getAttribute('stroke')==='#0E7C6B'
    &&!!roles('legend')[0].querySelector('[stroke-dasharray="7,3,2,3"]')`),'one series, line, legend, node, errors');
  const exported=async graphId=>(await rpc('graph.export_svg',{graphId,writeToProject:false})).svg;
  check((await exported(lineId)).includes('stroke-dasharray="7,3,2,3"'),'exported dashdot');
  await shot('01_line_inspector_light');
  await cmd('seriesScope','all');await change('cs.lineWidth',2.7);
  check(await ev("roles('grouped-line').every(n=>n.getAttribute('stroke-width')==='2.7')"),'apply all replaces overrides');
  await change('cs.pointsOn',false);check(await ev("!roles('point').length"),'nodes off');
  await change('cs.pointsOn',true);
  await change('cs.errorBars','none');check(await ev("!roles('error-bars')[0].children.length"),'error off');
  await change('cs.errorBars','ci95');check(await ev("roles('error-bars')[0].children.length===30"),'CI errors');
  await change('cs.errorBars','sd');
  for(const palette of ['science','lancet','nejm','journal_bw_print','sci_bw','nature']){
    await tab('overview');await pop('palette',palette);
    await wait(`!!roles('grouped-line')[1]`);
    const current=await rpc('workspace');
    const preset=current.capabilities.palettes[palette];const expected=(preset.lineColors||preset.colors)[1];
    check(await ev(`roles('grouped-line')[1].getAttribute('stroke')==='${expected}'&&roles('point').at(-1).getAttribute('stroke')==='${expected}'`),'palette '+palette);
  }
  await tab('series');await change('series-select',ids[1]);
  await change('cs.lineStyle','dashed');await change('cs.lineWidth',3.6);
  await ev("q('[data-pcmd=pickPlot][data-arg^=lineColor]').click()");
  await wait("!!q('#p-cp-hex')");
  await ev("const hex=q('#p-cp-hex');hex.value='#DF627B';hex.dispatchEvent(new Event('input',{bubbles:true}))");
  await cmd('pickApplyBar');
  await wait("roles('grouped-line')[1].getAttribute('stroke')==='#DF627B'");
  await viewport(1180,930,true);await cmd('popToggle','view');await cmd('dark');
  await wait("!!q('.is-dark-preview')");
  check(await ev("roles('grouped-line')[0].getAttribute('stroke')!=='#2B4C7E'&&insp().scrollWidth<=insp().clientWidth+1"),'dark preview contrast and narrow layout');
  check(await ev("roles('grouped-line')[1].getAttribute('stroke-linecap')==='butt'"),'dash gaps stay open for thick lines');
  await shot('02_line_inspector_dark');
  await verifyExports({cdp,ev,wait,check,rootDir,svg:await exported(lineId)});
  check((await ev('__flushBeforeProjectSwitch()')).ok,'drain before reopen');
  const reopened=await callBridge('project.open',{path:rootDir});
  check(reopened.result?.projectSessionId!==created.result.projectSessionId,'fresh session on reopen');
  await ev(`(async()=>{__projectOpened(${JSON.stringify(reopened)});h.state.scene='data';await h.refreshActiveScene()})()`);
  check(reopened.ok&&(await exported(lineId)).includes('#DF627B'),'saved and reopened via packaged bridge');
  await viewport(1180,800);await open(lineId);
  await switchTo('grouped_bar_scatter');await inspect('grouped_bar_scatter');
  await switchTo('grouped_line');await tab('series');
  check(await ev("roles('grouped-line')[1].getAttribute('stroke')==='#DF627B'&&!!ctrl('cs.openMarker')"),'line restored on round trip');
  for(const typ of ['bar_scatter','bar_only','box_whisker','violin','scatter_mean','before_after']){
    await switchTo(typ);await inspect(typ,'grouped');
  }
  await open(rawId);await inspect('xy_line_fit','raw');
  await change('cs.lineOn',false);check(await ev("!roles('xy-line').length&&roles('point').length===56"),'raw scatter');
  await tab('axes');await change('logScale',true);
  check(await ev("roles('x-tick').length===6&&roles('x-tick')[0].textContent==='0.01'"),'log axis and dose ticks');
  await open(olsId);await inspect('xy_line_fit','OLS');
  check(await ev("roles('fit-summary').length===2&&roles('fit-summary')[0].textContent.includes('Y =')"),'two regression formulas');
  await change('s.showFittedCurve',false);
  check(await ev("!roles('xy-line').length&&!roles('ci-band').length"),'fit off without fallback');
  await viewport(1440,1070);await open(doseId);await inspect('xy_line_fit','4PL');
  await change('cs.lineStyle','dashed');await change('cs.lineWidth',2.5);await change('cs.pointOpacity',.65);
  await change('cs.pointShape','triangle');await change('cs.errorBars','sem');
  await change('s.showCiBand',false);check(await ev("!roles('ci-band').length"),'CI hidden');
  await change('s.showCiBand',true);await change('s.showFitSummary',false);
  check(await ev("!roles('fit-summary').length"),'summary hidden');await change('s.showFitSummary',true);
  check(await ev("roles('ci-band').length===2&&roles('fit-summary').length===2&&roles('fit-summary').every(e=>/IC50.*R²/.test(e.textContent))&&roles('error-bars')[0].childElementCount===84"),'4PL both summaries and repeats');
  check((await exported(doseId)).includes('stroke-dasharray="5,3"'),'dose export');
  await shot('03_dose_or_xy_inspector');
  await viewport(1440,1000);await open(colId);
  for(const typ of ['violin','box_whisker','before_after','scatter_mean','bar_only','bar_scatter']){
    await switchTo(typ);await inspect(typ);
    if(typ==='violin'||typ==='box_whisker'){
      await change('cs.widthPct',45);await change('cs.showMean',true);
      await change('cs.fillOpacity',.4);await change('cs.jitterMode','random');await change('cs.jitterWidth',17);
      if(typ==="violin"){await tab("overview");await pop("palette","science");await tab("series");}
      await cmd('plotColor','fillColor:#2C7A52');
      const role=typ==='violin'?'violin':'box';
      await wait(`roles('${role}')[0].getAttribute('fill')==='#2C7A52'`);
      check(await ev("roles('mean-marker').length===2&&roles('median').length===2"),typ+' markers');
      check((await exported(colId)).includes('#2C7A52'),typ+' export');
      await tab('overview');await pop('palette','science');await tab('series');
      check(await ev(`roles('${role}')[0].getAttribute('fill')==='#1F4E79'`),typ+' palette');
      if(typ==='box_whisker')await shot('04_box_violin_inspector');
    }else if(typ==='before_after'){
      await change('cs.lineOpacity',.55);await change('cs.lineStyle','dashed');await change('cs.pointSize',5);
      await clickGeometry("roles('point').at(-1)");
      check(await ev("ctrl('series-select').value===roles('point').at(-1).dataset.groupId&&roles('pair-line')[0].getAttribute('stroke-opacity')==='0.55'"),'paired point and opacity');
      check((await exported(colId)).includes('stroke-opacity="0.55"'),'pair export');
      await cmd('plotColor','lineColor:#2C7A52');
      await wait("roles('pair-line').every(e=>e.getAttribute('stroke')==='#2C7A52')");
      check(await ev("roles('point')[0].getAttribute('fill')!=='#2C7A52'"),'paired line isolated from point colors');
      await shot('05_before_after_or_scatter_inspector');
    }else if(typ==='scatter_mean'){
      await change('cs.lineWidth',3);await change('cs.errorBars','sem');await change('cs.jitterMode','random');
      check(await ev("roles('mean-line').every(e=>+e.getAttribute('stroke-width')===3)"),'mean lines');
      check((await exported(colId)).includes('data-role="mean-line"'),'mean export');
    }else{
      check(await ev(`roles('bar')[0].getAttribute('fill')==='#FFFFFF'&&roles('bar')[0].getAttribute('stroke')==='#172033'&&roles('point').length===${typ==='bar_only'?0:16}`),typ+' white control and points');
    }
  }
  await tab('overview');await change('s.controlWhiteBar',false);
  check(await ev("roles('bar')[0].getAttribute('fill')!=='#FFFFFF'"),'control off');
  await change('s.controlWhiteBar',true);await shot('06_bar_regression_check');
  await open(countId);await inspect('contingency_bar');await tab('overview');await change('s.stackedPercent',false);
  check(await ev("roles('bar').length===4&&!!roles('test-summary').length"),'unstack counts');
  await switchTo('grouped_bar_scatter');await inspect('grouped_bar_scatter','counts');
  await open(aggId);await inspect('scatter_mean','summary');
  for(const typ of ['bar_only','bar_scatter']){
    await switchTo(typ);await inspect(typ,'summary');
  }
  check(!bridgeErrors.length&&!cdp.exceptions.length,'no bridge or script errors',JSON.stringify(bridgeErrors));
  return {pass:true,types:seen.size,panes,checks};
}

// Use the same SVG submitted to the native PDF port, with Edge's headless
// print engine standing in for WKWebView. Save through the real export RPC.
async function verifyExports({cdp,ev,wait,check,rootDir,svg,color="#DF627B"}){
  await ev(`(async()=>{
    const bridge=window.webkit.messageHandlers.labarchive,post=bridge.postMessage;
    window.chartAssets={};
    bridge.postMessage=m=>{
      if(m.method==='host.exportPdfFromSvg'){chartAssets.request=m;return;}
      if(m.method==='export.save_asset')chartAssets[m.params.format]=m.params.svg;
      post(m);
    };
    await h.prism.runExportAction('exportPng');
    window.pdfDone=h.prism.runExportAction('exportPdf');
  })()`);
  await wait('!!chartAssets.request');
  const src=await ev('chartAssets.request.params.svg');
  check(src===svg,'identical backend and PDF source');
  check(src===await ev('chartAssets.png')&&src.includes(color),'same paper SVG to PNG and PDF');
  if(color==='#DF627B')check(src.includes('stroke-dasharray="5,3"')&&src.includes('stroke-width="3.6"'),'dash and width');
  const [red,green,blue]=[1,3,5].map(i=>parseInt(color.slice(i,i+2),16));
  await ev(`(()=>{
    const out=document.createElement('div');out.id='chart-print';
    out.innerHTML='<style>@media screen{#chart-print{display:none}} @media print{body>*:not(#chart-print){display:none!important}body,html{display:block!important;background:white!important}#chart-print svg{width:900px;height:auto;print-color-adjust:exact}}</style>'+chartAssets.request.params.svg;
    document.body.append(out);
  })()`);
  const {data}=await cdp.send('Page.printToPDF',{paperWidth:10,paperHeight:8,printBackground:true,marginTop:0,marginLeft:0,marginRight:0,marginBottom:0});
  await ev(`(async()=>{q('#chart-print').remove();window.__labReply(chartAssets.request.id,{ok:true,result:{pdfBase64:${JSON.stringify(data)}}});await pdfDone;})()`);
  check(await ev('chartAssets.pdf===chartAssets.png'),'identical saved SVG source');
  const dir=path.join(rootDir,'exports');
  const find=ext=>path.join(dir,fs.readdirSync(dir).find(f=>f.endsWith(ext)));
  const pdf=find('.pdf'),png=find('.png'),raster=path.join(rootDir,'proof.png');
  const pdfSource=fs.readFileSync(pdf).toString('latin1');
  check(pdfSource.startsWith('%PDF-')&&!/\/Subtype\s*\/Image/.test(pdfSource),'vector PDF without image fallback');
  const width=fs.readFileSync(png).readUInt32BE(16);
  check(width>=1000,'high resolution PNG width '+width);
  execFileSync('/usr/bin/sips' ,['-s','format','png',pdf,'--out',raster],{stdio:'pipe'});
  for(const file of [png,raster]){
    const count=await ev(`(async()=>{
      const im=new Image();im.src='data:image/png;base64,${fs.readFileSync(file).toString('base64')}';await im.decode();
      const c=document.createElement('canvas');c.width=im.width;c.height=im.height;
      const ctx=c.getContext('2d');ctx.drawImage(im,0,0);const bytes=ctx.getImageData(0,0,c.width,c.height).data;
      let n=0;for(let i=0;i<bytes.length;i+=4)if(Math.abs(bytes[i]-${red})<18&&Math.abs(bytes[i+1]-${green})<18&&Math.abs(bytes[i+2]-${blue})<18)n++;
      return n;
    })()`);
    check(count>80,(file===png?'PNG':'PDF')+' '+color+' pixels '+count);
  }
}
module.exports={verifyExports};
if(require.main===module)runEdgeVerify(process.argv[2],verify)
  .then(r=>process.stdout.write(JSON.stringify(r)+'\n',()=>process.exit(0)))
  .catch(e=>{console.error(e);process.exit(1);});
