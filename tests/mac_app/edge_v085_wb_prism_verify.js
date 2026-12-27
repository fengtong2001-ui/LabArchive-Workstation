#!/usr/bin/env node
'use strict';
// Use the same packaged bridge and isolated --headless=new Edge as the full suite.
const {runEdgeVerify}=require('./edge_headless_verify');
const {execFileSync}=require('child_process');
const path=require('path');

async function verify({cdp,created,rootDir,checks,assertCheck:check,saveShot,bridgeErrors,rpcTimings,sleep}){
  const fixtures=path.join(__dirname,'v085_wb_prism_checks.py');
  const images=path.join(rootDir,'images');
  execFileSync('/usr/bin/python3',['-B',fixtures,'--fixture',images]);
  const ev=expr=>cdp.eval(expr);
  const until=async expr=>{
    for(let i=0;i<120;i++){ if(await ev(expr))return; await sleep(40); }
    throw Error('Timeout '+expr);
  };
  const viewport=async(width,dark)=>{
    await cdp.send('Emulation.setDeviceMetricsOverride',{width,height:width===1180?810:930,deviceScaleFactor:2,mobile:false});
    await ev(`h.setTheme('${dark?'dark':'light'}',false)`);
    await sleep(130);
  };
  const pos=sel=>ev(`(()=>{const e=document.querySelector('${sel}'); if(!e)throw Error('Missing ${sel}');
    const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
  const click=async sel=>{const p=await pos(sel);await cdp.clickAt(p.x,p.y);};
  const mouse={
    send:(type,x,y,button,buttons,alt)=>cdp.send('Input.dispatchMouseEvent',
      {type,x:Math.round(x),y:Math.round(y),button,buttons,modifiers:alt?1:0,clickCount:type==='mouseMoved'?0:1}),
    down(x,y,b,alt){return this.send('mousePressed',x,y,b,b==='right'?2:1,alt);},
    move(x,y,b,alt){return this.send('mouseMoved',x,y,b,b==='right'?2:1,alt);},
    up(x,y,b,alt){return this.send('mouseReleased',x,y,b,0,alt);}
  };
  const drag=async({x,y},dx,dy,button='left',alt=false)=>{
    await cdp.mouse('mouseMoved',x,y,'none',0,0);
    await sleep(45);
    await mouse.down(x,y,button,alt);
    for(let i=1;i<=8;i++){await mouse.move(x+dx*i/8,y+dy*i/8,button,alt);await sleep(12);}
    await mouse.up(x+dx,y+dy,button,alt);
    await sleep(230);
  };
  await ev(`(async()=>{
    window.h=window.__edgeHook; await h.startup.catch(()=>{});
    h.acceptProject(${JSON.stringify(created.result)});
    h.state.scene='wb';h.state.quant.wbLayout='notebook';h.render();
    window.nb=h.ensureNotebook();window.b=nb.blots[0];
    window.t=b.strips[1];window.ref=b.strips[0];
    for(const [s,name] of [[ref,'Ref-1'],[t,'TargetA']]){
      await h.nbOpenStripImage(s.slotId,'images/'+name+'.png',{initialEmpty:false,autoCrop:true,padColor:'000000'});
      s.proteinName=name;
    }
    b.lanes.forEach((l,i)=>{l.group=i<3?'Ctrl':'Treatment';l.included=true});
    nb.normMode='fold_change_per_blot';await h.nbReadyResults();h.render();
    window.vp=()=>document.querySelector('.is-target [data-nb-card-viewport]');
    window.center=()=>vp().scrollIntoView({block:'center'});
    center();
  })()`);
  const headers=async()=>{
    const m=await ev(`[...document.querySelectorAll('.wb-slim')].map(e=>({
      width:e.clientWidth,scroll:e.scrollWidth,height:e.clientHeight,
      clipped:[...e.querySelectorAll('button,select,input,.wb-nb-sat-badge')].filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.textContent),
      denom:!!e.querySelector('[data-nb-denom]'),sat:!!e.querySelector('.wb-nb-sat-badge[title]')}))`);
    check(m.length===2&&m.every(x=>x.height<=32&&x.scroll<=x.width+1&&!x.clipped.length)&&
      !m[0].denom&&m[1].denom&&!m[0].sat&&m[1].sat,'single line header '+await ev('innerWidth'),JSON.stringify(m));
  };
  const target='.is-target ';
  const band=target+'[data-nb-box-drag="3"]';
  const sample=()=>ev(`(()=>{const img=vp().querySelector('img').getBoundingClientRect();
    const bands=t.profile.bands;
    return {angle:t.rotationDeg,crop:t.cropRoi,auto:t.autoCropped,kind:t.boxKind,profile:t.profile.profileId,
      scroll:[vp().scrollLeft,vp().scrollTop],scale:img.width/t.sourceWidth,
      boxes:bands.map(x=>x.box),net:bands.map(x=>x.netIntDen),
      dom:[...vp().querySelectorAll('[data-nb-box-drag]')].map(el=>{const r=el.getBoundingClientRect();
        return [Math.round((r.x-img.x)*t.sourceWidth/img.width),Math.round((r.y-img.y)*t.sourceHeight/img.height),
        Math.round(r.width*t.sourceWidth/img.width),Math.round(r.height*t.sourceHeight/img.height)];})};
    })()`);
  const states=[];
  await viewport(1440,false);
  await headers();
  check(await ev("t.autoCropped && t.boxKind==='darkbox_bright_membrane'&&t.profile.peakCount===6"),'dark housing auto focus');
  await sleep(3300);
  await saveShot('01_wb_header_slim_rotate.png');
  await viewport(1440,true);
  await headers();
  await viewport(1180,false);
  await headers();
  await viewport(1180,true);
  await ev("center()");
  await click(target+'[data-nb-rot$="|-0.5"]');
  await until('t.rotationDeg===-.5');
  await click(target+'[data-nb-rot-input]');
  await headers();
  check(await ev("t.profile.boxH < 35 && t.profile.bands.every(b=>b.netIntDen>0)"),'manual rotation retains detected box size');
  await saveShot('02_wb_header_dark.png');
  await click(target+'[data-nb-auto-straighten]');
  await until('Math.abs(t.rotationDeg+8)<.2');
  check(await ev("t.profile.alignment.parameters.imageJ==='1.54p'&&t.profile.peakCount===6"),'inline auto alignment');
  await click(target+'[data-nb-rot$="|0"]');
  await until('t.rotationDeg===0');
  const pick=await pos(band);
  await cdp.clickAt(pick.x,pick.y,'right');
  await until("!!document.querySelector('[data-nb-ctx=auto-detect]')");
  await click('[data-nb-ctx=auto-detect]');
  await until("Math.abs(t.rotationDeg+8)<.2 && t.profile.peakCount===6");
  await viewport(1440,false);
  await ev("center();h.nbSetCardZoom(t.slotId,1.65)");
  await sleep(200);
  const before=await sample();
  const start=await pos(band);
  await drag(start,-35,-32,'right');
  const pan=await sample();
  check(pan.scroll[1]-before.scroll[1]>=30&&pan.scroll[0]-before.scroll[0]>=30,'right pan on corrected canvas',JSON.stringify([before.scroll,pan.scroll]));
  const blank=await ev("(()=>{const r=vp().getBoundingClientRect();return {x:r.x+r.width*.48,y:r.bottom-19}})()");
  await drag(blank,22,28);
  const panned=await sample();
  check(panned.scroll[1]<pan.scroll[1]-25&&panned.boxes.length===6,'blank drag pans without stamping',JSON.stringify([pan,panned]));
  states.push(panned);
  const change=async(sel,dx,dy,alt=false)=>{
    const last=states.at(-1);
    await drag(await pos(sel),dx,dy,'left',alt);
    const cur=await sample();
    check(cur.profile!==last.profile && cur.net.some((n,i)=>n!==last.net[i])&&cur.boxes.length===6,
          'mouseup remeasures '+sel+(alt?' row':''),JSON.stringify([last,cur]));
    check(cur.boxes.every((q,i)=>[q.x,q.y,q.width,q.height].every((v,k)=>cur.dom[i][k]===v))&&
          cur.scroll.every((v,i)=>v===last.scroll[i]),'exact overlay and stable scroll '+sel,JSON.stringify(cur));
    states.push(cur);return cur;
  };
  const one=await change(band,6,11);
  check(one.boxes[2].y>panned.boxes[2].y&&one.boxes[1].y===panned.boxes[1].y,'single lane only');
  const row=await change(band,-5,-5,true);
  check(row.boxes.every((q,i)=>q.y<one.boxes[i].y),'Option moves entire row');
  const corner=target+'[data-nb-box-num="3"][data-nb-box-handle="se"]';
  await cdp.mouse('mouseMoved',...(Object.values(await pos(band))),'none',0,0);
  const size=await change(corner,8,6);
  check(size.boxes.every(q=>q.width>row.boxes[0].width&&q.height>row.boxes[0].height),'corner changes all box sizes');
  await sleep(1100);
  await saveShot('03_wb_autofocus_after_drag.png');
  const outside=await change(band,0,138);
  check(outside.boxes[2].y>outside.crop.y+outside.crop.height,'move beyond original crop');
  await ev("h.nbRunHistory('undo')");
  await sleep(300);
  const restored=await sample();
  check(restored.boxes[2].y===size.boxes[2].y && Math.abs(restored.net[2]-size.net[2])<1e-6,'undo restores measured lane');
  const measured=JSON.parse(execFileSync('/usr/bin/python3',['-B',fixtures,'--measure',path.join(images,'TargetA.png')],
      {input:JSON.stringify(states),encoding:'utf8'}));
  const delta=Math.max(...measured.flatMap((a,i)=>a.map((v,j)=>Math.abs(v-states[i].net[j]))));
  check(delta<1e-6,'independent ImageJ ROI reconciliation',String(delta));
  const ids=[];
  for(const mode of ['ratio','fold_change_per_blot','fold_change_per_blot']){
    await ev(`(async()=>{h.state.scene='wb';h.render();nb.normMode='${mode}';
      await h.nbUpdateStrip(t.slotId,{bgBandPx:${8+ids.length},customBoxes:t.profile.bands.map((x,i)=>({cx:x.cx,cy:x.cy+(i===1?1:0)}))});
      await h.nbReadyResults();await h.nbSendToPrism();})()`);
    await until("!!document.querySelector('#p-tree .wb-source')");
    ids.push(await ev("nb.sentState.firstTableId"));
  }
  check(new Set(ids).size===1&&rpcTimings.filter(x=>x.method==='wb_slot.send_to_prism').length===3,'three sends one table');
  const sidebar=async()=>{
    const nav=await ev(`[...document.querySelectorAll('#p-tree .wb-source')].map(x=>({
      title:x.querySelector('.prism-tree-name').firstChild.textContent,
      sub:x.querySelector('.ps5-tree-sub').textContent,active:x.matches('.wb-updated.is-active'),
      clipped:[...x.querySelectorAll('.prism-tree-name,.ps5-tree-sub')].some(el=>el.scrollWidth>el.clientWidth+1)
    }))`);
    check(nav.length===3&&nav.every(x=>x.title==='TargetA'&&!x.clipped&&!x.sub.includes('来自'))&&nav[0].active&&
          nav[0].sub==='÷ Ref-1 · 相对表达 · 6 值'&&nav[1].sub.includes('Welch'),'concise active sidebar '+await ev('innerWidth'),JSON.stringify(nav));
  };
  await sidebar();
  await sleep(3300);
  await saveShot('04_prism_sidebar_concise.png');
  await viewport(1180,true);
  await sidebar();
  await saveShot('05_prism_sidebar_dark_narrow.png');
  check(!cdp.exceptions.length&&!cdp.consoleErrors.length&&!bridgeErrors.length,'clean Edge and bridge',JSON.stringify([cdp.exceptions,bridgeErrors]));
  return {pass:true,checks,delta,states:states.map(s=>[s.boxes[2],s.net[2]])};
}
runEdgeVerify(process.argv[2],verify).then(r=>{console.log(JSON.stringify(r));process.exit(0);})
  .catch(e=>{console.error(e.stack);process.exit(1);});
