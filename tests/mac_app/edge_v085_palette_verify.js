'use strict';
// Real packaged RPC, synthetic projects and a dedicated headless Edge profile.
const {runEdgeVerify}=require('./edge_headless_verify');
const {verifyExports}=require('./edge_v085_charts_verify');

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
  const names=['系列 A','系列 B','系列 C','系列 D'];
  const col=await table('column','样本分布',Array.from({length:10},(_,i)=>
    names.map((_,j)=>(1+j*.55+i*.14+Math.sin(i*3+j)*.45).toFixed(2)).join('\t')).join('\n'),
    {groups:names.map(name=>({name}))});
  const group=await table('grouped','增殖观测',Array.from({length:6},(_,i)=>
    names.flatMap((_,j)=>[-1,1].map(sign=>(1+j*.35+i*(.21+j*.09)+.015*i*i+sign*(.07+.015*i)).toFixed(3))).join('\t')).join('\n'),
    {groups:names.map(name=>({name,subcolumns:['重复 1','重复 2']}))});
  for(let i=1;i<=6;i++)await rpc('table.structure',{tableId:group.tableId,op:'rename_row',payload:{rowIndex:i,label:(i-1)*12+' h'}});
  const counts=await table('contingency','事件频数','12\t5\n6\t13',{rowLabels:['观察一','观察二'],groups:[{name:'阳性'},{name:'阴性'}]});
  const rows=[];
  for(let i=0;i<14;i++){
    const x=Math.pow(10,-2+i*.35);
    for(const delta of [-.38,.38])rows.push([x,1+8/(1+Math.pow(2/x,1.1))+delta,1+7/(1+Math.pow(12/x,1.3))-delta].join('\t'));
  }
  const xy=await table('xy','剂量响应',rows.join('\n'),{xColumn:{name:'浓度'},yColumns:[{name:'系列 A'},{name:'系列 B'}]});
  const lineId=await graph(group,'grouped_line','增殖曲线 · 合成示例',{xLabel:'培养时间',yLabel:'相对增殖水平',palette:'nature'});
  const colId=await graph(col,'bar_scatter','样本响应分布 · 合成示例',{yLabel:'相对响应'},null);
  const countId=await graph(counts,'contingency_bar','事件构成',{stackedPercent:true},await analyze(counts,'contingency_test'));
  const rawId=await graph(xy,'xy_line_fit','XY 观测值');
  const olsId=await graph(xy,'xy_line_fit','线性回归',{},await analyze(xy,'linear_regression'));
  const doseId=await graph(xy,'xy_line_fit','剂量响应 · 4PL 合成示例',{xLabel:'浓度 (nM)',yLabel:'相对响应',xAxis:{logScale:true}},await analyze(xy,'four_pl'));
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
    await wait("!q('.toast')");await sleep(240);await saveShot(name+'.png');
  };
  const seen=new Set();
  const preview=async(type,context)=>{
    seen.add(type);
    await tab('overview');await cmd('popToggle','palette');
    const data=await ev(`(()=>{
      const p=q('#p-ui-popover'),r=p.getBoundingClientRect(),list=p.querySelector('.p4-pop-pal-list');
      const opts=all('#p-ui-popover .prism-palette-opt'),bw=command('palette','journal_bw_print');
      return {txt:p.innerText,ok:r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&
        [p,list,...opts].every(e=>e.clientWidth>=e.scrollWidth-1&&e.scrollHeight<=e.clientHeight+1||e===list&&e.clientWidth>=e.scrollWidth-1),
        count:opts.length,keys:opts.map(e=>e.querySelector('svg')?.dataset.preview),dash:bw.querySelectorAll('[stroke-dasharray]').length,
        hatch:bw.querySelectorAll('.p59-hatch').length};
    })()`);
    check(data.ok&&data.txt.includes(context)&&data.txt.includes(data.count+' 套可用'),type+' visible and fits',JSON.stringify(data));
    if(type.includes('bar'))check(data.hatch>0,type+' print hatches');
    else check(!/柱|斜纹|图案/.test(data.txt)&&data.keys.every(k=>k===type)&&
        (['box_whisker','violin'].includes(type)||data.dash>=2),type+' semantic samples');
  };
  const choose=async palette=>{
    // Closing the portal is synchronous. Wait for the RPC result and rendered chart.
    await ev('window.beforePalette=paper()');
    await cmd('palette',palette);
    await wait("!q('#p-ui-popover')&&!!paper()&&!beforePalette.isConnected");
  };
  const use=async key=>{await tab('overview');await cmd('popToggle','palette');await choose(key);};
  const dots=async(colors,label)=>{
    await tab('series');
    const r=await ev(`all('.prism-inspector .ps4-color-controls').map(e=>({
      colors:[...e.querySelectorAll('.ps4-hex-dot')].map(n=>n.title),
      picker:!!e.querySelector('.ps4-mini-swatch'),fits:e.scrollWidth<=e.clientWidth+1}))`);
    const target=JSON.stringify([...new Set([...colors,'#FFFFFF','#000000'])]);
    check(r.length&&r.every(row=>row.picker&&row.fits&&JSON.stringify(row.colors)===target),label+' quick colors',JSON.stringify(r));
  };
  const contrast=async label=>{
    const minimum=await ev(`(()=>{
      const rgb=c=>c.match(/[0-9.]+/g).slice(0,3).map(Number);
      const bg=rgb(getComputedStyle(roles('canvas-bg')[0]).fill);
      function luminance(channels){
        return channels.reduce((sum,c,i)=>sum+[.2126,.7152,.0722][i]*(c<=10?c/3294.6:((c/255+.055)/1.055)**2.4),0);
      }
      const nodes=[...roles('pair-line'),...roles('grouped-line'),...roles('point'),
        ...roles('error-bars')[0].children,...roles('legend')[0].querySelectorAll('g > [stroke]')];
      return Math.min(...nodes.map(n=>{
        const style=getComputedStyle(n),alpha=Number(style.strokeOpacity);
        const stroke=rgb(style.stroke);
        return (luminance(stroke.map((c,i)=>c*alpha+bg[i]*(1-alpha)))+.05)/(luminance(bg)+.05);
      }));
    })()`);
    check(minimum>=3,label+' composite contrast '+minimum.toFixed(2));
  };
  const pals=(await rpc('workspace')).capabilities.palettes;
  const print=pals.journal_bw_print;
  await viewport(1420,970);await open(lineId);
  await preview('grouped_line','折线');await shot('01_line_palette_popover');
  await choose('science');
  for(const key of ['nature','lancet','nejm','cell','okabe_ito','science']){
    await use(key);const colors=pals[key].colors;
    const lines=await ev(`roles('grouped-line').map((l,i)=>{
      const id=l.dataset.seriesId,pt=roles('point').find(n=>n.dataset.seriesId===id);
      const legend=roles('legend')[0].querySelectorAll('g')[i];
      return [l.getAttribute('stroke'),pt.getAttribute('fill'),pt.getAttribute('stroke'),
        roles('error-bars')[0].children[i*18].getAttribute('stroke'),legend.children[0].getAttribute('stroke'),legend.children[1].getAttribute('fill')];
    })`);
    check(lines.length===4&&lines.every((row,i)=>row.every(v=>v===colors[i])),key+' synchronized channels',JSON.stringify(lines));
    await dots(colors,key);
  }
  await shot('02_line_palette_switched');
  await cmd('seriesScope','single');await change('cs.lineWidth',3.1);
  await cmd('plotColor','lineColor:#A6362E');
  await wait("roles('grouped-line')[0].getAttribute('stroke')==='#A6362E'");
  const exported=async(graphId,transparent=false)=>(await rpc('graph.export_svg',{graphId,transparent,writeToProject:false})).svg;
  const before=await exported(lineId);
  await use('nature');
  check(await ev("roles('grouped-line')[0].getAttribute('stroke')==='#2B4C7E'&&roles('grouped-line')[0].getAttribute('stroke-width')==='3.1'"),'reset independent ink, retain width');
  for(const type of ['keyDown','keyUp'])await cdp.send('Input.dispatchKeyEvent',{type,key:'z',code:'KeyZ',modifiers:4,windowsVirtualKeyCode:90});
  await wait("roles('grouped-line')[0]?.getAttribute('stroke')==='#A6362E'");
  check(before===await exported(lineId),'one Meta-Z restores exact scene');
  await use('journal_bw_print');await dots(print.lineColors,'print line');
  const keys=await ev(`roles('grouped-line').map((l,i)=>{
    const p=roles('point').find(n=>n.dataset.seriesId===l.dataset.seriesId),[a,b]=roles('legend')[0].querySelectorAll('g')[i].children;
    return {shape:p.tagName,fill:p.getAttribute('fill'),dash:l.getAttribute('stroke-dasharray'),
      ok:l.getAttribute('stroke')===a.getAttribute('stroke')&&l.getAttribute('stroke-dasharray')===a.getAttribute('stroke-dasharray')&&
      b.tagName===p.tagName&&b.getAttribute('fill')===p.getAttribute('fill')&&b.getAttribute('stroke')===p.getAttribute('stroke')};
  })`);
  check(keys.every((k,i)=>k.ok&&k.shape===['circle','rect','polygon','polygon'][i]&&k.dash===[null,'5,3','7,3,2,3','2,2.5'][i]
    &&k.fill===(i%2?'#FFFFFF':print.lineColors[i])),'print markers and legend',JSON.stringify(keys));
  await shot('03_line_palette_bw_print');
  await cmd('seriesScope','single');await change('cs.lineStyle','dotted');await use('cell');
  check(await ev("roles('grouped-line').filter(l=>l.hasAttribute('stroke-dasharray')).length===1&&roles('point').every(p=>p.getAttribute('fill')!=='#FFFFFF')"),'manual dash only on return');
  await viewport(1024,550,true);
  await preview('grouped_line','折线');
  check(await ev(`(()=>{const list=q('.p4-pop-pal-list');list.scrollTop=list.scrollHeight;
    const r=list.lastElementChild.getBoundingClientRect();return r.bottom<=list.getBoundingClientRect().bottom+1})()`),'narrow dark end visible');
  await choose('nature');
  await viewport(1420,970);await open(doseId);
  await preview('xy_line_fit','4PL');await choose('journal_bw_print');await dots(print.lineColors,'dose');
  check(await ev(`roles('ci-band').length===2&&roles('fit-summary').every(n=>n.textContent.includes('IC50'))&&
    roles('fit-summary-dot').length===2&&roles('xy-line').every((l,i)=>roles('ci-band')[i].getAttribute('fill')===l.getAttribute('stroke')&&
    roles('ci-band')[i].getAttribute('fill-opacity')==='0.14'&&roles('fit-summary-dot')[i].getAttribute('stroke')===l.getAttribute('stroke')&&
    roles('legend')[0].querySelectorAll('g')[i].firstElementChild.getAttribute('stroke-dasharray')===l.getAttribute('stroke-dasharray'))`),'4PL intervals and IC50 keys');
  await shot('04_dose_palette_bw_print');
  for(const id of [rawId,olsId]){
    await open(id);await preview('xy_line_fit','XY');await choose('nejm');await dots(pals.nejm.colors,'XY');
    check(await ev(`roles('xy-line')[0].getAttribute('stroke')==='#BC3C29'&&roles('ci-band').length===${id===rawId?0:2}`),'XY bands only from fit');
  }
  await open(colId);
  for(const [type,role,title] of [['box_whisker','box','箱体'],['violin','violin','提琴']]){
    await switchTo(type);await preview(type,title);await choose('cell');await dots(pals.cell.colors,type);
    check(await ev(`roles('${role}').every((e,i)=>e.getAttribute('fill-opacity')==='0.32'&&e.getAttribute('stroke')!==e.getAttribute('fill')&&
      e.getAttribute('stroke')===roles('legend')[0].querySelectorAll('rect')[i].getAttribute('stroke')&&
      roles('point')[i*10].getAttribute('fill')===e.getAttribute('fill'))`),type+' distribution');
    await shot(role==='violin'?'05_box_violin_palette_switch':'05a_box_palette_switch');
    await use('journal_bw_print');
    check(await ev(`roles('${role}').every(e=>e.getAttribute('stroke')==='#000000')`),type+' black contour');
  }
  await switchTo('before_after');await viewport(1180,850,true);
  await preview('before_after','配对');await choose('journal_bw_print');await dots(print.lineColors,'paired');
  await cmd('popToggle','view');await cmd('dark');await wait("!!q('.is-dark-preview')");
  check(await ev("roles('pair-line').some(n=>n.hasAttribute('stroke-dasharray'))&&roles('pair-line').every(n=>n.getAttribute('stroke')!=='#000000')"),'paired dark print');
  await contrast('paired print');await shot('06_paired_dark_bw_check');
  await use('nature');await dots(pals.nature.colors,'paired dark');
  await contrast('paired nature');await shot('06a_paired_dark_nature');
  for(const [type,context] of [['scatter_mean','散点'],['bar_only','柱形'],['bar_scatter','柱形']]){
    await switchTo(type);await preview(type,context);await choose('okabe_ito');await dots(pals.okabe_ito.colors,type);
  }
  await open(countId);
  for(const type of ['contingency_bar','grouped_bar_scatter']){
    await switchTo(type);await preview(type,'柱形');await choose('science');await dots(pals.science.colors,type);
  }
  await viewport(1340,900);await open(lineId);
  for(const action of ['palApplyLocal','palSave']){
    await tab('overview');await cmd('popToggle','palette');await cmd('palNew');
    await ev(`(()=>{const el=q('[data-pfield="palHex:0"]');el.value='#155488';el.dispatchEvent(new Event('change',{bubbles:true}))})()`);
    await cmd(action);await wait("roles('grouped-line')[0].getAttribute('stroke')==='#155488'");
    await dots(['#155488','#B84231','#0E7C6B'],action);
    await tab('overview');await cmd('popToggle','styleTpl');await cmd('tplSaveOpen');await cmd('tplSaveConfirm');
    await wait("!!command('tplApplyOne')");await cmd('close');
    await use('science');
    await cmd('popToggle','styleTpl');await cmd('tplLibOpen');await cmd('tplApplyOne');
    await wait("roles('grouped-line')[0].getAttribute('stroke')==='#155488'");
    check((await exported(lineId)).includes('#155488'),action+' template');
  }
  const many=Array.from({length:12},(_,i)=>'#'+(0x163290+0x050607*i).toString(16).toUpperCase());
  const custom=await callBridge('presets.palette',{action:'save',label:'Long'.repeat(10),colors:many});
  check(custom.ok,'12 custom colors');
  check((await ev('__flushBeforeProjectSwitch()')).ok,'drain before reopen');
  const reopened=await callBridge('project.open',{path:rootDir});
  check(reopened.result?.projectSessionId!==created.result.projectSessionId,'fresh session on reopen');
  await ev(`(async()=>{__projectOpened(${JSON.stringify(reopened)});h.state.scene='data';await h.refreshActiveScene()})()`);
  check(reopened.ok&&(await exported(lineId)).includes('#155488'),'custom palette persisted');
  await ev('h.refreshActiveScene()');await viewport(1024,510,true);await open(lineId);
  await preview('grouped_line','折线');
  await choose(custom.result.paletteId);await dots(many,'long custom');
  await viewport(1180,850,true);await use('nature');await cmd('popToggle','view');await cmd('dark');
  await wait("!!q('.is-dark-preview')");
  check(await ev("roles('grouped-line')[0].getAttribute('stroke')!=='#2B4C7E'"),'preview lifted');
  await contrast('line and error');
  const svg=await exported(lineId);
  check(svg.includes('#2B4C7E')&&(await exported(lineId,true)).includes('#2B4C7E')&&!svg.includes('#161B22'),'paper and transparent source ink');
  await cmd('exportMenu');await ev("q('[data-pexport-dpi=\"600\"]').click()");
  await verifyExports({cdp,ev,wait,check,rootDir,svg,color:'#2B4C7E'});
  check(!bridgeErrors.length&&!cdp.exceptions.length,'no script or bridge errors',JSON.stringify(bridgeErrors));
  return {pass:true,types:seen.size,checks};
}
runEdgeVerify(process.argv[2],verify)
  .then(r=>process.stdout.write(JSON.stringify(r)+'\n',()=>process.exit(0)))
  .catch(e=>{console.error(e);process.exit(1);});
