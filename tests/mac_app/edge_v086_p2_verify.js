'use strict';
const {verifyExports}=require('./edge_v085_charts_verify');
const {runEdgeVerify}=require('./edge_headless_verify');
async function verify(part,{cdp,created,callBridge,sleep,checks,assertCheck:check,saveShot,rootDir}){
 const ev=s=>cdp.eval(s),m={};
 await cdp.send('Emulation.setDeviceMetricsOverride',{width:1180,height:780,deviceScaleFactor:2,mobile:false});
 await ev(`(async()=>{window.h=__edgeHook;await h.startup.catch(()=>{});h.acceptProject(${JSON.stringify(created.result)});
 window.s=h.state;window.q=t=>document.querySelector(t);window.all=t=>[...document.querySelectorAll(t)];h.setTheme('dark',false);s.scene='data';
 window.frame=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(performance.now()))));
 window.mid=e=>{let b=e.getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/2]};
 window.dataInfo=()=>{const el=q('#p-scroll');return {cells:all('[data-pcell]').length,nodes:all('.prism-grid *').length,height:el.scrollHeight,top:el.scrollTop,first:q('[data-pcell]').dataset.pcell,last:all('[data-pcell]').at(-1).dataset.pcell}};
 })()`);
 const rpc=async(method,p={})=>{let r=await callBridge('prism.'+method,{projectId:created.result.projectId,projectSessionId:created.result.projectSessionId,...p});if(!r.ok)throw Error(method+JSON.stringify(r.error));return r.result};
 const table=async(kind,text,opts={})=>{let {table:{tableId}}=await rpc('table.create',{kind,...opts});return (await rpc('table.paste',{tableId,mode:'replace',hasHeaderRow:false,text})).table.tableId};
 const graph=async(tableId,chartType,style={},analysisId=null)=>(await rpc('graph.render',{tableId,style:{chartType,...style},analysisId})).graph.graphId;
 const open=async(type,id)=>{await ev(`(async()=>{s.scene='data';await h.refreshActiveScene();await h.prism.openTarget('${type}','${id}');h.render();await frame()})()`);await sleep(100)};
 const pos=el=>ev('mid('+el+')'), click=async(el,b)=>cdp.clickAt(...await pos(el),b);
 const groups=[{name:'样本 A'},{name:'样本 B'}],col=await table('column','1\t7\n2\t9\n3\t8\n4\t10',{groups});
 const {analysis:{analysisId}}=await rpc('analysis.run',{tableId:col,test:'ttest_welch'});
 const bar=await graph(col,'bar_scatter',{barOrientation:'horizontal',plotHeight:282},analysisId);
 await open('graph',bar);
 m.bracket=await ev(`(()=>{let b=q('path[data-pair-key]').getBBox();return [b.width,b.height,all('[data-direct-handle="sig-single-bracket"]').length]})()`);
 const wait=async expr=>{
   for(let n=0;n<180;n++){if(await ev(expr))return;await sleep(30);}
   throw Error(expr+' '+await ev("document.body.innerText.slice(-280)")+' '+JSON.stringify(cdp.exceptions).slice(-450));
 };
 const key=async(key,modifiers=0)=>{
   const code=key.length===1?(key==='z'?'KeyZ':'Digit'+key):key;
   for(const type of ['keyDown','keyUp'])await cdp.send('Input.dispatchKeyEvent',{type,key,code,modifiers,
     windowsVirtualKeyCode:({ArrowRight:39,ArrowLeft:37,ArrowDown:40,ArrowUp:38,Enter:13,Tab:9,Escape:27,z:90})[key]||key.charCodeAt(0)});
 };
 const undo=()=>key('z',4),redo=()=>key('z',12);
 const shot=async name=>{
   if(!process.env.EDGE_SHOT_DIR)return;
   await wait("!q('.toast')");await sleep(150);await saveShot(name+'.png');
 };
 const press=async sel=>{await wait('!!q('+JSON.stringify(sel)+')');await ev('q('+JSON.stringify(sel)+').click()');await sleep(65)};
 const tab=name=>press('[data-pcmd="inspTab"][data-arg="'+name+'"]');
 const cmd=name=>press('[data-pcmd="'+name+'"]');
 if(part===1){
 const grip="q('[data-direct-handle=sig-single-bracket]')";
 const coord=async()=>ev(`(()=>{const p=q('path[data-pair-key]'),b=p.getBoundingClientRect();return [b.x,b.y,+p.dataset.sigDy]})()`);
 check(JSON.stringify(m.bracket)==='[6,141,1]','01 horizontal handle');
 const [hx,hy]=await pos(grip),start=await coord();
 await cdp.mouse('mousePressed',hx,hy);await cdp.mouse('mouseMoved',hx+14,hy+12);
 const live=await coord();await cdp.mouse('mouseReleased',hx+14,hy+12,'left',0);
 await wait("+q('path[data-pair-key]').dataset.sigDy>0");
 const end=await coord();m.drag={start,live,end};
 check(Math.abs(live[0]-end[0])<.6&&Math.abs(end[0]-start[0]-14)<.6&&live[1]===end[1]&&start[1]===end[1],'01 same x',JSON.stringify(m.drag));
 await undo();await wait("+q('path[data-pair-key]').dataset.sigDy===0");
 await redo();await wait("+q('path[data-pair-key]').dataset.sigDy==="+end[2]);
 check(true,'01 command undo redo');
 await click(grip,'right');await press('[data-psig-ctx=p]');await wait("q('text[data-pair-key]').textContent.includes('P')");
 await click(grip,'right');await press('[data-psig-ctx=hide]');await wait("!q('path[data-pair-key]')");
 await tab('sig');await press('.w2-sig-row input');await wait("!!q('path[data-pair-key]')");
 check(true,'01 right click P hide restore');
 await cdp.mouse('mouseMoved',...await pos(grip),'none',0,0);await shot('01_horiz_bracket_and_contingency');
 await cdp.drag(...await pos(grip),1178,hy);await sleep(150);
 check(await ev(`(()=>{const p=q('path[data-pair-key]'),b=p.ownerSVGElement.getBoundingClientRect();
    return +p.dataset.sigDy===+p.dataset.max&&q('text[data-pair-key]').getBoundingClientRect().right<=b.right})()`),'01 label stays on page');
 const tri=await table('column','1\t6\t12\n2\t7\t13\n3\t8\t14\n4\t9\t15',{groups:[...groups,{name:'样本 C'}]});
 const multi=(await rpc('analysis.run',{tableId:tri,test:'one_way_anova',params:{multipleComparison:'tukey'}})).analysis;
 const vert=await graph(tri,'bar_only',{showNs:true},multi.analysisId);
 await open('graph',vert);
 check(await ev("all('[data-direct-handle=sig-single-bracket]').length===3"),'01 three groups');
 const [vx,vy]=await pos(grip);await cdp.drag(vx,vy,vx+5,vy+13);
 await wait("all('path[data-pair-key]').filter(p=>+p.dataset.sigDy>0).length===1");
 check(true,'01 vertical drag');
 const cnt=await table('contingency','12\t5\n6\t13',{rowLabels:['观察一','观察二'],groups:[{name:'阳性'},{name:'阴性'}]});
 const count=await graph(cnt,'contingency_bar',{stackedPercent:true,barFillOpacity:1,legendOn:true,title:'观察结果构成'});
 await open('graph',count);
 const outcome='rect[data-outcome-id]';
 for(const percent of [true,false]){
   if(!percent){
     await rpc('graph.update_style',{graphId:count,style:{stackedPercent:false,stackedFrequency:true,seriesOverrides:{'group-0001':null}}});
     await open('graph',count);
   }
   const before=await ev(`all('${outcome}').map(b=>[b.dataset.groupId,b.dataset.outcomeId,+b.dataset.value,b.getAttribute('fill')])`);
   check(before.length===4&&before[0][0]==='row:1'&&before[0][1]==='group-0001'&&
     Math.abs(before[0][2]-(percent?1200/17:12))<1e-8,'02 input '+percent);
   await click(`q('${outcome}')`);await wait("q('#p-series-select')?.value==='group-0001'");
   check(await ev("q('[aria-selected=true][data-pcmd=inspTab]').dataset.arg==='series'&&q('[data-pcmd=seriesScope].is-active').dataset.arg==='single'"),'02 single result '+percent);
   const pick=await ev(`all('[data-pcmd=quickColor]').filter(el=>el.dataset.arg.startsWith('fill:')&&el.dataset.arg.endsWith('group-0001')).map(el=>el.title)`);
   const color=pick.find(c=>!['#FFFFFF','#000000','#DF627B',...before.map(v=>v[3])].includes(c));
   check(!!color,'02 available color '+JSON.stringify(pick));
   await press(`[data-pcmd=quickColor][data-arg="fill:${color}:group-0001"]`);
   await wait(`q('${outcome}').getAttribute('fill')==='${color}'`);
   const after=await ev(`all('${outcome}').map(b=>b.getAttribute('fill'))`);
   check(before.every((b,i)=>after[i]===(b[1]==='group-0001'?color:b[3])),'02 rows isolated '+percent);
   check(await ev(`!!q('[data-role=legend] [fill="${color}"]')&&all('.prism-direct-select-ring').length===2`),'02 legend selection');
   const {svg}=await rpc('graph.export_svg',{graphId:count,writeToProject:false});
   check(svg.includes(color),'02 paper '+percent);
   if(percent)await shot('02_contingency_outcome_select');
   await press('#p-export-trigger');
   await press('[data-pexport-dpi="600"]');
   await key('Escape');
   await ev("h.prism.runExportAction('exportSvg')");
   await ev('window.prevPost=window.webkit.messageHandlers.labarchive.postMessage;void 0');
   await verifyExports({cdp,ev,wait,check,rootDir,svg,color});
   await ev('window.webkit.messageHandlers.labarchive.postMessage=prevPost;void 0');
   const fs=require('fs'),path=require('path'),dir=path.join(rootDir,'exports');
   const list=fs.readdirSync(dir);
   check(list.some(s=>s.endsWith('.svg'))&&list.some(s=>s.endsWith('.png'))&&list.some(s=>s.endsWith('.pdf')),'all formats');
   for(const f of list){
      if(f.endsWith('.svg'))check(fs.readFileSync(path.join(dir,f),'utf8').includes(color),'SVG file color');
      if(f.endsWith('.png'))check(fs.readFileSync(path.join(dir,f)).readUInt32BE(16)===2008,'600 dpi');
   }
   // Keep the two synthetic export sets separate for the shared verifier.
   if(percent){fs.renameSync(dir,dir+'-percent');fs.mkdirSync(dir);}
 }
 const curve=await table('xy','1\t2\n2\t8\n3\t13');
 const line=await graph(curve,'xy_line_fit',{title:'剂量响应'});
 const {figure:{figureId}}=await rpc('figure.create',{preset:'2x2',slots:[{row:1,col:1,graphId:line},{row:1,col:2,graphId:count}]});
 await open('figure',figureId);
 const slot=i=>pos("all('.prism-fig-label')["+i+"]");
 const arranged=(...ids)=>wait(`JSON.stringify(all('.ps62-fig-slot select').map(s=>s.value))===${JSON.stringify(JSON.stringify(ids))}`);
 const a=await slot(0),b=await slot(1),history=await ev("h.prism.historyHint().undo");
 await cdp.mouse('mousePressed',...a);await cdp.mouse('mouseMoved',...b);
 check(await ev("q('.is-destination')?.dataset.panel==='1'&&!!q('.is-moving')"),'03 placeholder');
 await cdp.mouse('mouseReleased',...b,'left',0);await arranged(count,line,'','');
 check(await ev('h.prism.historyHint().undo')===history+1,'03 one undo');
 await shot('03_figure_drag_reorder');
 await undo();await arranged(line,count,'','');await redo();await arranged(count,line,'','');
 check(true,'03 undo redo');
 await ev("q('[data-panel]').focus()");await key('ArrowDown');await arranged('',line,count,'');
 await cdp.mouse('mousePressed',...b);await cdp.mouse('mouseMoved',...a);await key('Escape');await cdp.mouse('mouseReleased',...a,'left',0);
 await sleep(70);await arranged('',line,count,'');check(true,'03 keyboard empty and cancel');
 await press('[data-panel="0"] [data-pcmd=swap]');await arranged(line,'',count,'');
 check(true,'03 legacy swap');
 const xy=await table('xy','0.1\t1\n1\t8\n10\t14',{xColumn:{name:'浓度'},yColumns:[{name:'响应'}]});
 const log=await graph(xy,'xy_line_fit',{xAxis:{logScale:true},yAxis:{breakEnabled:true,breakFrom:3,breakTo:6},referenceLines:[0,-1,1,1e9,4].map((value,i)=>({axis:i===4?'y':'x',value}))});
 await open('graph',log);await tab('axes');await press('#p-refline-trigger');
 const pop='#p-ui-popover';
 m.refs=await ev(`all('${pop} [data-ref-reason]').map(e=>e.dataset.refReason)`);
 check(m.refs.join()==='log,log,drawn,range,break','04 filters '+m.refs);
 check(await ev("all('[data-role=ref-line]').map(e=>e.dataset.refIndex).join()==='2'"),'04 svg');
 check(await ev(`(()=>{const e=q('${pop}'),b=e.getBoundingClientRect();return b.left>=0&&b.right<=innerWidth&&b.bottom<=innerHeight&&e.scrollWidth<=e.clientWidth+1&&all('${pop} .p62-ref').every(x=>x.scrollWidth<=x.clientWidth+1)})()`),'04 fits');
 await shot('04_refline_filter_reason');
 await key('Escape');await ev("h.setTheme('light',false)");await press('#p-refline-trigger');
 check(await ev("q('#p-ui-popover').scrollWidth<=q('#p-ui-popover').clientWidth+1&&all('#p-ui-popover [data-ref-reason]').length===5"),'04 light fits');
 await press(pop+' [data-pcmd=locateRef][data-arg="1"]');
 check(await ev("document.getElementById('p-refDraft.value')?.value==='-1'"),'04 locate');
 await press(pop+' [data-pcmd=refLineDel][data-arg="1"]');await wait("all('.p4-refline-inline-list [data-ref-reason]').length===4");
 check(true,'04 remove');
 }
 if(part===2){
   await rpc('analysis.select_for_paper',{analysisId});
   await rpc('figure.create',{preset:'2x2',slots:[{row:1,col:1,graphId:bar}]});
   const orphan=await table('column','1\t2\n3\t4',{name:'临时测量'});
   await ev(`h.call('table.import_spreadsheets',{files:[{name:'events.csv',text:'A,B\\n1,2\\n2,4\\n3,7'}],saveAsNew:true,autoAnalyze:false,autoGraph:false})`);
   await open('table',orphan);await cmd('cleanup');
   await wait("!!q('.p62-clean')");
   check(await ev("q('.p62-tree').innerText.includes('拼版')&&q('.p62-tree').innerText.includes('论文绑定')&&q('.p62-tree').innerText.includes('独立快照')"),'06 tree');
   check(await ev(`all('[data-clean]:checked').length===1&&q('[data-clean]:checked').dataset.clean==='${orphan}'`),'06 default');
   await shot('05_batch_cleanup_dependency_tree');
   const change=async(field,v)=>ev(`(()=>{let e=document.getElementById('p-clean.${field}');e.value='${v}';e.dispatchEvent(new Event('change',{bubbles:true}))})()`);
   await change('source','spreadsheet');check(await ev("all('[data-clean]').length===1&&!q('[data-clean]').checked"),'06 source filter');
   await change('days','1');check(await ev("all('[data-clean]').length===1"),'06 time filter');
   await cmd('close');check((await rpc('workspace')).tables.length===3,'06 cancel');
   await cmd('cleanup');
   await rpc('table.structure',{tableId:orphan,op:'rename_table',payload:{name:'Changed'}});
   await cmd('cleanupApply');await wait("q('.prism-modal')?.innerText.includes('过期')");
   check((await rpc('workspace')).tables.length===3,'06 stale UI atomic');await cmd('close');
   await cmd('cleanup');await cmd('cleanupApply');await wait("!q('.p62-tree')");
   check((await rpc('workspace')).tables.length===2,'06 confirm');
   await undo();await wait(`!!q('[data-ptree-ctx="table:${orphan}"]')`);check(true,'06 undo');
   const wheel=(x,y,deltaY,deltaX=0)=>cdp.send('Input.dispatchMouseEvent',{type:'mouseWheel',x,y,deltaX,deltaY});
   for(const mode of ['wound','transwell','if_ihc']){
     await ev(`(async()=>{s.scene='wb';s.quant.mode='${mode}';s.quant.tool='rect';s.quant.woundMethod='threshold';s.quant.transwellSubMode='count';
       await h.openImage('images/edge_wb.png');await h.openImage('images/align.png');await h.rotateImage(.5);
       for(let i=0;i<3;i++)await h.action('zoom-in')})()`);
     await wait("q('#wb-image')?.naturalWidth>0");
     const [x,y]=await pos("q('#canvas-viewport')");
     await wheel(x,y,140,35);await wait("q('#canvas-viewport').scrollTop===140");
     const view=()=>ev("[q('#canvas-viewport').scrollLeft,q('#canvas-viewport').scrollTop,s.quant.rotationDeg,s.quant.zoomScale]");
     const initial=await view();
     await cdp.drag(x-85,y-55,x+75,y+60);await wait('!!s.roi');
     const {x:left,y:top}=await ev('s.roi');
     await key('ArrowRight');await wait('s.roi.x==='+ (left+1));await key('ArrowDown',8);await wait('s.roi.y==='+ (top+10));
     await press('#btn-roi-undo');await wait('s.roi.y==='+top);
     await press('#btn-roi-redo');await wait('s.roi.y==='+ (top+10));
     await press('#btn-roi-undo');await key('ArrowLeft');await wait('s.roi.x==='+left);
     check(await ev("q('#btn-roi-redo').disabled"),'05 '+mode+' redo invalidated');
     await ev("q('#quant-group').focus()");await key('ArrowLeft');await sleep(80);
     check(await ev('s.roi.x')===left,'05 '+mode+' input focus');
     await ev("document.activeElement.blur()");
     if(mode!=='transwell')await wait("s.quant.maskStatus==='ready'&&!!s.quant.thresholdMask");
     if(mode==='wound'){
       await press('[data-quant-tool=polygon]');
       for(const p of [[x,y],[x+94,y],[x,y+80],[x,y]]){await cdp.clickAt(...p);await sleep(95);}
       await wait('s.quant.polygonClosed');
       const first=await ev("s.quant.points[0].x");
       await key('ArrowRight',8);await wait('s.quant.points[0].x==='+ (first+10));
       await press('#btn-roi-undo');await wait('s.quant.points[0].x==='+first);
       await press('#btn-roi-redo');await wait('s.quant.points[0].x==='+ (first+10));
       check(await ev("s.quant.polygonClosed&&!!s.quant.polygonRoiId"),'05 polygon history with ImageJ');
     }
     if(mode==='transwell'){
       await press('[data-quant-tool=add-point]');await cdp.clickAt(x,y);await wait('s.transwellMarkers.length===1');
       const pt=await ev('s.transwellMarkers[0]');
       await key('ArrowLeft');await wait('s.transwellMarkers[0].x==='+ (pt.x-1));
       await key('ArrowDown',8);await wait('s.transwellMarkers[0].y==='+ (pt.y+10));
       await press('#btn-point-undo');await wait('s.transwellMarkers[0].y==='+pt.y);
       await press('#btn-point-redo');await wait('s.transwellMarkers[0].y==='+ (pt.y+10));
       await press('#btn-point-undo');await key('ArrowRight');await wait('s.transwellMarkers[0].x==='+pt.x);
       check(await ev("q('#btn-point-redo').disabled&&s.quant.transwellMeta.netCount===1"),'05 point branch');
       await press('[data-quant-tool=del-point]');await cdp.clickAt(x,y);await wait('!s.transwellMarkers.length');
       await press('#btn-point-undo');await wait('s.transwellMarkers.length===1');
       await press('#btn-point-redo');await wait('!s.transwellMarkers.length');
       check(true,'05 point delete history');
       await press('[data-quant-tool=rect]');await ev("h.action('quant-auto-count')");
       const n=await ev("__rpcMethods.filter(m=>m==='image.particles').length");
       await key('ArrowRight');await wait("s.lastMeasurement?.mode==='transwell'&&__rpcMethods.filter(m=>m==='image.particles').length>"+n);
       check(await ev("s.quant.transwellMeta.roiApplied && s.quant.transwellMeta.netCount===s.lastMeasurement.cellCount"),'05 ImageJ particle refresh');
       await press('#btn-tw-mode-stain');await wait("s.quant.maskStatus==='ready'");
       const prior=await ev("s.quant.maskKey");
       await key('ArrowRight');await sleep(100);await wait("s.quant.maskStatus==='ready'");
       check(prior!==await ev("s.quant.maskKey"),'05 HSB refreshed');

     }
     if(mode==='if_ihc'){
       await ev('s.roi.x=1;h.render()');
       await key('ArrowLeft',8);await wait('s.roi.x===0');
       const depth=await ev('s.quant.roiUndoStack.length');await key('ArrowLeft');await sleep(60);
       check(await ev('s.roi.x===0&&s.quant.roiUndoStack.length==='+depth),'05 clamp without extra undo');
     }
     check(JSON.stringify(initial)===JSON.stringify(await view()),'05 '+mode+' view preserved');
     check(await ev("!q('[data-action=nb-send]')&&!q('[data-action=quant-measure-batch]')"),'05 '+mode+' tools');
   }
   await ev(`(async()=>{await h.openImage('images/edge_wb.png');h.render()})()`);
   check(await ev("q('#btn-roi-undo').disabled&&q('#btn-roi-redo').disabled&&!s.transwellMarkers.length"),'05 cross image');
   // Delay real prepare replies only. Each authorization or discard still traverses JSONL.
   await ev(`(()=>{const reply=window.__labReply;
     window.__labReply=(id,r)=>{if(r.result?.pendingTicket&&window.hold){window.release=()=>reply(id,r);return;}reply(id,r)};
   })()`);
   const stages=[];
   const xyFit=await table('xy','1\t1\n2\t3\n3\t4');
   const originalFit=await rpc('analysis.run',{tableId:xyFit,test:'linear_regression'});
   for(const [method,p] of [['image.open',{path:'images/align.png'}],['image.measure',await ev('h.quantParams()')],
     ['prism.analysis.run',{analysisId:originalFit.analysis.analysisId,tableId:xyFit,test:'linear_regression'}],['table.import_spreadsheets',{files:[{name:'new.csv',text:'A,B\n'+'1,2\n2,4\n'.repeat(350)}]}]]){
     const version=(await rpc('workspace')).workspaceVersion;
     await ev(`window.hold=true;window.release=null;window.task=h.call('${method}',${JSON.stringify(p)}).then(()=>false,e=>e.message.includes('取消'));void 0`);
     await wait("!!window.release&&!!q('#local-operation')");
     stages.push(await ev("q('#local-operation span').innerText"));
     check(await ev(`h.call('${method}',{}).then(()=>false,e=>e.message.includes('重复'))`),'07 no duplicate '+method);
     await click("q('#local-operation button')");await ev('window.hold=false;release();void 0');
     check(await ev('task')&&!await ev("!!q('#local-operation')")&&(await rpc('workspace')).workspaceVersion===version,'07 cancel '+method);
   }
   m.stages=stages;
   await ev("window.hold=true;window.release=null;window.task=h.call('image.open',{path:'images/align.png'}).then(()=>false,()=>true);void 0");
   await wait("!!window.release");
   await ev("s.scene='data';window.hold=false;release();void 0");
   check(await ev("task"),'07 late result discarded on scene change');

   check(await ev(`h.call('prism.analysis.run',{analysisId:'${originalFit.analysis.analysisId}',tableId:'${xyFit}',test:'linear_regression'}).then(r=>r.analysis.status==='ok')`),'07 fit retry');
   check(await ev("h.call('table.import_spreadsheets',{files:[]}).then(()=>false,()=>!q('#local-operation'))"),'07 failure cleanup');
 }
 check(!cdp.exceptions.length,'no exceptions '+part,JSON.stringify(cdp.exceptions).slice(-450));
 if(part===3){
 const bench=async n=>{
 const data=Array.from({length:n},(_,i)=>[i+1,i+2,i+3,i+4].join('\t')).join('\n');
 const start=performance.now(),id=await table('column',data,{groups:['A','B','C','D'].map(name=>({name}))}),create=performance.now()-start;
 const refresh=()=>ev(`(async()=>{let t=performance.now();s.scene='data';await h.refreshActiveScene();await h.prism.openTarget('table','${id}');h.render();return (await frame())-t})()`);
 const first=await refresh(),again=await refresh(),info=await ev('dataInfo()');
 const scroll=[];for(const ratio of [.5,1,0])scroll.push(await ev(`(async()=>{let el=q('#p-scroll'),t=performance.now();el.scrollTop=(el.scrollHeight-el.clientHeight)*${ratio};let ms=(await frame())-t;return {ms,...dataInfo()}})()`));
 return {n,id,create,first,again,info,scroll}};

 const info=await bench(4000);
 m.table=info;
 check(info.info.height===136062&&info.scroll[1].last==='4000:3','07 height end');
 for(const sample of [info.info,...info.scroll])check(sample.cells<1500&&sample.nodes<3000&&sample.cells>=100,'07 DOM '+sample.cells+'/'+sample.nodes);
 const cell=(r,c=0)=>'document.getElementById("pc-'+r+':'+c+'")';
 const here=(r,c=0)=>wait(`document.activeElement?.dataset?.pcell==='${r}:${c}'`);
 const [wx,wy]=await pos("q('#p-scroll')");
 const wheel=async deltaY=>{await cdp.send('Input.dispatchMouseEvent',{type:'mouseWheel',x:wx,y:wy,deltaX:0,deltaY});await sleep(155)};
 await wheel(92000);await wait("q('#p-scroll').scrollTop>90000");
 const middle=await ev("dataInfo()");m.mid=middle;
 check(middle.cells<1500&&+middle.first.split(':')[0]>2600,'07 middle wheel');
 const corner=()=>ev(`(()=>{
   const wrap=q('#p-scroll'),header=q('#p-scroll thead th.is-select-all');
   const box=wrap.getBoundingClientRect(),rect=header.getBoundingClientRect();
   const x=box.left+wrap.clientLeft,y=box.top+wrap.clientTop;
   const at=(u,v)=>document.elementFromPoint(x+rect.width*u,y+rect.height*v);
   const center=at(.5,.5),style=getComputedStyle(header);
   return {theme:document.documentElement.dataset.theme,width:innerWidth,
     top:wrap.scrollTop,left:wrap.scrollLeft,maxX:wrap.scrollWidth-wrap.clientWidth,maxY:wrap.scrollHeight-wrap.clientHeight,
     dx:rect.left-x,dy:rect.top-y,position:style.position,background:style.backgroundColor,
     hit:center?.closest('td,th')?.className,row:center?.closest('td')?.dataset.prowSel,
     covered:[.1,.5,.9].every(u=>[.1,.5,.9].every(v=>at(u,v)?.closest('th')===header))};
 })()`);

 const pinned=c=>c.covered&&Math.abs(c.dx)<1&&Math.abs(c.dy)<1&&c.position==='sticky'&&c.background.startsWith('rgb(');
 m.corner=await corner();
 check(m.corner.top===92000&&pinned(m.corner),'07 sticky corner at 92000',JSON.stringify(m.corner));
 await shot('06_virtual_table_4000_dark');
 await wheel(120000);await wait(`!!${cell(4000)}`);check(await ev(cell(4000,3)+'.dataset.raw')==='4003','07 final value');
 await wheel(-200000);await wait(`!!${cell(1)}`);
 const xy=await pos(cell(3));
 await cdp.mouse('mousePressed',...xy);await cdp.mouse('mouseMoved',wx,wy);
 await wheel(3400);const [u,v]=await pos(cell(110,1));
 await cdp.mouse('mouseMoved',u,v);await cdp.mouse('mouseReleased',u,v,'left',0);
 await wait("q('#p-sel-stats')?.innerText.includes('216')");
 check(await ev("q('#p-sel-stats').innerText.includes('57')"),'07 3..110 x2 mean 57',await ev("q('#p-sel-stats').innerText"));
 await click(cell(110,1),'right');await press('#p-ctx-menu [data-pcmd=exclude]');
 await wait(`${cell(110,1)}?.closest('td').classList.contains('is-excluded')`);
 await click(cell(110,1),'right');await press('#p-ctx-menu [data-pcmd=exclude]');
 await wait(`!${cell(110,1)}?.closest('td').classList.contains('is-excluded')`);
 check(await ev("!q('#p-outlier-bar')"),'07 restore across windows');
 await wheel(-200000);await wait(`!!${cell(1)}`);
 const edit=await pos(cell(4));
 await cdp.clickAt(...edit);
 await cdp.mouse('mousePressed',...edit,'left',1,2);await cdp.mouse('mouseReleased',...edit,'left',0,2);
 await wait(`!${cell(4)}.readOnly`);
 await cdp.send('Input.insertText',{text:'7'});
 const draft=await ev(cell(4)+'.value');
 check(draft!=='4','07 double click edit');
 await wheel(65000);await here(4);
 check(await ev(cell(4)+'.value')===draft&&await ev('dataInfo().cells')<1500,'07 retained offscreen input');
 await key('Enter');await here(5);
 await wait(`${cell(4)}?.dataset.raw==='${draft}'`);
 await click(cell(6));await key('9');await wait(`${cell(6)}.value==='9'`);
 await key('Tab');await here(6,1);await wait(`${cell(6)}?.dataset.raw==='9'`);
 check(true,'07 typed edit');
 await key('Escape');await click(cell(7));
 for(let i=0;i<55;i++)await key('ArrowDown');await here(62);
 check(await ev("q('#p-scroll').scrollTop>1000"),'07 arrows');
 await click(cell(62,3));await key('Tab');await here(63);
 for(let i=0;i<38;i++)await key('Enter');await here(101);
 check(await ev("q('#p-scroll').scrollTop>2500"),'07 enter tab');
 await key('Escape');await click(cell(101,0));
 await ev(`(()=>{const data=new DataTransfer();data.setData('text/plain',Array.from({length:555},(_,i)=>String(50000+i)).join('\\n'));
    document.activeElement.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:data}));})()`);
 await wait("q('#p-sel-stats')?.innerText.includes('555')");
 check(await ev(`${cell(101)}.dataset.raw==='50000'`),'07 paste 555');
 await undo();await wait(`${cell(101)}?.dataset.raw==='101'`);
 check(true,'07 paste command undo');
 // Check the intersection after both axes have scrolled, including partial rows.
 m.narrowCorners=[];
 await cdp.send('Emulation.setDeviceMetricsOverride',{width:720,height:780,deviceScaleFactor:2,mobile:false});
 for(const theme of ['dark','light']){
   await ev(`h.setTheme('${theme}',false);h.render();frame()`);
   for(const y of [0,.5,1])for(const x of [0,.5,1]){
     await ev(`(()=>{const w=q('#p-scroll');w.scrollTo((w.scrollWidth-w.clientWidth)*${x},(w.scrollHeight-w.clientHeight)*${y});return frame()})()`);
     const c=await corner();
     m.narrowCorners.push(c);
     check(c.width===720&&c.theme===theme&&c.maxX>0&&c.maxY>0&&Math.abs(c.left-x*c.maxX)<1&&
       Math.abs(c.top-y*c.maxY)<1&&pinned(c),'07 sticky corner '+[theme,x,y].join('/'),JSON.stringify(c));
   }
 }
 await cdp.send('Emulation.setDeviceMetricsOverride',{width:1180,height:780,deviceScaleFactor:2,mobile:false});
 await ev("h.setTheme('dark',false);h.render();frame()");
 const long=await bench(6100);m.long=long;
 check(long.scroll[1].last==='6100:3'&&long.scroll.every(r=>r.cells<1500),'07 6100 end and DOM');
 const save=await callBridge('project.flush',{projectId:created.result.projectId,projectSessionId:created.result.projectSessionId});
 check(save.ok,'07 flush');
 const reopened=await callBridge('project.open',{path:rootDir});check(reopened.ok,'07 reopen');
 const ws=(await callBridge('prism.workspace',{projectId:reopened.result.projectId,projectSessionId:reopened.result.projectSessionId})).result;
 const t=ws.tables.find(t=>t.tableId===info.id),cells=t.layout.cells[t.columns[0][0]];
 check(+cells['4'].value===+draft&&cells['6'].value===9&&cells['655'].value===655&&t.excludedCount===0,'07 values survived');
 check(!cdp.exceptions.length,'07 no exceptions',JSON.stringify(cdp.exceptions).slice(-500));
 }

 return {checks,m,pass:true};}
async function main(){
 const result={checks:[],metrics:{},pass:true};
 for(const part of [1,2,3]){
   const r=await runEdgeVerify(process.argv[2],ctx=>verify(part,ctx));
   result.checks.push(...r.checks);Object.assign(result.metrics,r.m);
 }
 process.stdout.write(JSON.stringify(result),()=>process.exit(0));
}
main().catch(e=>{console.error(e);process.exit(1)});
