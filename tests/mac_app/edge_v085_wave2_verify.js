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
  const metrics={};
  const size=(width,height)=>cdp.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:2,mobile:false});
  const project=async (method,params)=>{
    const res=await callBridge(method,params);
    if(!res.ok)throw Error(JSON.stringify(res.error));
    await ev(`__projectOpened(${JSON.stringify(res)})`);
    return res.result.projectPath;
  };
  const fresh=()=>project('project.create_demo',{parent:fs.mkdtempSync(path.join(path.dirname(rootDir),'wave2-'))});
  const reopen=async dir=>{await rpc('project.flush');await project('project.open',{path:dir})};
  const triple=r=>[r.tableId,r.analysisId,r.graphId].join('/');
  await size(1180,780);
  await ev(`(async()=>{window.h=__edgeHook;await h.startup.catch(()=>{});h.acceptProject(${JSON.stringify(created.result)});
    window.s=h.state;window.q=t=>document.querySelector(t);h.setTheme('dark',false);s.scene='wb';
    window.view=()=>{const v=q('#canvas-viewport'),b=q('#wb-image').getBoundingClientRect();
      return [v.scrollLeft,v.scrollTop,b.left,b.top,b.width,b.height,s.quant.zoomScale,s.quant.rotationDeg]};
    window.pixel=(x,y)=>{const b=q('#wb-image').getBoundingClientRect();return [Math.floor((x-b.left)*s.image.previewWidth/b.width),Math.floor((y-b.top)*s.image.previewHeight/b.height)]}
  })()`);
  const wheel=(x,y,deltaX,deltaY)=>cdp.send('Input.dispatchMouseEvent',{type:'mouseWheel',x,y,deltaX,deltaY});
  for(const mode of ['wound','transwell','if_ihc']){
    await ev(`(async()=>{s.quant.mode='${mode}';s.quant.tool='rect';s.quant.woundMethod='threshold';s.quant.transwellSubMode='count';
      await h.openImage('images/edge_wb.png','gray');await h.openImage('images/align.png','gray');
      await h.rotateImage(.5);for(let i=0;i<3;i++)await h.action('zoom-in')})()`);
    await wait("q('#wb-image')?.naturalWidth>0");
    check(await ev('view()[1]===0&&view()[7]===.5&&Math.abs(view()[6]/s.quant.fitScale-1.953125)<.0001'),mode+' new file reset, zoom ×3');
    const [x,y]=await ev("(()=>{const b=q('#canvas-viewport').getBoundingClientRect();return [Math.round(b.left+165),Math.round(b.top+145)]})()");
    await wheel(x,y,45,145);await wait("view()[1]===145");
    const before=await ev("view()");
    check(before[0]===45,mode+' wheel X');
    const stable=async label=>{
      await sleep(85);
      const after=await ev("view()");
      check(JSON.stringify(before)===JSON.stringify(after),mode+' '+label,JSON.stringify({before,after}));
    };
    await ev("window.originalFrame=q('#image-frame');void 0");
    const [rx,ry]=await ev(`pixel(${x},${y})`);
    const extent=await ev(`(()=>{const b=q('#wb-image').getBoundingClientRect();
      return [Math.ceil((${x+120}-b.left)*s.image.previewWidth/b.width),Math.ceil((${y+90}-b.top)*s.image.previewHeight/b.height)]})()`);
    await cdp.drag(x,y,x+120,y+90);
    await wait('!!s.roi');
    if(mode!=='transwell')await wait("s.quant.maskStatus==='ready'&&!!s.quant.thresholdMask");
    await stable('rect async');
    const r=await ev('s.roi');
    check(r.x===rx&&r.y===ry&&r.width===extent[0]-rx&&r.height===extent[1]-ry,mode+' ImageJ ROI',JSON.stringify(r));
    check(await ev("originalFrame===q('#image-frame')"),mode+' local ROI');
    check(await ev("!q('#btn-roi-undo').disabled&&!q('#btn-roi-reset').disabled"),mode+' ROI actions');
    metrics[mode]={before:before.slice(0,2),after:(await ev('view()')).slice(0,2),roi:r};
    if(mode==='if_ihc'){
      await screenshot('04_nonwb_scroll_preserved_dark');
      const live=await ev('s.quant.thresholdMask.positiveAreaPct');
      await ev("h.action('quant-measure')");
      check(await ev(`Math.abs(s.lastMeasurement.positiveAreaPct-${live})<1e-8`),'IF mask and record');
      await stable('measure');
    }
    if(mode==='wound'){
      await click('[data-quant-tool="polygon"]');
      await stable('polygon tool');
      const actual=[];
      for(const [u,v] of [[x,y],[x+125,y],[x,y+90],[x,y]]){
        actual.push(await ev(`pixel(${u},${v})`));
        await cdp.clickAt(u,v);await stable('polygon point');
      }
      await wait('s.quant.polygonClosed');
      check(JSON.stringify(await ev('s.quant.points.map(p=>[p.x,p.y])'))===JSON.stringify(actual.slice(0,3)),'polygon pixel match');
    }
    if(mode==='transwell'){
      for(const action of ['add','del']){
        await click('[data-quant-tool="'+action+'-point"]');
        for(let i=0;i<2;i++){
          const u=x+25+40*i,v=y+44,[px,py]=await ev(`pixel(${u},${v})`);
          await cdp.clickAt(u,v);await wait('s.transwellMarkers.length==='+ (action==='add'?i+1:1-i));
          check(await ev(`s.transwellMarkers.some(p=>p.x===${px}&&p.y===${py})===${action==='add'}`),'manual '+action+' pixel '+i);
          await stable(action+' point');
        }
      }
    }
    await click('[data-quant-tool="scale-line"]');
    await stable('scale tool');
    const [ax,ay]=await ev(`pixel(${x+15},${y+130})`),[bx,by]=await ev(`pixel(${x+155},${y+130})`);
    await cdp.drag(x+15,y+130,x+155,y+130);
    await wait("document.activeElement?.id==='scale-known-length'");
    await stable('scale focus');
    const sl=await ev("s.quant.scaleLine");
    check(sl.x1===ax&&sl.x2===bx&&sl.y1===ay&&sl.y2===by,mode+' scale pixels');
    await click('[data-action="scale-line-cancel"]');await ev('h.render()');await stable('full redraw');
  }
  await size(1560,1050);
  await ev("h.setTheme('light',false)");
  const cck=await fresh();
  const book=path.join(cck,'trial.xlsx');
  execFileSync('/usr/bin/python3',['-B',path.join(__dirname,'v085_wave2_checks.py'),book]);
  const bytes=fs.readFileSync(book).toString('base64');
  for(const name of ['trial.xlsx','trial.xlsx','copy.xlsx']){
    const result=await rpc('data.import_files',{files:[{name,contentBase64:bytes}],addToCck8:true});
    check(result.cck8.session.sources.length===1,'06 '+name);
  }
  await ev("s.scene='cck8';h.cck8.load()");
  await ev("h.cck8.patch({mode:'viability',metric:'viability_pct'})");
  await wait("!!q('#cck8-send-policy')");
  await ev("h.cck8.sendToPrism()");
  const first=await rpc('prism.workspace');
  await ev("s.scene='cck8';h.cck8.load()");
  await ev("h.cck8.sendToPrism()");
  await wait("q('[data-source-note]')?.innerText.includes('原位更新')");
  const second=await rpc('prism.workspace');
  check(['tables','graphs','analyses'].every((key,i)=>second[key].length===1&&first[key][0][['tableId','graphId','analysisId'][i]]===second[key][0][['tableId','graphId','analysisId'][i]]),'06 retained IDs');
  check(await ev("q('[data-source-note]').innerText.includes('跳过 2 次重复')"),'dedup visible');
  await screenshot('02_cck8_excel_dedup_in_place');
  const csv={name:'series.csv',text:'Ctrl,Test\n1,2\n2,6\n3,5\n'};
  const separate=async()=> (await rpc('table.import_spreadsheets',{files:[csv],strategy:'separate'})).tables[0];
  const orig=await separate();await reopen(cck);
  check(triple(orig)===triple(await separate()),'06 CSV reopen');
  const graphDir=await fresh();
  const {table:{tableId}}=await rpc('prism.table.create',{kind:'column',name:'体外活力实验'.repeat(9)});
  await rpc('prism.table.paste',{tableId,text:'1\t2\n2\t5\n3\t6\n4\t8',mode:'replace',hasHeaderRow:false});
  const {analysis:{analysisId}}=await rpc('prism.analysis.run',{tableId,test:'ttest_welch'});
  const auto=(await rpc('prism.graph.render',{tableId,analysisId})).graph;
  for(const [chartType,label] of [['box_whisker','箱线图'],['violin','小提琴图'],['scatter_mean','均值散点图'],['before_after','配对图']]){
    const {graph}=await rpc('prism.graph.update_style',{graphId:auto.graphId,style:{chartType}});
    check(graph.name.includes(label)&&graph.name.length<30&&graph.style.title===graph.name,'09 '+chartType);
  }
  await rpc('prism.graph.update_style',{graphId:auto.graphId,style:{chartType:'box_whisker'}});
  await rpc('prism.table.structure',{tableId,op:'rename_table',payload:{name:'活力比较'}});
  await rpc('prism.analysis.run',{analysisId,action:'rename',name:'mine'});
  await rpc('prism.analysis.run',{analysisId,tableId,test:'ttest_paired'});
  const {graph:{graphId}}=await rpc('prism.graph.render',{tableId,analysisId});
  await rpc('prism.graph.update_style',{graphId,action:'rename',name:'Manual-Graph'});
  await open('graph',graphId);
  const title='.prism-paper-canvas svg [data-role="chart-title"]';
  await wait(`!!q('${title}')`);
  const [u,v]=await ev(`(()=>{const b=q('${title}').getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/2]})()`);
  await cdp.mouse('mousePressed',u,v,'left',1,2);await cdp.mouse('mouseReleased',u,v,'left',0,2);
  await wait("!!q('#p-canvas-edit')");
  await ev(`(()=>{const input=q('#p-canvas-edit');input.value='NewTitle';input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))})()`);
  await wait(`q('${title}')?.textContent==='NewTitle'`);
  await reopen(graphDir);await open('graph',graphId);
  for(const label of ['Manual-Graph','NewTitle','活力比较 · 箱线图','mine'])
    check(await ev(`document.body.innerText.includes('${label}')`),'09 persisted '+label);
  await screenshot('01_sidebar_auto_and_manual_names');
  const wound=await fresh();
  fs.copyFileSync(path.join(rootDir,'images/align.png'),path.join(wound,'images/scratch.png'));
  await rpc('image.open',{path:'images/scratch.png'});
  const send=()=>rpc('image.send_to_prism',{mode:'wound'});
  let original;
  for(const time of [0,24,48]){
    for(const group of ['A','B']){
      for(const i of time===48?[2,0,1]:[0,1,2]){
        if(time===48&&group==='B'&&i===1)continue;
        const width=time?(time===24?80:60)-5*i-(group==='B'?10:0):100;
        await rpc('image.measure',{mode:'wound',group,sample:'S'+i,timepoint:time+'h',woundMethod:'polygon',polygonClosed:true,
          points:[[10,10],[10+width,10],[10+width,110],[10,110]]});
      }
    }
    if(time===24)original=await send();
  }
  const records=await rpc('grid.view',{role:'wb'});
  await ev(`s.wbGrid=${JSON.stringify(records)};s.scene='wb';s.quant.mode='wound';h.render()`);
  for(const choice of ['cancel','extend']){
    await ev('window.sendPending=h.sendNonWbToPrism();void 0');
    await wait("q('#wound-migration')?.open");
    check(await ev("q('#wound-migration').innerText.includes('旧 P 值清空')"),'migration preview '+choice);
    await click('#wound-migration button[value="'+choice+'"]');
    await ev('sendPending');
    const preview=await rpc('prism.workspace');
    check(preview.tables.length===1&&preview.tables[0].kind===(choice==='cancel'?'column':'grouped'),'migration decision '+choice);
  }
  for(let i=0;i<2;i++){
    if(i)await reopen(wound);
    const result=await send(),t=result.workspace.tables[0];
    check(triple(original)===triple(result)&&result.workspace.tables.length===1,'07 linked '+i);
    const values=t.columns.map(c=>t.layout.cells[c[0]]['2']?.value??null);
    check(JSON.stringify(values)==='[40,45,50,50,null,60]','07 stable samples '+i);
    check(result.workspace.analyses[0].status==='stale'&&!result.workspace.analyses[0].values.pValue,'07 no old P '+i);
    metrics.aligned=values;
  }
  await open('table',original.tableId);
  check(await ev("q('[data-source-note]')?.innerText.includes('原列式表')&&q('.prism-grid').innerText.includes('48h')"),'migration details');
  await screenshot('03_wound_timepoint_sample_align');
  await open('graph',original.graphId);
  check(await ev("!!q('.prism-paper-canvas svg')&&q('[data-source-note]')?.innerText.includes('重复测量')"),'linked figure guidance');
  await screenshot('03b_wound_linked_graph');
  check(!cdp.exceptions.length,'no page exceptions',JSON.stringify(cdp.exceptions).slice(0,450));
  return {pass:true,checks,metrics};
}
runEdgeVerify(process.argv[2],verify).then(r=>process.stdout.write(JSON.stringify(r)+'\n',()=>process.exit(0))).catch(e=>{console.error(e);process.exit(1)});
