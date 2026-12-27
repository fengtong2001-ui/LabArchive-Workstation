'use strict';
process.env.LABARCHIVE_SESSION_REQUIRED='1';
const {runEdgeVerify}=require('./edge_headless_verify');
const fs=require('fs'), path=require('path'), {execFileSync}=require('child_process');
async function verify({cdp,created,callBridge,sleep,checks,assertCheck:check,saveShot,rootDir}){
  const ev=s=>cdp.eval(s);
  const rpc=async(m,p={})=>{
    const scope=await ev('({projectId:s.project.projectId,projectSessionId:s.project.projectSessionId})');
    const x=await callBridge(m,{...scope,...p});if(!x.ok)throw Error(m+' '+JSON.stringify(x.error));return x.result};
  const wait=async expr=>{
    for(let i=0;i<180;i++){if(await ev(expr))return;await sleep(35);}
    throw Error(expr+' '+await ev("document.body.innerText.slice(-500)"));
  };
  const screenshot=async name=>{
    if(!process.env.EDGE_SHOT_DIR)return;
    await wait("!q('#toasts .toast')");
    await sleep(180);await saveShot(name+'.png')};
  const click=async sel=>{await wait('!!q('+JSON.stringify(sel)+')');await ev('q('+JSON.stringify(sel)+').click()')};
  const open=async(type,id)=>{
    const w=await rpc('prism.workspace');
    await ev(`(async()=>{s.scene='data';await h.prism.openTarget('${type}','${id}',${JSON.stringify(w)});h.render()})()`);
  };
  await cdp.send('Emulation.setDeviceMetricsOverride',{width:1560,height:1050,deviceScaleFactor:2,mobile:false});
  await ev(`(async()=>{window.h=__edgeHook;await h.startup.catch(()=>{});h.acceptProject(${JSON.stringify(created.result)});
    window.s=h.state;window.q=t=>document.querySelector(t);window.all=t=>[...document.querySelectorAll(t)];
    h.setTheme('light',false);s.scene='wb';s.quant.mode='if_ihc';await h.openImage('images/align.png','gray');h.render();
    s.roi={x:135,y:113,width:137,height:115};await h.refreshThresholdMask({force:true});
    window.bridge=webkit.messageHandlers.labarchive;window.post=bridge.postMessage.bind(bridge);
    bridge.postMessage=m=>{
      if(window.fail===m.method){window.fail=null;queueMicrotask(()=>__labReply(m.id,{ok:false,error:{message:'模拟写入失败'}}));return}
      if(window.hold===m.method){window.hold=null;window.held=m;return}
      post(m)
    };
  })()`);
  check(await ev('Math.abs(s.quant.thresholdMask.positiveAreaPct-84.7667407)<1e-5'),'IF original');
  await ev(`hold='image.threshold_mask';window.before=h.refreshThresholdMask({force:true});void 0`);
  await ev('h.rotateImage(12)');
  await ev('post(held);before');
  const pct=await ev('s.quant.thresholdMask.positiveAreaPct');
  check(Math.abs(pct-45.60815153)<1e-6 && await ev('!s.roi&&!s.quant.roiUndoStack.length&&!s.transwellMarkers.length'),'P0-05 rotation invalidates old geometry');
  await ev("h.action('quant-measure')");
  check(await ev(`Math.abs(s.lastMeasurement.positiveAreaPct-${pct})<1e-9 && q('#w1-live-card').innerText.includes('45.61')`),'IF saved equals live');
  await screenshot('01_if_ihc_rotated_mask_sync');
  await ev("fail='image.threshold_mask';h.refreshThresholdMask({force:true})");
  check(await ev(`!s.quant.thresholdMask && q('[data-action="quant-measure"]').disabled`),'failed mask locked');
  await ev(`hold='image.threshold_mask';window.pending=h.refreshThresholdMask({force:true});void 0`);
  check(await ev("q('#w1-live-card').innerText.includes('重算')"),'pending visible');
  await ev('post(held);pending');
  await ev(`(async()=>{s.quant.mode='transwell';s.quant.transwellSubMode='stain_area';h.render();await h.rotateImage(8)})()`);
  check(await ev("s.quant.maskStatus==='ready' && !!s.quant.transwellStainResult?.maskDataURL && !s.quant.thresholdMask"),'P0-05 HSB refresh');
  await ev(`(async()=>{s.quant.mode='wound';s.quant.woundMethod='threshold';h.render();await h.rotateImage(3)})()`);
  check(await ev("s.quant.maskStatus==='ready' && !!s.quant.thresholdMask && !s.quant.transwellStainResult"),'P0-05 wound refresh');
  await ev(`(async()=>{s.quant.mode='wound';s.quant.woundMethod='threshold';s.quant.tool='rect';s.quant.rotationDeg=0;
    await h.openImage('images/align.png','gray');s.roi={x:135,y:113,width:137,height:115};h.render()})()`);
  await click('[data-quant-tool="polygon"]');
  check(await ev('!s.roi&&!s.quant.points.length'),'rectangle cleared');
  await wait("q('#wb-image')?.naturalWidth>0");
  for(const [x,y] of [[135,113],[407,113],[135,318],[135,113]]){
    await ev(`(()=>{const b=q('#wb-image').getBoundingClientRect();
      q('#image-frame').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:b.left+(${x}+.5)*b.width/800,clientY:b.top+(${y}+.5)*b.height/600}))})()`);
    await sleep(65);
  }
  const p=await ev('h.quantParams()');
  check(p.polygonClosed && !p.width && !!await ev("q('.roi-polygon')"),'polygon only',JSON.stringify(p));
  await ev("h.action('quant-measure')");
  check(await ev("s.lastMeasurement.roiId===s.quant.polygonRoiId && !!s.quant.polygonRoiId"),'ImageJ contour and record ID');
  check(await ev('s.lastMeasurement.areaPx===27880'),'P0-02 ImageJ triangle',JSON.stringify(p));
  await click('[data-quant-tool="rect"]');
  check(await ev('!s.quant.points.length&&!h.quantParams().points'),'reverse switch');
  await ev("h.action('roi-undo')");
  check(await ev('h.quantParams().polygonClosed&&!s.roi'),'undo tool switch');
  const {table:{tableId}}=await rpc('prism.table.create',{kind:'column',name:'样本响应',groups:[{name:'A'},{name:'B'}]});
  const {table:t}=await rpc('prism.table.paste',{tableId,text:'1\t2\n2\t5\n3\t6\n4\t7',mode:'replace',hasHeaderRow:false});
  const {analysis:{analysisId}}=await rpc('prism.analysis.run',{tableId,test:'ttest_welch'});
  let graphId;
  for(const [chartType,mode,needle] of [['scatter_mean','sd','2.50 ± 1.29'],['scatter_mean','sem','2.50 ± 0.65'],
    ['scatter_mean','none','无误差线'],['scatter_mean','ci95','95% CI'],['scatter_mean','mixed','Mean ± SEM'],
    ['violin','sd','高斯核密度'],['box_whisker','sd','须线为最小至最大值']]){
    const plotStyles=Object.fromEntries(t.columns.map((c,i)=>[chartType+'/'+c[2],{errorBars:mode==='mixed'?(i?'sd':'sem'):mode}]));
    const g=await rpc('prism.graph.render',{tableId,analysisId,style:{chartType,plotStyles,yAxis:{mode:'manual',min:0,max:10,step:2},title:chartType==='box_whisker'?'组间分布':'样本响应'}});
    graphId=g.graph.graphId;
    const rep=(await rpc('reports.methods_text',{analysisId,graphId})).zh;
    check(rep.legend.includes(needle) && (mode==='mixed'?rep.legend.includes('Mean ± SD'):mode==='sd'&&chartType==='scatter_mean'||!rep.legend.includes('Mean ± SD')),'P1-01 '+chartType+' '+mode,rep.legend);
    if(mode==='sem'||chartType==='box_whisker'){
      await open('graph',graphId);
      const box=chartType==='box_whisker';
      check(await ev(box?`all('[data-role="box"]').length===2`:`q('[data-role="error-bars"]').children.length>0`),'drawn '+chartType);
      await screenshot(box?'02c_box':'02b_sem');
      await click('#p-view-trigger');await click('[data-pcmd="methodsOpen"]');
      await click('[data-pcmd="methodsLang"][data-arg="zh"]');
      await wait("q('#p-legend-text')?.innerText.includes("+JSON.stringify(needle)+")");
      await screenshot(box?'02d_box_legend':'02_prism_legend_sem_box_sync');
      await ev("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");await sleep(90);
    }
  }
  const settings=JSON.parse(execFileSync('/usr/bin/python3',['-B',path.join(__dirname,'v085_wave1_checks.py'),rootDir]));
  const setPlate=async(name)=>{
    await rpc('data.import_files',{paths:[path.join(rootDir,name+'.xlsx')],addToCck8:true});
    await ev("s.scene='cck8';h.cck8.load()");
  };
  await setPlate('plate');
  await ev('h.cck8.patch('+JSON.stringify(settings)+')');
  check(await ev("h.cck8.getState().computed.ic50Fits.length===2&&all('[data-cck8-drug]').length===12"),'P1-04 groups');
  await screenshot('03a_plate');
  await ev(`hold='cck8.update';window.sentPatch=h.cck8.patch({sharedWells:{...h.cck8.getState().session.sharedWells,H12:'blank'}});window.drained=false;window.testFlush60=__flushBeforeProjectSwitch().then(r=>{window.dr=r;drained=r.ok});void 0`);
  await sleep(90);
  check(!await ev('drained')&&await ev("held.method==='cck8.update'"),'wait in-flight plate');
  await ev('post(held);window.testFlush60');
  check(await ev('drained')&&JSON.parse(fs.readFileSync(path.join(rootDir,'.labarchive_workstation/cck8_session.json'))).sharedWells.H12==='blank','plate durable',JSON.stringify(await ev('[window.dr,held.method,h.cck8.getState().session.sharedWells.H12,__rpcMethods.slice(-8)]')));
  await ev('h.cck8.undo()');
  await click('#btn-cck8-send-prism');
  await wait(`s.scene==='data' && all('[data-role="fit-summary"]').length===2`);
  check(await ev(`all('[data-role="xy-line"]').length>=2 && all('[data-role="fit-summary"]').every(el=>el.textContent.includes('R²'))`),'two fitted series');
  await screenshot('03_cck8_multi_drug_ic50');
  const priv=path.join(rootDir,'.labarchive_workstation'),ccFile=path.join(priv,'cck8_session.json');
  fs.writeFileSync(ccFile,'brokenJson');
  for(let pass=0;pass<2;pass++){
    await ev("s.scene='cck8';h.cck8.load()");
    check(await ev("document.body.innerText.includes('会话损坏')&&!q('[data-cck8-mode]')")&&fs.readFileSync(ccFile,'utf8')==='brokenJson','P1-08 corrupt lock '+pass);
    if(!pass)await click('[data-scene-go="hub"]');
  }
  await screenshot('04_cck8_corrupt_banner');
  await click('[data-cck8-recover]');await wait("!!q('[data-cck8-mode]')");
  check(await ev('!h.cck8.historyHint().undo'),'reset history');
  await setPlate('formula');
  check(await ev(`q('[data-cck8-blocking-warnings]')?.innerText.includes('A3') && q('#btn-cck8-send-prism').disabled`),'P1-05 formula guard');
  await screenshot('05_excel_formula_or_truncate_guard');
  await rpc('cck8.update',{resetAll:true});
  const {figure:{figureId}}=await rpc('prism.figure.create',{preset:'2x2',slots:[{row:1,col:1,graphId}]});
  const file=d=>path.join(d,'.labarchive_workstation/prism_workspace.json');
  const read=d=>JSON.parse(fs.readFileSync(file(d)));
  await open('table',tableId);
  const edited=await ev(`(()=>{const e=q('[data-pcell="1:0"]');e.focus();e.value='1.125';e.dispatchEvent(new Event('input',{bubbles:true}));return __flushBeforeProjectSwitch()})()`);
  check(edited.ok&&read(rootDir).tables.find(t=>t.tableId===tableId).layout.cells[t.columns[0][0]]['1'].value===1.125,'P0-03 active table cell');
  const unbound=await callBridge('prism.graph.update_style',{graphId,style:{title:'unbound'}});
  check(!unbound.ok && unbound.error.reason==='stale_project_session','strict host rejects missing lease');
  const B=rootDir+'-B';fs.cpSync(rootDir,B,{recursive:true});
  const graph=w=>w.graphs.find(g=>g.graphId===graphId),fig=w=>w.figures.find(f=>f.figureId===figureId);
  const b=read(B);graph(b).style.title='Independent B';fs.writeFileSync(file(B),JSON.stringify(b));
  const enter=async(k,v)=>ev(`(()=>{const e=q('[data-pfield="${k}"]');e.value='${v}';e.dispatchEvent(new Event('input',{bubbles:true}));return __flushBeforeProjectSwitch()})()`);
  const axes=async()=>{await open('graph',graphId);await click('[data-arg="axes"]');await wait(`!!q('[data-pfield="s.title"]')`)};
  await axes();
  await ev("fail='prism.graph.update_style'");
  check(!(await enter('s.title','Retry A')).ok&&await ev(`q('[data-pfield="s.title"]').value==='Retry A'`),'P0-03 failed save retains title');
  check((await ev('__flushBeforeProjectSwitch()')).ok&&graph(read(rootDir)).style.title==='Retry A','retry durable');
  for(const delay of [0,180,220,350]){
    await open('figure',figureId);
    check((await enter('f.title','Layout '+delay)).ok&&fig(read(rootDir)).title==='Layout '+delay,'figure '+delay);
    await axes();
    const old=await ev('({projectId:s.project.projectId,projectSessionId:s.project.projectSessionId})');
    await ev(`h.ensureNotebook().blots[0].strips[0].proteinName='Mock${delay}';h.nbScheduleSave()`);
    check((await enter('s.title','A-only '+delay)).ok,'flush '+delay);
    check(fs.readFileSync(path.join(priv,'state.json'),'utf8').includes('Mock'+delay),'WB draft durable '+delay);
    const res=await callBridge('project.open',{path:B});await sleep(delay);
    await ev(`__projectOpened(${JSON.stringify(res)})`);
    const late=await callBridge('prism.graph.update_style',{...old,projectId:res.result.projectId,graphId,style:{title:'late'}});
    check(!late.ok&&late.error.reason==='stale_project_session'&&graph(read(rootDir)).style.title==='A-only '+delay&&graph(read(B)).style.title==='Independent B','same graph ID isolated '+delay);
    const back=await callBridge('project.open',{path:rootDir});await ev(`__projectOpened(${JSON.stringify(back)})`);
  }
  await rpc('data.import_files',{files:[{name:'wide.csv',text:'Ctrl,Test\n'+'1,1.25\n2,2.25\n'.repeat(2000)+'1,0\n2,1\n'.repeat(500)}],addToCck8:true});
  await ev("s.scene='cck8';h.cck8.load()");
  await ev("h.cck8.patch({mode:'viability',metric:'viability_pct'})");
  check(await ev("Object.values(h.cck8.getState().computed.matrix['tab:Ctrl'])[0]?.n===5000"),'full data despite preview');
  const wide=await rpc('cck8.send_to_prism');
  const wideStats=wide.workspace.analyses.find(a=>a.analysisId===wide.analysisId);
  check(wideStats.groupSummaries.every(g=>g.n===5000)&&Math.abs(wideStats.values.pValue-1)<1e-12,'P0-01 packaged Welch');
  check(!cdp.exceptions.length,'no page exceptions',JSON.stringify(cdp.exceptions).slice(0,500));
  return {pass:true,checks,pct};
}
runEdgeVerify(process.argv[2],verify).then(r=>process.stdout.write(JSON.stringify(r)+'\n',()=>process.exit(0))).catch(e=>{console.error(e);process.exit(1)});
