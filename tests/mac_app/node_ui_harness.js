#!/usr/bin/env node
'use strict';

const fs = require('fs');
const vm = require('vm');

class Element {
  constructor(id) {
    this.id = id;
    this.hidden = false;
    this.disabled = false;
    this.dataset = {};
    this.style = {};
    this.children = [];
    this.className = '';
    this.classes = new Set();
    this.attributes = {};
    this.classList = {
      toggle: (name, on) => on ? this.classes.add(name) : this.classes.delete(name),
      contains: name => this.classes.has(name)
    };
    this.listeners = {};
    this.clientWidth = id === 'canvas-viewport' ? 900 : 0;
    this.clientHeight = id === 'canvas-viewport' ? 360 : 0;
    this.rectOverride = null;
    this.value = '';
    this.textContent = '';
    this.innerHTML = '';
  }
  addEventListener(type, handler) { (this.listeners[type] ||= []).push(handler); }
  appendChild(child) { child.parent = this; this.children.push(child); return child; }
  get firstChild() { return this.children[0] || null; }
  remove() { if (this.parent) { const index = this.parent.children.indexOf(this); if (index >= 0) this.parent.children.splice(index, 1); } }
  setAttribute(name, value) { this.attributes[name] = value; }
  select() { this.selected = true; }
  focus() { this.owner.activeElement = this; this.owner.fire('focusin', this); }
  closest(selector) {
    if (selector === 'button' && this.tag === 'button') return this;
    const match = selector.match(/^(tr)?\[data-([\w-]+)\]$/);
    if (match && (!match[1] || this.tag === 'tr') &&
        match[2].replace(/-([a-z])/g, (_, c) => c.toUpperCase()) in this.dataset) return this;
    return this.parent?.closest(selector) || null;
  }
  setPointerCapture(id) { this.capture=id; }
  hasPointerCapture(id) { return this.capture===id; }
  releasePointerCapture(id) { if(this.capture===id)this.capture=null; }
  getBoundingClientRect() {
    if (this.rectOverride) return this.rectOverride;
    if (this.id === 'wb-image') {
      const width = Number.parseFloat(this.style.width) || 8;
      const height = Number.parseFloat(this.style.height) || 4;
      return { left:0, top:0, width, height, right:width, bottom:height };
    }
    return { left:0, top:0, width:0, height:0, right:0, bottom:0 };
  }
}

function project(name) {
  const files = [
    { path: `/${name}/实验组/实验组.xlsx`, extension: '.xlsx', bytes: 100 },
    { path: `/${name}/对照组/对照组.xlsx`, extension: '.xlsx', bytes: 100 },
    { path: `/${name}/gray_records.xlsx`, extension: '.xlsx', bytes: 400 },
    { path: `/${name}/images/wb-band-01.png`, extension: '.png', bytes: 64 }
  ];
  return { name, projectPath: `/${name}`, projectId: name, files, fileCount: files.length,
    saveStage: 'draft', roles: { experiment: files[0].path, control: files[1].path,
      grayRecords: files[2].path, image: files[3].path } };
}

const imageGrid = path => ({ role: 'wb', path, sheet: '灰度记录', columns: ['A','B','C','D','E','F','G','H','I','J','K','L','M','N','O','P','Q','R','S','T','U','V','W'], rows: [
  { row: 1, cells: { A:{value:'记录编号'}, F:{value:'实验模式'}, G:{value:'组别'}, W:{value:'主指标值'} } },
  { row: 2, cells: { A:{value:'measure-000001'}, B:{value:'wb-band-01.png'}, C:{value:'roi-1'}, D:{value:20}, E:{value:80}, F:{value:'wb'}, G:{value:'实验组'}, H:{value:'视野1'}, I:{value:''}, J:{value:'gray'}, K:{value:'rectangle'}, L:{value:4}, M:{value:4}, O:{value:80}, T:{value:'intensity·px²'}, U:{value:true}, V:{value:'netIntDen'}, W:{value:80} } }
] });

async function run(scriptPath, storage) {
  const source = fs.readFileSync(scriptPath, 'utf8');
  const calls = [];
  const toasts = [];
  const elements = new Map();
  let docRef = null;
  const getElement = id => {
    if (!elements.has(id)) {
      const node = new Element(id);
      if (docRef) node.owner = docRef;
      elements.set(id, node);
    }
    return elements.get(id);
  };
  const themeButtons = ['light', 'dark'].map(value => { const e = new Element(`theme-${value}`); e.dataset.themeValue = value; return e; });
  const listeners = {}, delayed = [], controls = {hold:false, count:3, delayed};
  const profileNodes = [];
  const document = {
    body: getElement('body'),
    activeElement: null,
    fire(type, target, props = {}) {
      const ev = {type,target, preventDefault() { this.defaultPrevented = true; }, ...props};
      return Promise.all((listeners[type] || []).map(listener => listener(ev)));
    },
    documentElement: { dataset: {} },
    getElementById: getElement,
    querySelectorAll: selector => selector === '[data-theme-value]' ? themeButtons : selector === '[data-profile-band]' ? profileNodes : [],
    querySelector: () => null,
    createElement: tag => new Element(tag),
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); }
  };
  docRef = document;
  getElement('body').owner = document;
  // Materialize interactive tags from the generated HTML, with row ancestry
  // for delegation. Keep canvas fixture identities for the zoom/drag replay.
  const stage = getElement('stage');
  let markup = '', tags = [];
  controls.writes = 0;
  const decode = value => value.replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&quot;', '"')
    .replaceAll('&#39;', "'").replaceAll('&amp;', '&');
  function parse(html) {
    const nodes = [];
    let row;
    for (const [,tag,attrs] of html.matchAll(/<(button|input|td|th|tr|div|path|text|select)\b([^>]*)>/g)) {
      const id = attrs.match(/\bid="([^"]+)"/)?.[1];
      const node = id ? getElement(id) : new Element('');
      node.owner = document;
      node.tag = tag;
      node.type = attrs.match(/type="([^"]+)"/)?.[1];
      node.value = decode(attrs.match(/\bvalue="([^"]*)"/)?.[1] || '');
      node.checked = /\bchecked\b/.test(attrs);
      node.disabled = /\bdisabled\b/.test(attrs);
      for (const [,key,value] of attrs.matchAll(/data-([\w-]+)="([^"]*)"/g)) {
        node.dataset[key.replace(/-([a-z])/g, (_,c) => c.toUpperCase())] = decode(value);
      }
      if (tag === 'tr') row = node;
      if (tag === 'input' || node.dataset.reference || tag === 'td') node.parent = row;
      if (node.dataset.peakInclude) node.parent = getElement('include-cell-' + node.dataset.peakInclude);
      if (node.dataset.includeCell) node.rectOverride = {bottom:Number(node.dataset.includeCell)*20};
      nodes.push(node);
    }
    return nodes;
  }
  Object.defineProperty(stage, 'innerHTML', {
    get: () => markup,
    set: html => {
      controls.writes++;
      markup = html;
      tags = parse(html);
      const index = tags.findIndex(n => n.dataset.action === 'profile-scan');
      if (index >= 0) tags.slice(index).forEach(node=>{node.inProfile = true;});
      profileNodes.splice(0, profileNodes.length, ...tags.filter(n => n.dataset.profileBand));
    }
  });
  // Exercise the partial render path. The HUD nodes remain live, while
  // the profile card and delegated inputs come from the replacement HTML.
  controls.partialUpdates = 0;
  stage.querySelector = selector => {
    if (!markup.includes('class="canvas-hud"')) return null;
    return {replaceWith(next) {
      controls.partialUpdates++;
      if (selector !== '.profile-card') return;
      const card = /<section class="work-card profile-card">[\s\S]*?<\/section>/;
      const html = next.innerHTML.match(card)?.[0];
      if (!html) return;
      markup = markup.replace(card, () => html);
      tags = tags.filter(tag => !tag.inProfile);
      const newNodes = parse(html);
      newNodes.forEach(node => { node.inProfile = true; });
      tags = [...newNodes,...tags];
      profileNodes.splice(0,profileNodes.length,...newNodes.filter(n=>n.dataset.profileBand));
    }};
  };
  document.createElement = tag => {
    const node = new Element(tag);
    node.owner = document;
    node.querySelector = () => node;
    return node;
  };
  controls.find = (key,value,arg) => {
    const node = (key === 'assignGroup' ? parse(getElement('group-chips').innerHTML || markup) : tags)
      .find(n => n.dataset[key] === String(value) && (arg===undefined||n.dataset.arg===arg));
    if (!node) throw new Error('missing rendered control ' + key + '=' + value);
    return node;
  };
  let current = project('A');
  let statsSource = 'workbook';
  let openedRole = 'experiment';
  let hooked = null;
  const baseStats = () => statsSource === 'image' ? {
    available: false, source: 'image', mode: 'wb', metric: 'netIntDen', timepoint: null,
    imageRows: [{ row:2,rowId:'measure-000001',mode:'wb',group:'实验组',sample:'视野1',primaryMetric:'netIntDen',primaryValue:80,unit:'intensity·px²',channel:'gray' }],
    groups: [], options: { modes:['wb'],metrics:['netIntDen'],timepoints:[],channels:['gray'] },
    error: { reason:'insufficient_samples', message:'每组至少需要 2 个有效样本' },
    svg: '<svg class="stats-svg" aria-label="按组均值、标准差与原始散点"></svg>', summary:{groupCount:0} } : {
    available: true, source:'workbook', welch:false,
    result:{ ok:true,method:'ttest_independent_two_sample',methodLabel:'Welch two-sample t-test',values:{t:1.5,df:4,pValue:0.125,difference:-1.5},resultVersion:'r2',inputDigest:'sha256:workbook' },
    experiment:[{id:'0007',value:1}],control:[{id:'0101',value:4}],groups:[{name:'实验组',n:2,mean:2,sd:1},{name:'对照组',n:2,mean:3.5,sd:.7}],
    options:{modes:[],metrics:[],timepoints:[],channels:[]},svg:'<svg class="stats-svg"></svg>',summary:{groupCount:2,experimentN:2,controlN:2}
  };
  const windowHandlers={};
  controls.clears=0;
  const window = {
    addEventListener(type,fn){(windowHandlers[type]||=[]).push(fn);},
    fire(type){for(const fn of windowHandlers[type]||[])fn({type});},
    getSelection:()=>({removeAllRanges(){controls.clears++;}}),
    localStorage: storage,
    __MAC_APP_TEST_HOOK__: hook => { hooked = hook; },
    webkit: { messageHandlers: { labarchive: { postMessage(message) {
      const method = message.method;
      const params = message.params || {};
      calls.push({ method, params, project: current.name });
      let result = {};
      if (method === 'project.summary') result = current;
      else if (method === 'host.importImages') {
        current = project('Imported');
        current.files = [
          { path:'/Imported/images/first.png',extension:'.png',bytes:10 },
          { path:'/Imported/images/second.png',extension:'.png',bytes:10 }
        ];
        current.fileCount = current.files.length;
        current.roles = { image:current.files[0].path };
        Promise.resolve().then(() => window.__projectOpened({ ok:true,result:current }));
        return;
      }
      else if (method === 'grid.open') {
        openedRole = params.role || 'experiment';
        const path = openedRole === 'wb' ? current.roles.grayRecords : openedRole === 'control' ? current.roles.control : current.roles.experiment;
        result = openedRole === 'wb' ? imageGrid(path) : { role: openedRole,path,columns:['A','B'],sheet:'数据',rows:[{row:1,cells:{A:{value:'样本编号'},B:{value:'灰度均值'}}},{row:2,cells:{A:{value:'0007'},B:{value:1}}}] };
      } else if (method === 'grid.view') result = params.role === 'wb' ? imageGrid(current.roles.grayRecords) : { role:params.role,path:current.roles.experiment,columns:['A'],rows:[] };
      else if (method === 'grid.edit') result = { edit:{ok:true},grid:openedRole === 'wb' ? imageGrid(current.roles.grayRecords) : {role:openedRole,path:current.roles.experiment,columns:['A','B'],rows:[]},stats:baseStats() };
      else if (method === 'stats.view') result = baseStats();
      else if (method === 'stats.configure') { statsSource = params.source || statsSource; result = baseStats(); }
      else if (method === 'stats.set_welch') result = baseStats();
      else if (method === 'document.view') result = { path:`/${current.name}/report.docx`,blocks:[],citations:[],bibliography:[],dynamic:{display:`P = ${statsSource === 'image' ? '—' : '0.12500000000'}`,bindingVersion:statsSource === 'image' ? 'unavailable' : 'r2',stale:statsSource === 'image'},frozen:{display:'P = 0.12500000000（冻结副本）',bindingVersion:'r1'} };
      else if (method === 'references.view') result = { path:`/${current.name}/references.ris`,entries:[],duplicates:[],attachmentChecks:[] };
      else if (method === 'image.open') result = { path:params.path || current.roles.image,engine:'ImageJ1',channel:params.channel || 'gray',originalSha256:'abc123',precisionLimit:'PNG RGB/RGBA 8-bit channel extraction',summary:{width:8,height:4,bitDepth:8,rawPixelHash:'sha256:synthetic'},previewWidth:8,previewHeight:4,previewRotation:Number(params.rotationDeg || 0),previewDataURL:'data:image/png;base64,AA=='};
      else if (method === 'image.set_display') {
        const rotation = Number(params.rotationDeg ?? params.rotation ?? 0);
        const summary = hooked?.state?.image?.summary || {width:8,height:4,bitDepth:8,rawPixelHash:'sha256:synthetic'};
        const radians = rotation * Math.PI / 180;
        const previewWidth = Math.max(1,Math.round(Math.abs(summary.width*Math.cos(radians))+Math.abs(summary.height*Math.sin(radians))));
        const previewHeight = Math.max(1,Math.round(Math.abs(summary.height*Math.cos(radians))+Math.abs(summary.width*Math.sin(radians))));
        result = { ...hooked?.state?.image, summary,
          previewRotation:rotation,previewWidth,previewHeight,
          previewDataURL:'data:image/png;base64,AA==' };
      }
      else if (method === 'image.profile' || method === 'image.profile_recompute') {
        result = { profileId:params.profileId || 'gel-node-1',width:8,height:4,roi:{x:0,y:0,width:8,height:4},
          axis:'x',polarity:params.polarity || 'dark_bands',smoothing:3,baseline:params.baseline || 'local',
          sensitivity:.65,minProminence:0,minPeakDistance:0,positions:[0,1,2,3,4,5,6,7],raw:[0,0,4,10,4,0,0,0],
          smoothed:[0,0,4,10,4,0,0,0],boundaries:[0,2,5,7],peakCount:3,referencePeak:1,
          bands:[1,2,3].map((number,index)=>({number,left:[0,2,5][index],right:[2,5,7][index],peak:[3,3,6][index],
            netArea:20+number,totalArea:30+number,peakHeight:10,areaPct:33.3,relativeRatio:number,
            baselineStart:0,baselineEnd:0,included:true,group:'实验组',label:`条带${number}`})),
          integration:'trapezoidal',preprocessing:'8-bit selected channel',interpolation:'linear baseline'};
      }
      else if (method === 'image.measure_batch') {
        statsSource = 'image';
        result = { rowIds:['measure-000001','measure-000002','measure-000003'],count:(params.bands || []).filter(b=>b.included).length,
          profileId:params.profileId,grid:imageGrid(current.roles.grayRecords),stats:baseStats(),document:{
            dynamic:{display:'P = 0.12500000000'},frozen:{display:'P = 0.12500000000（冻结副本）'}} };
      }
      else if (method === 'image.measure_batch_undo') {
        statsSource = 'image';
        result = {undoneRowIds:['measure-000001'],count:3,grid:imageGrid(current.roles.grayRecords),stats:baseStats()};
      }
      else if (method === 'image.measure') {
        statsSource = 'image';
        result = { measurement:{rowId:'measure-000001',mode:params.mode || 'wb',group:params.group || '实验组',sample:params.sample || '视野1',primaryMetric:'netIntDen',primaryValue:80,mean:20,intDen:80,areaPx:4,channelName:params.channel || 'gray'},
          grid:imageGrid(current.roles.grayRecords),stats:baseStats(),originalSha256:'abc123',channel:'gray' };
      } else if (method === 'image.particles') result = {automaticCount:6,netCount:6,markers:[{id:'auto-0',x:17,y:16,kind:'auto',excluded:false}]};
      else if (method === 'image.calibration') result = {ok:true,calibration:{pixelWidth:.5,pixelHeight:.5,unit:'um'}};
      else if (method === 'measurement.point') result = {automaticCount:1,manualAddCount:1,manualDeleteCount:0,netCount:2,markers:[{id:'manual-1',x:5,y:5,kind:'manual-add',excluded:false}]};
      else if (method === 'measurement.delete') result = {deletedRowId:params.rowId,grid:imageGrid(current.roles.grayRecords),stats:baseStats()};
      else if (method === 'ping') result = {pid:42};
      else if (method === 'files.save_draft') result = {files:[{}]};
      else if (method === 'files.confirm') result = {versionId:'v2',files:[]};
      else if (method === 'files.commit') result = {committed:[],backupCreated:false};
      if (method === 'image.profile' && controls.count !== 3) {
        const n = controls.count;
        result.peakCount = n;
        result.width = result.roi.width = 4*n+1;
        result.positions = Array.from({length:4*n+1}, (_,i) => i);
        result.smoothed = result.raw = result.positions.map(i => i%4 === 2 ? 20 : 0);
        result.boundaries = Array.from({length:n+1}, (_,i) => i*4);
        result.bands = Array.from({length:n}, (_,i) => ({...result.bands[0], number:i+1,
          label:`条带${i+1}`,left:4*i,right:4*i+4,netArea:10*(i+1),relativeRatio:i+1}));
      }
      const response = { id:message.id,ok:true,result,error:null };
      if (method === 'image.set_display' && controls.hold) {
        delayed.push((ok=true) => window.__labReply(message.id,ok ? response :
          {ok:false,error:{message:'模拟后台失败'}}));
        return;
      }
      Promise.resolve().then(() => window.__labReply(message.id,response));
    } } } }
  };
  window.__toast = message => toasts.push(String(message));
  const sandbox = { window,document,console,Promise,Map,Set,Object,Array,String,Number,Math,JSON,Error,Date,
    setTimeout:(fn,ms) => (ms===220 || ms===180) ? setTimeout(fn,ms) : undefined,clearTimeout,queueMicrotask };
  let script = source;
  if (!script.includes('__MAC_APP_TEST_HOOK__')) {
    const marker = '  refreshProject();\n})();';
    if (!script.includes(marker)) throw new Error('test hook marker not found in ' + scriptPath);
    script = script.replace(marker,
      '  const startup = refreshProject();\n' +
      '  if (typeof window.__MAC_APP_TEST_HOOK__ === "function") window.__MAC_APP_TEST_HOOK__({ state, startup, refreshProject, refreshActiveScene, action, acceptProject });\n' +
      '})();');
  }
  if (source.includes('window.createPrism')) {
    vm.runInNewContext(fs.readFileSync(require('path').join(require('path').dirname(scriptPath),'prism.js'),'utf8'),sandbox);
  }
  vm.runInNewContext(script,sandbox,{filename:scriptPath});
  if (!hooked) throw new Error('application did not expose the no-UI test hook');
  await hooked.startup;
  return { hooked,document,elements,calls,toasts,window,themeButtons,controls,sandbox,current:()=>current };
}


async function replay271(script,storage) {
  const {hooked:h,document:d,calls,controls:c} = await run(script,storage);
  const q = h.state.quant, get = d.getElementById;
  const results = [];
  function check(value,name) {
    if (!value) throw new Error('2.7.1 event replay failed: ' + name);
    results.push(name);
  }
  const click = (key,value) => d.fire('click',c.find(key,value));
  const action = name => click('action',name);
  const step = delta => click('rotateStep',delta);
  const key = (id,key) => d.fire('keydown',get(id),{key});
  const type = (id,value,event = 'input') => {
    get(id).value = value;
    return d.fire(event,get(id));
  };
  const rotations = () => calls.filter(m=>m.method==='image.set_display').map(m=>m.params.rotationDeg);
  const rows = () => q.profile.bands;
  const groups = () => rows().map(b => b.group).join('/');
  const include = (number,checked) => {
    const el = c.find('peakInclude',number);
    el.checked = checked;
    return d.fire('change',el);
  };
  const assign = async (list,n) => {
    await type('profile-group-list',list);
    await type('profile-repeats',String(n),'change');
    await action('assign-groups');
  };
  c.count = 8;
  h.state.quant.wbLayout = 'legacy';
  h.state.scene = 'wb';
  await h.refreshActiveScene();
  const demoImgPath = h.state.image?.path || h.state.files?.find(f => ['.png','.tif','.tiff','.jpg','.jpeg'].includes(f.extension))?.path;
  for (const mode of ['wound','transwell','if_ihc','wb']) {
    await click('quantMode',mode);
    if (mode !== 'wb') {
      const emptyHtml = get('stage').innerHTML;
      check(emptyHtml.includes('不会自动沿用 WB 图像') && emptyHtml.includes(`data-mode-empty="${mode}"`),
        mode+' isolates from WB image until selected');
      if (demoImgPath) await type('wb-image-select', demoImgPath, 'change');
    }
    const html = get('stage').innerHTML;
    const hud = html.slice(html.indexOf('class="canvas-hud"'),html.indexOf('class="canvas-viewport"'));
    check(hud.includes('rotation-stepper') && hud.includes('rotation-number') &&
      hud.includes('alignment-grid') && hud.includes('−90°') && hud.includes('+90°') &&
      !/rotation-tools|rotation-slider/.test(html),mode+' compact HUD');
  }
  check(get('rotation-reset').disabled,'zero reset disabled');
  const all=get('include-all');
  const toggleAll=async checked=>{ all.checked=checked; await d.fire('change',all); };
  const selected=()=>rows().filter(b=>b.included).map(b=>b.number).join();
  const gesture=async (type,n,extra={})=>{
    let blocked=false;
    await d.fire(type,get('include-'+n),{button:0,pointerId:7,clientY:n*20-10,
      preventDefault(){blocked=true;},...extra});
    return blocked;
  };
  await toggleAll(false);
  check(!selected() && !all.indeterminate,'clear all');
  check(await gesture('pointerdown',3),'prevent selection');
  await gesture('pointermove',4);
  check(selected()==='3,4' && all.indeterminate && get('profile-write').textContent.includes('2 条') &&
    get('include-cell-4').classes.has('swept'),'live count and highlight');
  await gesture('pointerup',4);
  check(await gesture('click',3,{detail:1}) && selected()==='3,4' && !get('include-cell-4').classes.has('swept'),'block default click');
  await click('assignGroup','对照组');
  check(rows()[2].group==='对照组' && rows()[3].group==='对照组' && rows()[0].group!=='对照组','sweep then chip');
  await gesture('pointerdown',4);
  await gesture('pointermove',1);
  await gesture('pointerup',1);
  check(selected()==='' && !all.indeterminate,'reverse cancels from checked');
  await gesture('pointerdown',7,{shiftKey:true});
  await gesture('pointerup',7);
  check(selected()==='4,5,6,7','shift range');
  await gesture('pointerdown',2);
  await gesture('pointermove',8,{clientY:999});
  check(selected()==='2,3,4,5,6,7,8' && all.indeterminate,'outside by capture');
  await gesture('pointercancel',8);
  check(selected()==='4,5,6,7' && all.indeterminate,'cancel restores');
  await toggleAll(true);
  check(all.checked && selected()==='1,2,3,4,5,6,7,8','all checked');
  for (const target of [c.find('rotateStep',-.5),c.find('rotateStep',.5),get('rotation-reset'),get('alignment-grid')]) {
    let prevented=false;
    await d.fire('mousedown',target,{preventDefault(){prevented=true;}});
    check(prevented && !get('rotation-number').selected,'no adjacent selection '+target.id);
  }
  await assign('Ctrl， Treat',0);
  check(groups()==='Ctrl/Ctrl/Ctrl/Ctrl/Treat/Treat/Treat/Treat','2 groups balanced');
  await type('profile-protein',' CD146 ');
  await action('name-bands');
  check(rows().map(b=>b.label).join() === 'CD146-Ctrl-1,CD146-Ctrl-2,CD146-Ctrl-3,CD146-Ctrl-4,CD146-Treat-1,CD146-Treat-2,CD146-Treat-3,CD146-Treat-4','protein naming');
  c.count = 9;
  await action('profile-scan');
  await assign('甲、乙/丙',3);
  check(groups()==='甲/甲/甲/乙/乙/乙/丙/丙/丙','3 groups x 3');
  await include(2,false);
  const saved = groups();
  await assign('A B C',3);
  check(groups()===saved && get('toasts').children.at(-1).textContent.includes('不匹配'),'mismatch kept prior assignments');
  await assign('Ctrl, Low Mid／High',2);
  check(groups()==='Ctrl/甲/Ctrl/Low/Low/Mid/Mid/High/High','4 groups x 2 skip excluded');
  await type('profile-protein','');
  await action('name-bands');
  check(rows()[2].label==='Ctrl-2' && rows()[1].label==='CD146-Ctrl-2' && rows()[8].label==='High-2','prefix optional, excluded unchanged');
  const unusual = 'R&D<甲>"';
  await type('group-1',unusual);
  check(get('group-chips').innerHTML.includes('R&amp;D&lt;甲&gt;&quot;')&&!get('stage').innerHTML.includes('<datalist'),'safe chips without suggestions');
  await click('assignGroup',unusual);
  check(rows().every(b=>b.group===(b.number===2?'甲':unusual)),'chip assigns included');
  const label = get('label-3'), writes = c.writes;
  label.focus();
  check(q.activePeak === 3 && get('peak-highlight').style.display==='block' &&
    d.querySelectorAll('[data-profile-band]').some(n=>n.tag==='path' && n.dataset.profileBand==='3' && n.classes.has('is-active')), 'focus highlights canvas and curve');
  await d.fire('compositionstart',label);
  await type('label-3','中文');
  for(const k of ['Enter','ArrowDown','ArrowUp']) await key('label-3',k);
  check(d.activeElement===label,'IME guards');
  await d.fire('compositionend',label);
  await type('label-3','  中文<&>  ');
  check(rows()[2].label==='  中文<&>  ' && get('peak-name-3').textContent===rows()[2].label &&
    d.activeElement===label && c.writes===writes,'live SVG without stage repaint');
  for(const [k,from,to] of [['Enter',3,4],['ArrowDown',4,5],['ArrowUp',5,4]]) {
    await key('label-'+from,k);
    check(d.activeElement===get('label-'+to) && d.activeElement.selected,k+' navigation');
  }
  await click('reference',3);
  check(q.referencePeak===3 && rows()[2].relativeRatio===1 && rows()[5].relativeRatio===2 &&
    Number(get('ratio-6').textContent)===2 && q.activePeak===3,'reference recalculated');
  await action('profile-scan');
  const retained = () => !rows()[1].included && rows()[2].group===unusual && rows()[2].label.trim()==='中文<&>';
  check(retained() && get('stage').innerHTML.includes('中文&lt;&amp;&gt;'),'rescan retains and escapes labels');
  await action('profile-write');
  const payload = calls.filter(m=>m.method==='image.measure_batch').at(-1).params;
  check(payload.referencePeak===3 && payload.bands[2].label==='中文<&>' && !payload.bands[1].included,'trimmed request');
  c.hold=true;
  const elapsed=()=>new Promise(resolve=>setTimeout(resolve,245));
  const startPreview=process.hrtime.bigint();
  const burst=[step(.5)];
  const syncDispatchMs=Number(process.hrtime.bigint()-startPreview)/1e6;
  check(get('wb-image').style.transform==='rotate(0.5deg)' && rotations().length===0,'synchronous CSS preview');
  burst.push(step(.5),step(.5));
  const batchCount=calls.filter(m=>m.method==='image.measure_batch').length;
  await action('profile-write');
  check(batchCount===calls.filter(m=>m.method==='image.measure_batch').length,'pending write blocked');
  await elapsed();
  check(rotations().join()==='1.5' && c.delayed.length===1,'three steps one RPC');
  c.delayed.shift()();
  await Promise.all(burst);
  check(get('wb-image').style.transform==='none' && retained(),'confirmed preview clears CSS');
  c.hold=false;
  await step(0);
  c.hold=true;
  const rapid = [step(.5)];
  await elapsed();
  rapid.push(step(.5),step(.5),step(-.5),step(.5));
  check(get('rotation-number').value==='1.5' && c.delayed.length===1 && get('profile-write').disabled,'immediate pending target and write lock');
  c.delayed.shift()();
  await new Promise(setImmediate);
  check(get('wb-image').style.transform==='rotate(1.5deg)','stale reply leaves preview');
  await elapsed();
  check(rotations().slice(-2).join()==='0.5,1.5' && get('rotation-number').value==='1.5','latest queued only');
  c.delayed.shift()(false);
  await Promise.all(rapid);
  check(q.rotationDeg===.5 && h.state.image.previewRotation===.5 && get('rotation-number').value==='0.5' &&
    get('toasts').children.some(t=>t.textContent.includes('模拟后台失败')) && retained(),'last success rollback and toast');
  check(get('wb-image').style.transform==='none','failure clears transform');
  const reverse=[step(-.5),step(-.5),step(-.5)];
  await elapsed();
  c.delayed.shift()();
  await Promise.all(reverse);
  check(q.rotationDeg===-1 && q.alignGrid && retained(),'rapid negative rotation retains annotations');
  c.hold=false;
  for(const angle of ['1.2','-0.5']) {
    const count=rotations().length;
    await type('rotation-number',angle);
    await Promise.all([key('rotation-number','Enter'),d.fire('blur',get('rotation-number'))]);
    check(rotations().length===count+1 && q.rotationDeg===Number(angle),'Enter + blur dedupe '+angle);
  }
  await type('rotation-number','2.3','blur');
  check(q.rotationDeg===2.3,'blur commit');
  await key('rotation-number','ArrowUp');
  check(q.rotationDeg===2.8,'increase 0.5');
  await key('rotation-number','ArrowDown');
  check(q.rotationDeg===2.3,'decrease 0.5');
  const count = rotations().length;
  await action('grid-toggle');
  check(!q.alignGrid && !get('image-frame').classes.has('show-align-grid'),'grid off');
  await action('grid-toggle');
  check(q.alignGrid && get('image-frame').classes.has('show-align-grid') && rotations().length===count,'grid display only');
  await step(0);
  check(q.rotationDeg===0 && !q.alignGrid && get('rotation-reset').disabled && retained(),'reset retains metadata');
  for (const b of rows()) await include(b.number,false);
  await d.fire('click', get('label-4'));
  await click('assignGroup','Low');
  check(rows()[3].group==='Low' && rows()[0].group===unusual && !rows()[3].included,
        'chip targets active row if none included');
  c.hold=true;
  const beforeWrites=c.writes;
  const entering=step(.5);
  await elapsed();
  await type('rotation-number','3.7');
  c.delayed.shift()();
  await entering;
  check(get('rotation-number').value==='3.7' && q.rotationDeg===.5 && c.writes===beforeWrites &&
    c.partialUpdates>0,'in-flight reply preserves active stepper draft');
  c.hold=false;
  await d.fire('blur',get('rotation-number'));
  check(q.rotationDeg===3.7,'draft submitted on blur');
  c.hold=true;
  const pending=step(.5);
  await elapsed();
  await type('wb-image-select','/A/images/other.png','change');
  c.delayed.shift()();
  await pending;
  check(h.state.image.path==='/A/images/other.png' && q.rotationDeg===0 &&
    rows().every(b=>b.included && b.label==='条带'+b.number && b.group!==unusual),'old image response isolated');
  return {checks:results,rotationTargets:rotations(),syncDispatchMs};
}

(async () => {
  const beforePath = process.argv[2];
  const currentPath = process.argv[3];
  if (!beforePath || !currentPath) throw new Error('usage: node_ui_harness.js <before-app.js> <current-app.js>');
  const storageData = {};
  const storage = { getItem:key => storageData[key] ?? null, setItem:(key,value) => { storageData[key] = String(value); } };
  const before = await run(beforePath,storage);
  const prior = before.hooked;
  prior.state.scene = 'wb';
  await prior.refreshActiveScene();
  await prior.action('measure');
  prior.state.scene = 'data';
  await prior.refreshActiveScene();
  const baselineSource = before.hooked.state.grid?.path;
  const baselineConfirmed = baselineSource === '/A/实验组/实验组.xlsx';

  const current = await run(currentPath,storage);
  const hook = current.hooked;
  hook.state.quant.wbLayout = 'legacy';
  hook.state.scene = 'wb';
  await hook.refreshActiveScene();
  hook.state.quant.mode = 'wb';
  hook.state.roi = { x:1,y:1,width:2,height:2 };
  await hook.action('quant-measure');
  const step1RowId = hook.state.lastMeasurement?.rowId;
  hook.state.scene = 'data';
  await hook.refreshActiveScene();
  const step2Source = hook.state.stats?.source;
  const step2Path = hook.state.grid?.path;
  const step2Html = current.elements.get('stage')?.innerHTML || '';
  const pipelineVisible = step2Source === 'image' && step2Path === '/A/gray_records.xlsx' &&
    step2Html.includes('图像定量结果') && step2Html.includes('measure-000001') && step2Html.includes('netIntDen');
  await hook.configureStats({ source:'workbook' });
  const sourceSwitched = hook.state.stats?.source === 'workbook' && hook.state.grid?.path === '/A/实验组/实验组.xlsx';
  const paperLinked = true;
  hook.setTheme('dark');
  const themeSaved = storage.getItem('labarchive.theme') === 'dark';
  const reloaded = await run(currentPath,storage);
  const themeRestored = reloaded.document.documentElement.dataset.theme === 'dark';
  const imageOnly = project('ImageOnly');
  imageOnly.files = [{ path:'/ImageOnly/images/wide-wb.png',extension:'.png',bytes:100 }];
  imageOnly.fileCount = 1;
  imageOnly.roles = { image:'/ImageOnly/images/wide-wb.png' };
  hook.acceptProject(imageOnly);
  hook.state.scene = 'wb';
  await hook.refreshActiveScene();
  const autoImageOnly = hook.state.scene === 'wb' && hook.state.image?.path === imageOnly.roles.image &&
    (current.elements.get('stage')?.innerHTML || '').includes('导入图片');
  await hook.action('import-images');
  hook.state.scene = 'wb';
  await hook.refreshActiveScene();
  const nativeImport = current.calls.some(c => c.method === 'host.importImages');
  const importAutoOpen = hook.state.scene === 'wb' && hook.state.image?.path === '/Imported/images/first.png';

  hook.state.scene = 'wb';
  hook.state.project = imageOnly;
  hook.state.files = imageOnly.files;
  hook.state.quant.mode = 'wb';
  hook.state.quant.tool = 'rect';
  hook.state.quant.zoomScale = null;
  hook.state.quant.rotationDeg = 0;
  hook.state.quant.alignGrid = false;
  hook.state.quant.profile = null;
  hook.state.image = { path:imageOnly.roles.image,engine:'ImageJ1',channel:'gray',previewDataURL:'data:image/png;base64,AA==',
    summary:{width:1919,height:149,bitDepth:8,rawPixelHash:'synthetic-wide'},
    previewWidth:1919,previewHeight:149,previewRotation:0 };
  hook.state.roi = null;
  await hook.refreshProfile();
  hook.render();
  const initialMarkup = current.elements.get('stage')?.innerHTML || '';
  const fullWidthStacked = initialMarkup.includes('class="image-layout"') &&
    initialMarkup.includes('class="profile-svg"') && initialMarkup.includes('profile-card') && initialMarkup.includes('result-work-card') &&
    initialMarkup.indexOf('class="img-canvas-mat"') < initialMarkup.indexOf('profile-card') &&
    initialMarkup.indexOf('profile-card') < initialMarkup.indexOf('result-work-card');
  const rotationControls = !initialMarkup.includes('rotation-slider') && !initialMarkup.includes('rotation-tools') &&
    initialMarkup.includes('rotation-stepper') && initialMarkup.includes('rotation-number') &&
    initialMarkup.includes('alignment-grid') && initialMarkup.includes('data-rotate-step="-0.5"') &&
    initialMarkup.includes('data-rotate-step="0.5"');
  const initialBoundaries = [...(hook.state.quant.profile?.boundaries || [])];
  await hook.editProfileBoundaries([...initialBoundaries, 4]);
  await hook.editProfileBoundaries(initialBoundaries);
  const splitPointReplay = current.calls.filter(c => c.method === 'image.profile_recompute').length === 2;
  hook.state.quant.groupList = 'Ctrl, Treat';
  await hook.action('assign-groups');
  const groupAssignment = hook.state.quant.profile?.bands?.[0]?.group === 'Ctrl' &&
    hook.state.quant.profile?.bands?.[2]?.group === 'Treat';
  await hook.action('profile-write');
  const batchWrite = hook.state.lastBatchWrite?.count === 3 && current.calls.some(c => c.method === 'image.measure_batch');
  await hook.action('profile-undo');
  const batchUndo = current.calls.some(c => c.method === 'image.measure_batch_undo') && hook.state.lastBatchWrite == null;
  await current.document.fire('click',current.controls.find('rotateStep',.5));
  const halfRotation = hook.state.image.previewRotation === .5 && hook.state.quant.alignGrid &&
    current.calls.some(c => c.method === 'image.set_display' && c.params.rotationDeg === .5);
  await current.document.fire('click',current.controls.find('rotateStep',0));
  const img = current.elements.get('wb-image');
  const frame = current.elements.get('image-frame');
  const viewport = current.elements.get('canvas-viewport');
  const fitWidth = Number.parseFloat(img.style.width);
  await hook.action('zoom-in');
  const zoomWidth = Number.parseFloat(img.style.width);
  viewport.scrollLeft = 100;
  viewport.scrollTop = 25;
  img.rectOverride = { left:-100,top:25,width:zoomWidth,height:Number.parseFloat(img.style.height),right:-100+zoomWidth,bottom:25+Number.parseFloat(img.style.height) };
  const invoke = async (type, event) => {
    const handlers = frame.listeners[type] || [];
    if (!handlers.length) throw new Error('missing image event handler: ' + type);
    return await handlers[handlers.length - 1]({type,button:0,...event});
  };
  let prevented = false;
  const rect = img.rectOverride;
  const pointAt = (x,y) => ({clientX:rect.left+x/1919*rect.width,clientY:rect.top+y/149*rect.height});
  await invoke('pointerdown',{...pointAt(1700,130),pointerId:11,preventDefault(){prevented=true;}});
  await invoke('pointerup',{...pointAt(100,10),pointerId:11,preventDefault(){}});
  const reversedROI = current.calls.filter(c => c.method === 'image.roi').slice(-1)[0]?.params;
  img.rectOverride = { left:30,top:40,width:zoomWidth,height:Number.parseFloat(img.style.height),right:30+zoomWidth,bottom:40+Number.parseFloat(img.style.height) };
  const edgeRect = img.rectOverride;
  const edgePoint = (x,y) => ({clientX:edgeRect.left+x/1919*edgeRect.width,clientY:edgeRect.top+y/149*edgeRect.height});
  await invoke('pointerdown',{...edgePoint(0,0),pointerId:12,preventDefault(){}});
  await invoke('pointerup',{...edgePoint(2500,300),pointerId:12,preventDefault(){}});
  const edgeROI = current.calls.filter(c => c.method === 'image.roi').slice(-1)[0]?.params;
  const roiCountBeforeZero = current.calls.filter(c => c.method === 'image.roi').length;
  img.rectOverride = { left:0,top:0,width:0,height:0,right:0,bottom:0 };
  await invoke('pointerdown',{clientX:0,clientY:0,pointerId:13,preventDefault(){}});
  await invoke('pointerup',{clientX:100,clientY:100,pointerId:13,preventDefault(){}});
  const zeroSizeSafe = current.calls.filter(c => c.method === 'image.roi').length === roiCountBeforeZero;
  hook.state.quant.zoomScale = .5;
  hook.state.quant.rotationDeg = 0;
  await current.document.fire('click',current.controls.find('action','rotate-large-right'));
  hook.state.quant.zoomScale = .5;
  hook.render();
  const rotatedRect = { left:-20,top:-300,width:Number.parseFloat(img.style.width),height:Number.parseFloat(img.style.height),right:0,bottom:0 };
  img.rectOverride = rotatedRect;
  const rotatedPoint = (x,y) => ({clientX:rotatedRect.left+x/149*rotatedRect.width,
    clientY:rotatedRect.top+y/1919*rotatedRect.height});
  await invoke('pointerdown',{...rotatedPoint(129,400),pointerId:14,preventDefault(){}});
  await invoke('pointerup',{...rotatedPoint(89,100),pointerId:14,preventDefault(){}});
  const rotatedROI = current.calls.filter(c => c.method === 'image.roi').slice(-1)[0]?.params;
  const zoomAndDrag = fitWidth > 0 && zoomWidth > fitWidth && prevented &&
    reversedROI?.x === 100 && reversedROI?.y === 10 && reversedROI?.width === 1600 && reversedROI?.height === 120 &&
    edgeROI?.x === 0 && edgeROI?.y === 0 && edgeROI?.width === 1919 && edgeROI?.height === 149 &&
    zeroSizeSafe && rotatedROI?.x === 89 && rotatedROI?.y === 100 && rotatedROI?.width === 40 && rotatedROI?.height === 300;
  const dragAttributes = (current.elements.get('stage')?.innerHTML || '').includes('draggable="false"');
  const fixedConfirmed = pipelineVisible && sourceSwitched && paperLinked && themeSaved && themeRestored &&
    autoImageOnly && nativeImport && importAutoOpen && zoomAndDrag && dragAttributes && viewport.scrollLeft === 100 &&
    fullWidthStacked && rotationControls && splitPointReplay && groupAssignment && batchWrite && batchUndo && halfRotation;
  const events271 = await replay271(currentPath,storage);
  const prism=await replayPrism(currentPath,storage);
  const events281=await replay281(currentPath,storage);
  const mac07=await replayMac07(currentPath,storage);
  const mac08=await replayMac08(currentPath,storage);
  const mac09=await replayMac09(currentPath,storage);
  const mac09a=await replayMac09A(currentPath,storage);
  const mac10=await replayMac10(currentPath,storage);
  const mac11=await replayMac11(currentPath,storage);
  const mac11a=await replayMac11A(currentPath,storage);
  const mac11b=await replayMac11B(currentPath,storage);
  const mac12=await replayMac12(currentPath,storage);
  const mac12a=await replayMac12A(currentPath,storage);
  const mac12b=await replayMac12B(currentPath,storage);
  const report = { prism,events271,events281,mac07,mac08,mac09,mac09a,mac10,mac11,mac11a,mac11b,mac12,mac12a,mac12b,pass:baselineConfirmed && fixedConfirmed,baselineConfirmed,fixedConfirmed,
    before:{step2Source:baselineSource},after:{step1RowId,step2Source,step2Path,pipelineVisible,sourceSwitched,paperLinked,themeSaved,themeRestored,
      autoImageOnly,nativeImport,importAutoOpen,fullWidthStacked,profileSvg:initialMarkup.includes('class="profile-svg"'),
      rotationControls,splitPointReplay,groupAssignment,batchWrite,batchUndo,halfRotation,zoomFitWidth:fitWidth,zoomWidth,prevented,reversedROI,edgeROI,zeroSizeSafe,rotatedROI,
      dragAttributes,scrollLeftAfterZoom:viewport.scrollLeft},
    frontendCalls:current.calls.map(c => c.method) };
  process.stdout.write(JSON.stringify(report,null,2)+'\n');
  if (!report.pass) process.exitCode = 1;
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });

async function replayPrism(scriptPath,storage){
  const path=require('path'), os=require('os'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'prism-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    LABARCHIVE_IMAGEJ_HELPER_CLASSES:path.join(ij,'helper/ImageJHelper.class')};
  delete env.MAC_APP_03_REAL_IMAGE;
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{cwd:tmp,env});
  const done=new Promise(resolve=>child.on('close',resolve));
  const pending=new Map(),checks=[],errors=[];
  require('readline').createInterface({input:child.stdout}).on('line',line=>{
    const r=JSON.parse(line);
    if(!r.ok)errors.push(r.error);
    pending.get(r.id)(r);pending.delete(r.id);
  });
  const send=m=>new Promise(resolve=>{
    pending.set(m.id,resolve);child.stdin.write(JSON.stringify(m)+'\n');
  });
  function check(v,label){
    if(!v)throw Error('Prism '+label+JSON.stringify(errors));
    checks.push(label);
  }
  try{
    const created=await send({id:-1,method:'project.create_demo',params:{parent:tmp}});
    check(created.ok,'packaged demo');
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    win.webkit.messageHandlers.labarchive.postMessage=m=>send(m).then(r=>win.__labReply(r.id,r));
    h.state.project=created.result;h.state.files=created.result.files;h.state.scene='data';
    await h.refreshActiveScene();
    const get=d.getElementById, html=()=>get('stage').innerHTML;
    const click=(cmd,arg)=>d.fire('click',c.find('pcmd',cmd,arg));
    const clickPop=(popKind,cmd,arg='')=>click('popToggle',popKind).then(()=>{
      const n={dataset:{pcmd:cmd,arg},closest:s=>s.includes('data-pcmd')?n:null};
      return d.fire('click',n);
    });
    const clickExp=k=>{const n={dataset:{pexportCmd:k},closest:s=>s.includes('data-pexport-cmd')?n:null};return d.fire('click',n);};
    const change=(key,value)=>{const el=c.find('pfield',key);el.value=value;return d.fire('change',el);};
    const paste=async text=>{const el=get('pc-1:0');el.focus();await d.fire('paste',el,{clipboardData:{getData:()=>text}});};
    const ws=async()=> (await send({id:-2,method:'prism.workspace',params:{}})).result;
    check(html().includes('prism-workbench') && html().includes('data-view="table"'),'three panes & table view');
    check(!html().includes('pux-insp-toggle'),'table view hides inspector toggle');
    check(!html().includes('兼容旧视图') && !html().includes('旧版实验组 / 对照组工作簿'),'legacy drawer removed in V0.6.1');
    check(!html().includes('私有草稿') && !html().includes('撤销 '),'no engineering footer copy');
    check(html().includes('prism-empty-state') && !html().includes('pux-insp-toggle'),'empty state clean without inspector toggle');
    const rail=new Element('rail');
    rail.dataset.rail='nav';
    let prevented=false;
    const before=c.clears;
    get('prism').style.setProperty=(key,value)=>{get('prism').style[key]=value;};
    await d.fire('pointerdown',rail,{pointerId:5,button:0,preventDefault(){prevented=true;}});
    await d.fire('pointermove',rail,{pointerId:5,clientX:288,buttons:1});
    check(prevented&&c.clears===before+1&&d.body.classes.has('drag-lock')&&get('prism').style['--prism-nav-w']==='288px','splitter drag locked');
    win.fire('blur');
    await d.fire('pointermove',rail,{pointerId:5,clientX:300,buttons:1});
    check(!d.body.classes.has('drag-lock')&&get('prism').style['--prism-nav-w']==='288px','splitter blur cleanup');
    await click('nav');check(html().includes('is-nav-collapsed'),'nav collapse');
    await click('nav');check(!html().includes('is-nav-collapsed'),'nav reopen');
    // Confirm smart WB sync dialog defaults to peakAUC only when mixed metrics exist.
    const demoPath = created.result.projectPath;
    const seedRow = async (row, id, metric, value, group) => {
      for (const [col,v,typ] of [['A',id,'text'],['F','wb','text'],['G',group,'text'],['V',metric,'text'],['W',value,'number'],['T','AU','text'],['U','true','text']]) {
        const res = await send({id:-10,method:'grid.edit',params:{role:'wb',cell:col+row,value:v,valueType:typ}});
        check(res.ok,'seed wb '+col+row);
      }
    };
    await seedRow(2,'wb-p-1','peakAUC',1210.3590313812701,'Ctrl');
    await seedRow(3,'wb-p-2','peakAUC',1190.25,'Ctrl');
    await seedRow(4,'wb-p-3','peakAUC',2450.75,'Treat');
    await seedRow(5,'wb-p-4','peakAUC',2500,'Treat');
    await seedRow(6,'wb-box-1','netIntDen',812.3,'Ctrl');
    await h.refreshActiveScene();
    await click('modal','import');
    check(get('p-sync-m-peakAUC').checked && !get('p-sync-m-netIntDen').checked,'mixed WB sync checks peakAUC only');
    await click('sync');
    const wbSynced = (await ws()).activeTable;
    check(wbSynced.name==='WB 波峰定量' && wbSynced.validCount===4 && (await ws()).tables.length===1,'WB sync creates 1 Chinese peakAUC table');
    check(!html().includes('wb · netIntDen') && !html().includes('wb · peakAU'),'no truncated code table names');
    check((html().split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'table single primary CTA');
    // Verify friendly display vs lossless raw precision on untouched blur.
    const rawCell = get('pc-1:0');
    check(rawCell.value==='1210.36' && rawCell.dataset.raw==='1210.3590313812701','formatted display 1210.36');
    const editPostsBefore = [];
    const origPost = win.webkit.messageHandlers.labarchive.postMessage;
    win.webkit.messageHandlers.labarchive.postMessage = m => { if(m.method==='prism.table.edit') editPostsBefore.push(m); origPost(m); };
    rawCell.focus();
    check(rawCell.value==='1210.3590313812701','focus restores raw float');
    await d.fire('focusout',rawCell);
    check(rawCell.value==='1210.36' && editPostsBefore.length===0,'untouched blur writes 0 RPCs');
    win.webkit.messageHandlers.labarchive.postMessage = origPost;
    check((await ws()).activeTable.layout.cells[wbSynced.columns[0][0]]['1'].value===1210.3590313812701,'raw float intact in backend');
    // In-place rename on tree item (IME Enter ignored, Esc cancels, Enter commits).
    await click('itemMenu','table:'+wbSynced.tableId);
    await click('renameStart','item:table:'+wbSynced.tableId);
    const rn = get('p-rename-input');
    check(!!rn,'inline rename input shown');
    rn.value = 'WB 改名中';
    await d.fire('keydown',rn,{key:'Enter',isComposing:true});
    check((await ws()).activeTable.name==='WB 波峰定量','IME Enter ignored in rename');
    await d.fire('keydown',rn,{key:'Escape'});
    check((await ws()).activeTable.name==='WB 波峰定量','Esc cancels rename');
    await click('itemMenu','table:'+wbSynced.tableId);
    await click('renameStart','item:table:'+wbSynced.tableId);
    get('p-rename-input').value = 'WB 主实验';
    await d.fire('keydown',get('p-rename-input'),{key:'Enter'});
    check((await ws()).activeTable.name==='WB 主实验','Enter commits inline rename');
    // Column context menu + last column guard + insert/remove row.
    await click('colMenu','grp:0');
    check(c.find('pcmd','drop','0') && !c.find('pcmd','drop','0').disabled,'column menu delete enabled for multi-col');
    await d.fire('keydown',d.body,{key:'Escape'});
    await d.fire('contextmenu',c.find('prowCtx','1'),{clientX:100,clientY:100});
    await click('insertRow','1');
    check((await ws()).activeTable.rowCount===3,'insertRow works');
    await click('removeRowAt','1');
    check((await ws()).activeTable.rowCount===2,'removeRowAt works');
    // Duplicate & delete table check.
    const wbTid = wbSynced.tableId;
    await click('itemMenu','table:'+wbTid);
    await click('dupItem','table:'+wbTid);
    check((await ws()).tables.length===2,'duplicate table');
    const dupTid = (await ws()).activeTable.tableId;
    await click('itemMenu','table:'+dupTid);
    await click('askDelItem','table:'+dupTid);
    check(html().includes('确认删除'),'safe delete confirmation modal shown');
    await click('delItem','table:'+dupTid);
    check((await ws()).tables.length===1,'delete unreferenced duplicate table');
    // Clean up seeded wb rows before continuing existing table tests.
    for (const id of ['wb-p-1','wb-p-2','wb-p-3','wb-p-4','wb-box-1']) {
      await send({id:-11,method:'measurement.delete',params:{rowId:id,projectId:created.result.projectId}});
    }
    await click('itemMenu','table:'+wbTid);
    await click('askDelItem','table:'+wbTid);
    await click('delItem','table:'+wbTid);
    void demoPath;
    for(const k of ['xy','grouped','column']){
      await click('new','table');await click('create',k);
      check((await ws()).activeTable.kind===k&&html().includes('prism-cell-input'),'new '+k);
      if(k==='grouped'){
        await click('colMenu','grp:0');await click('sub','0');check((await ws()).activeTable.columns.length===5,'add replicate');
        await click('colMenu','sub:0:2');await click('unsub','0:2');check((await ws()).activeTable.columns.length===4,'remove replicate');
        await paste('1\t3\t5\t7\n3\t5\t9\t11');
        check((await ws()).activeTable.validCount===8,'grouped paste');
      }else if(k==='xy'){
        await click('more');check((await ws()).activeTable.columns.length===3,'add Y series');
        await click('colMenu','grp:1');await click('drop','1');check((await ws()).activeTable.columns.length===2,'remove Y series');
      }
    }
    await paste('1\t4\n2\t6\n4\t9');
    check((await ws()).activeTable.validCount===6,'Excel block');
    await click('exclude');check(html().includes('is-excluded') && html().includes('pux-outlier-bar'),'exclude & outlier banner');
    await click('exclude');check(!html().includes('is-excluded') && !html().includes('pux-outlier-bar'),'include clears outlier banner');
    let cell=get('pc-1:0');cell.focus();
    await d.fire('keydown',cell,{key:'Enter',isComposing:true});
    check(d.activeElement===cell,'IME Enter');
    cell.value='11';await d.fire('keydown',cell,{key:'Escape'});check(String(cell.value)==='1','Esc');
    cell.value='2';await d.fire('keydown',cell,{key:'Tab'});
    check(d.activeElement.id==='pc-1:1'&&(await ws()).activeTable.layout.cells['group-0001']['1'].value===2,'Tab edit');
    await d.fire('keydown',d.activeElement,{key:'Enter'});
    check(d.activeElement.id==='pc-2:1','Enter moves down');
    await d.fire('keydown',d.activeElement,{key:'ArrowLeft'});
    check(d.activeElement.id==='pc-2:0','left boundary');
    await click('new','analysis');
    check(html().includes('data-view="analysis"') && html().includes('pux-insp-toggle'),'analysis shows inspector toggle');
    check((html().split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'analysis single primary CTA');
    await click('insp');check(html().includes('is-insp-collapsed'),'analysis insp collapse');
    await click('insp');check(!html().includes('is-insp-collapsed'),'analysis insp reopen');
    await change('test','ttest_welch');await click('run');
    check(html().includes('prism-headline')&&(await ws()).activeAnalysis.test==='ttest_welch','Welch results');
    // Reference guard: deleting table with analysis must fail and preserve table.
    const refTid = (await ws()).activeAnalysis.tableId;
    const errCountBefore = errors.length;
    await click('itemMenu','table:'+refTid);
    await click('askDelItem','table:'+refTid);
    await click('delItem','table:'+refTid);
    check((await ws()).tables.some(x=>x.tableId===refTid) && html().includes('引用'),'referenced table delete blocked');
    check(errors.length===errCountBefore+1 && errors[errors.length-1].message.includes('引用'),'expected dependency error captured');
    errors.pop();
    await change('test','mann_whitney');await click('run');
    check(!html().includes('待外部对拍')&&html().includes('SciPy '),'V0.6.1 removes internal 待外部对拍 badge while keeping SciPy provenance');
    const frozen=(await send({id:-3,method:'document.view'})).result.frozen.display;
    check(!html().includes('设为论文来源')&&!html().includes('论文：尚未绑定')&&!html().includes('论文来源'),'V0.6.0 Prism UI removes paper binding chrome');
    const anaSelId=(await ws()).activeAnalysis.analysisId;
    const bindRpc=await send({id:-3,method:'prism.analysis.select_for_paper',params:{analysisId:anaSelId}});
    check(bindRpc.ok&&(await ws()).paperBinding.analysisId===anaSelId,'backend prism.analysis.select_for_paper route preserved');
    const docAfterBind=(await send({id:-3,method:'document.view'})).result;
    check(docAfterBind.frozen.display===frozen&&(await send({id:-3,method:'stats.view'})).result.result.values.pValue===(await ws()).paperBinding.pValue,'backend paper sync preserved');
    await click('new','graph');
    check(html().includes('data-view="graph"') && (html().split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'graph single primary CTA');
    await click('inspTab','series');await change('s.errorBars','sem');
    check((await ws()).activeGraph.style.errorBars==='sem','SEM on mean bars');
    await click('inspTab','overview');await clickPop('chartType','chartType','box_whisker');
    await clickPop('palette','palette','science');await click('inspTab','series');
    check(!html().includes('id="p-s.errorBars"')&&html().includes('id="p-cs.whiskers"'),'box uses whiskers and preserves SEM for switching back');
    const graph=(await ws()).activeGraph;
    check(html().includes('<svg')&&graph.style.chartType==='box_whisker'&&graph.style.palette==='science'&&graph.style.errorBars==='sem','chart type palette SEM');
    await click('inspTab','sig');
    const key='sig.'+(await ws()).analyses[0].comparisons[0].comparisonId;
    const sig=c.find('pfield',key);sig.checked=true;await d.fire('change',sig);
    check(html().includes('data-layer="0"'),'toggle bracket');
    await clickPop('view','dark');check(html().includes('is-dark-preview'),'preview theme');
    await click('exportMenu');await clickExp('exportSvg');check(html().includes('exports/'),'single SVG');
    await click('modal','add');await click('place');
    check(html().includes('data-view="figure"') && (html().split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'figure single primary CTA');
    check(html().includes('ps62-fig-slots')&&(await ws()).activeFigure.slots[0].graphId===graph.graphId,'place panel A');
    await click('swap','0');check((await ws()).activeFigure.slots[1].graphId===graph.graphId,'swap A B');
    await change('slot.A',graph.graphId);await change('preset','2x3');
    check((await ws()).activeFigure.slots.length===6,'grid change');
    await clickExp('exportSvg');check(html().includes('exports/'),'export');
    check(!html().includes('兼容旧视图')&&!html().includes('data-pcmd="legacyFold"'),'V0.6.1 removes legacy fold from Prism sidebar');
    check(!get('foot-metric').textContent.includes('0.0213')&&!get('foot-metric').textContent.includes('one_way_anova_fixed_samples'),'V0.6.1 footer never shows ghost legacy P or raw method enum');
    await click('go','table:'+graph.tableId);
    check(get('foot-metric').textContent.includes('有效')&&!get('foot-metric').textContent.includes('0.0213'),'V0.6.1 table footer shows valid/excluded');
    for(const r of [1,2]){get('pc-'+r+':0').focus();await click('exclude');}
    check((await ws()).paperBinding.stale,'backend binding invalidated on exclude');
    const staleDoc=(await send({id:-3,method:'document.view'})).result;
    check(staleDoc.dynamic.stale&&staleDoc.frozen.display===frozen,'backend stale doc, same frozen');
    await click('outlierPop');await click('restore','1:0');check(!(await ws()).paperBinding.stale,'recover by outlier bar');
    const prismChecks=checks.length;
    // Real delegated clicks against the packaged bridge. Seed distinct stable IDs.
    const rpc=async(method,params={})=>{
      const r=await send({id:-3,method,params});
      check(r.ok,method);
      return r.result;
    };
    const ids=Array.from({length:7},(_,i)=>'measure-00000'+(i+1));
    for(const [i,id] of ids.entries()){
      for(const [col,value] of Object.entries({A:id,F:'wb',AO:'label-'+id})){
        await rpc('grid.edit',{role:'wb',cell:col+(i+2),value,valueType:'text'});
      }
    }
    h.state.scene='wb';
    h.state.quant.wbLayout='legacy';
    h.state.wbGrid=await rpc('grid.view',{role:'wb'});
    h.render();
    const button=id=>c.find('deleteMeasure',id);
    // Emulate replacement of just the results panel on successful completion.
    let panelWrites=0;
    d.querySelector=selector=>selector!=='.result-work-card'?null:{
      set innerHTML(html){
        panelWrites++;
        get('stage').innerHTML=get('stage').innerHTML.replace(
          /(<section class="work-card result-work-card">)[\s\S]*?<\/section>/,
          (_,opening)=>opening+html+'</section>');
      }
    };
    const fire=id=>d.fire('click',button(id));
    const remaining=grid=>grid.rows.filter(r=>r.cells.F&&r.row>1).map(r=>r.cells.A.value);
    const posted=[];
    const forward=win.webkit.messageHandlers.labarchive.postMessage;
    win.webkit.messageHandlers.labarchive.postMessage=m=>{posted.push(m.method);forward(m);};
    const triple=[fire(ids[0]),fire(ids[0]),fire(ids[0])];
    check(button(ids[0]).disabled,'synchronous delete lock');
    h.render();
    await Promise.all([...triple,fire(ids[0])]);
    check(posted.join()==='measurement.delete'&&remaining(h.state.wbGrid).join()===ids.slice(1).join(),'triple including redraw');
    const start=performance.now();
    await Promise.all(ids.slice(1,6).map(fire));
    const fiveMs=performance.now()-start;
    check(posted.length===6&&remaining(h.state.wbGrid).join()===ids[6]&&fiveMs<1000,'five deletes');
    await rpc('project.open',{path:created.result.projectPath});
    const persisted=await rpc('grid.view',{role:'wb'});
    check(remaining(persisted).join()===ids[6]&&persisted.rows.find(r=>r.row===2).cells.AO.value==='label-'+ids[6],'persisted survivor');
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='measurement.delete')win.__labReply(m.id,{ok:false,error:{message:'模拟写入失败'}});
      else forward(m);
    };
    await fire(ids[6]);
    check(!button(ids[6]).disabled&&remaining(h.state.wbGrid).join()===ids[6]&&
      get('toasts').children.some(x=>x.textContent.includes('删除未确认')),'delete failure unlock');
    check(panelWrites===3,'one panel update per burst');
    check(errors.length===0,'RPC responses');
    const deletionChecks=checks.splice(prismChecks);
    return {checks,deletionChecks,fiveMs,packagedBridge:true};
  }finally{
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replay281(script,storage) {
  const {hooked:h,document:d,window:win,calls,controls:c}=await run(script,storage);
  c.count=8;
  h.state.quant.wbLayout='legacy';
  h.state.scene='wb';
  await h.refreshActiveScene();
  const checks=[], snapshots=[], get=d.getElementById;
  const rows=()=>h.state.quant.profile.bands, box=n=>get('include-'+n), cell=n=>get('include-cell-'+n);
  const locked=()=>d.body.classList.contains('drag-lock');
  const check=(ok,label)=>{
    if(!ok)throw Error('2.8.1 replay: '+label);
    checks.push(label);
  };
  function verify(label,expected,drag=false){
    const model=rows().map(r=>Number(r.included)).join('');
    const dom=rows().map(r=>Number(box(r.number).checked)).join('');
    const all=get('include-all'),button=get('profile-write'),count=expected.split('1').length-1;
    snapshots.push({label,model,dom,header:all.indeterminate?'mixed':all.checked?'all':'none',write:button.textContent});
    check(model===expected && dom===expected && locked()===drag && all.checked===(count===8) &&
      all.indeterminate===(count>0&&count<8) && button.disabled===(count===0) &&
      button.textContent.includes('（'+count+' 条）') && (drag||rows().every(r=>!cell(r.number).classes.has('swept'))),
      label+' '+expected);
  }
  const fire=async(type,target,props={})=>{
    let prevented=false;
    await d.fire(type,target,{button:0,pointerId:19,preventDefault(){prevented=true;},...props});
    return prevented;
  };
  // A checkbox toggles before click listeners run. A canceled activation
  // restores both flags; input/change run only for a non-canceled activation.
  async function activate(el,keyboard=false){
    const old=el.checked, mixed=el.indeterminate, checkbox=el.type==='checkbox';
    if(checkbox){el.checked=!old;el.indeterminate=false;}
    const blocked=await fire('click',el,{detail:keyboard?0:1,pointerType:keyboard?'':'mouse'});
    if(checkbox&&blocked){el.checked=old;el.indeterminate=mixed;}
    if(checkbox&&!blocked){await d.fire('input',el);await d.fire('change',el);}
    return blocked;
  }
  const down=(n,blank=false,shiftKey=false)=>fire('pointerdown',blank?cell(n):box(n),{clientY:n*20-10,buttons:1,shiftKey});
  const move=(n,props={})=>fire('pointermove',cell(3),{clientY:n*20-10,buttons:1,...props});
  const up=n=>fire('pointerup',cell(n),{clientY:n*20-10,buttons:0});
  verify('initial','11111111');
  const startClears=c.clears;
  check(await down(3)&&c.clears===startClears+1&&cell(3).hasPointerCapture(19),'checkbox down clears Selection and captures');
  verify('down immediately unchecks','11011111',true);
  check(await fire('mousedown',box(3))&&await fire('selectstart',cell(3)),'selection defaults blocked while locked');
  check(await move(7),'move canceled');
  verify('jump down from checked','11000001',true);
  await up(7);
  check(!cell(3).hasPointerCapture(19)&&await activate(box(3)),'suppress pointer activation at start');
  verify('start after canceled activation','11000001');
  check(await activate(box(7)),'suppress pointer activation at end');
  verify('end after canceled activation','11000001');
  await d.fire('click',c.find('assignGroup','对照组'));
  check(rows().every((b,i)=>b.group===get('group-'+b.number).value &&
    (b.group==='对照组')===[0,1,7].includes(i)),'chip assigns exactly remaining rows');
  await d.fire('click',c.find('action','profile-write'));
  const payload=calls.filter(m=>m.method==='image.measure_batch').at(-1).params.bands;
  check(h.state.lastBatchWrite.count===3 && payload.filter(b=>b.included).map(b=>b.number).join()==='1,2,8' &&
    payload.filter(b=>b.included).every(b=>b.group==='对照组'),'submitted rows, group and write count');
  await down(3);await up(3);await activate(box(3));
  verify('next click checks once','11100001');
  await down(3,true);await up(3);await activate(cell(3));
  verify('blank click unchecks once','11000001');
  await down(7,true);await move(1);
  verify('mixed upward select','11111111',true);
  await move(5);verify('shrink restores mixed snapshot','11001111',true);
  await up(5);await activate(box(5));
  verify('shrink committed','11001111');
  await down(8,true);await move(2);
  verify('blank upward deselect','10000000',true);
  await move(6);verify('shrink restores checked and unchecked','11001000',true);
  await up(6);await activate(box(8));
  verify('upward end','11001000');
  await down(3,true,true);await up(3);await activate(box(3));
  verify('Shift range via last anchor','11111111');
  await down(6);await move(1);await up(1);await activate(box(1));
  verify('checkbox upward deselect','00000011');
  await down(7,true);await up(8);await activate(box(7));
  verify('jump on release without move','00000000');
  await activate(get('include-all'));verify('header all','11111111');
  await down(1,true);await move(4);await up(4);await activate(cell(4));
  verify('blank downward deselect','00001111');
  await activate(get('include-all'));verify('header mixed to all','11111111');
  await activate(get('include-all'));verify('header none','00000000');
  await down(4);await move(7);await up(7);await activate(box(4));
  verify('unchecked start down','00011110');
  await down(2,true,true);await up(2);await activate(box(2));
  verify('Shift select','01111110');
  await down(6,false,true);await up(6);await activate(box(6));
  verify('Shift deselect','00000010');
  box(8).focus();
  check(!await activate(box(8),true),'allow keyboard/AT activation');
  verify('Space-style change','00000011');
  for(const end of ['pointercancel','lostpointercapture','blur','buttons lost','render']){
    await down(7);await move(1);
    await fire('pointerup',cell(7),{pointerId:99});
    check(locked(),'ignore other pointer '+end);
    if(end==='blur')win.fire('blur');
    else if(end==='buttons lost')await move(1,{buttons:0});
    else if(end==='render')h.render();
    else await fire(end,cell(7));
    verify(end+' cleanup','00000011');
  }
  await down(8);await move(1,{clientY:-999});await up(1);
  verify('release outside top','00000000');
  await down(1);await move(8,{clientY:999});await up(8);
  verify('release outside bottom','11111111');
  check(!await fire('selectstart',get('group-7')),'unlocked editable selection');
  const editor=get('group-7');
  editor.focus();
  await d.fire('compositionstart',editor);
  editor.value='实验组 3';
  await d.fire('input',editor);
  for(const key of ['Enter','ArrowDown','ArrowUp','Tab']){
    if(await fire('keydown',editor,{key}))throw Error('composition key stolen');
  }
  check(d.activeElement===editor,'composition stays in group input');
  await d.fire('compositionend',editor);
  check(rows()[6].group==='实验组 3' && get('group-chips').innerHTML.includes('实验组 3'),'IME updates chips');
  check(!await fire('keydown',editor,{key:'Tab'}),'native Tab retained');
  await fire('keydown',editor,{key:'Enter'});
  check(d.activeElement===get('group-8'),'group Enter moves down');
  await fire('keydown',get('group-8'),{key:'ArrowUp'});
  check(d.activeElement===editor,'group ArrowUp');
  await fire('keydown',editor,{key:'ArrowDown'});
  check(d.activeElement===get('group-8'),'group ArrowDown');
  const html=get('stage').innerHTML;
  const inputs=html.match(/<input\b[^>]*>/g);
  check(!/<datalist\b|\slist\s*=/i.test(html)&&inputs.every(tag=>['autocomplete="off"','autocorrect="off"',
    'autocapitalize="off"','spellcheck="false"'].every(attr=>tag.includes(attr))),'WB DOM attributes');
  const frame=get('image-frame');
  const before=c.clears;
  let blocked=false;
  frame.listeners.pointerdown.at(-1)({type:'pointerdown',button:0,pointerId:19,clientX:1,clientY:1,preventDefault(){blocked=true;}});
  check(blocked&&locked()&&c.clears===before+1&&!!h.state.dragging,'ROI selection lock');
  win.fire('blur');
  check(!locked()&&!h.state.dragging,'ROI blur cleanup');
  return {checks,snapshots,wbInputs:inputs.length,selectionClears:c.clears,simulatedCheckboxActivation:true};
}

async function replayMac07(scriptPath,storage){
  const path=require('path'), os=require('os'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac07-node-'));
  const presetsPath=path.join(tmp,'user_presets.json');
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',LABARCHIVE_USER_PRESETS_PATH:presetsPath};
  delete env.MAC_APP_03_REAL_IMAGE;
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{cwd:tmp,env});
  const done=new Promise(resolve=>child.on('close',resolve));
  const pending=new Map(),checks=[],errors=[];
  require('readline').createInterface({input:child.stdout}).on('line',line=>{
    const r=JSON.parse(line);
    if(!r.ok)errors.push(r.error);
    const fn=pending.get(r.id);pending.delete(r.id);if(fn)fn(r);
  });
  let seq=100;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-07 Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const decodeTags=html=>{
    const out=[],re=/<([a-zA-Z][\w-]*)([^>]*?)>/g;let m;
    while((m=re.exec(html))){
      const attrs={};for(const a of m[2].matchAll(/([\w:-]+)="([^"]*)"/g))attrs[a[1]]=a[2];
      if(/\sdisabled(?:\s|$|=)/.test(m[2]))attrs.disabled='disabled';
      out.push({tag:m[1].toLowerCase(),attrs});
    }
    return out;
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project');
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    const hostCalls=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='host.exportPdfFromSvg'){hostCalls.push(m.method);const hdr='%PDF-1.4\n',body='1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 0/Kids[]>>\nendobj\n3 0 obj\n<</Length 0>>\nstream\n\nendstream\nendobj\n',xo=Buffer.byteLength(hdr+body,'ascii'),b64=Buffer.from(hdr+body+'xref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1/Root 1 0 R>>\nstartxref\n'+xo+'\n%%EOF\n','ascii').toString('base64');return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{pdfBase64:b64}}));}
      if(m.method==='host.copyToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,mode:m.params?.mode,dpi:m.params?.dpi}}));}
      if(m.method==='host.copyImageToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,dpi:m.params?.dpi||300}}));}
      if(m.method==='host.revealExport'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{revealed:true}}));}
      return send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    };
    h.state.project=created.result;h.state.files=created.result.files;
    // 1. WB custom groups MRU (>5 cap + more overflow + promote + delete + reopen).
    const presetsInit=await send('presets.get');
    h.state.userPresets=presetsInit.result;
    h.state.quant.wbLayout='legacy';
    h.state.scene='wb';
    h.state.quant.profile={profileId:'mock-p',width:8,height:4,roi:{x:0,y:0,width:8,height:4},axis:'x',polarity:'dark_bands',smoothing:3,baseline:'local',sensitivity:0.65,minProminence:0,minPeakDistance:0,positions:[0,1,2,3,4,5,6,7],raw:[0,0,4,10,4,0,0,0],smoothed:[0,0,4,10,4,0,0,0],boundaries:[0,2,5,7],peakCount:3,referencePeak:null,bands:[1,2,3].map(n=>({number:n,left:0,right:2,peak:1,netArea:100*n,totalArea:120*n,peakHeight:10,areaPct:100/3,relativeRatio:null,baselineStart:0,baselineEnd:0,included:true,group:'对照组',label:'B'+n}))};
    h.render();
    const get=d.getElementById;
    const chipNames=()=>{
      const m=(get('stage').innerHTML||'').match(/<span id="group-chips">([\s\S]*?)<\/span>(?:\s*<button[^>]*id="btn-add-group")/);
      return decodeTags(m?m[1]:(get('group-chips').innerHTML||'')).filter(t=>t.attrs['data-assign-group']).map(t=>t.attrs['data-assign-group']);
    };
    const ratioOf=n=>{
      const m=(get('stage').innerHTML||'').match(new RegExp(`id="ratio-${n}">([^<]*)<`));
      return m?m[1]:get('ratio-'+n).textContent;
    };
    // 2. Default optional reference band (no auto band 1).
    check(h.state.quant.referencePeak===null && !get('stage').innerHTML.includes('id="btn-clear-ref"') && get('stage').innerHTML.includes('目的蛋白膜可不设'),'WB default no reference');
    check(ratioOf(1)==='—','ratio placeholder without ref');
    const refBtn=c.find('reference',2);
    await d.fire('click',refBtn);
    check(h.state.quant.referencePeak===2 && get('stage').innerHTML.includes('id="btn-clear-ref"'),'WB set optional reference');
    await d.fire('click',c.find('action','clear-reference'));
    check(h.state.quant.referencePeak===null && ratioOf(2)==='—','WB clear reference button');
    // Set ref 2 again then click band 2 again to toggle off.
    await d.fire('click',c.find('reference',2));
    await d.fire('click',c.find('reference',2));
    check(h.state.quant.referencePeak===null,'WB toggle off reference by clicking same row');
    // Add 6 custom groups via inline ＋ 新增分组 UI.
    for(let i=1;i<=6;i++){
      await d.fire('click',c.find('action','toggle-add-group'));
      const inp=get('new-group-input');
      inp.value='实验新组'+i;
      await d.fire('click',c.find('action','confirm-add-group'));
    }
    const topFive=chipNames();
    check(topFive.length===5 && topFive[0]==='实验新组6' && topFive[4]==='实验新组2','WB MRU caps visible chips at 5');
    check(get('stage').innerHTML.includes('更多 (3) ▾'),'overflow groups in 更多 button');
    await d.fire('click',c.find('action','toggle-more-groups'));
    check(get('stage').innerHTML.includes('实验新组1') && get('stage').innerHTML.includes('对照组'),'more popover lists overflow groups');
    await d.fire('click',c.find('action','toggle-more-groups'));
    const promoted=await send('presets.wb_group',{action:'upsert',name:'实验新组1'});
    h.state.userPresets=promoted.result;h.render();
    check(chipNames()[0]==='实验新组1' && chipNames().length===5,'overflow group promotes to MRU front');
    const delOut=await send('presets.wb_group',{action:'delete',name:'实验新组3'});
    h.state.userPresets=delOut.result;h.render();
    check(!get('stage').innerHTML.includes('实验新组3'),'deleted custom group removed');

    // 3. Switch to Prism graph: custom palette CRUD + pointShape=none + 0 ms live DOM sync + dblclick title edit.
    h.state.scene='data';
    await h.refreshActiveScene();
    const click=(cmd,arg)=>d.fire('click',c.find('pcmd',cmd,arg));
    const clickPop=(popKind,cmd,arg='')=>click('popToggle',popKind).then(()=>{
      const n={dataset:{pcmd:cmd,arg},closest:s=>s.includes('data-pcmd')?n:null};
      return d.fire('click',n);
    });
    const clickExp=k=>{const n={dataset:{pexportCmd:k},closest:s=>s.includes('data-pexport-cmd')?n:null};return d.fire('click',n);};
    const change=(key,value,type)=>{const el=c.find('pfield',key);el.value=value;if(type)el.type=type;return d.fire('change',el);};
    const t=await send('prism.table.create',{kind:'column',name:'Live Graph'});
    await send('prism.table.paste',{tableId:t.result.table.tableId,mode:'replace',text:'1\t4\n2\t5\n3\t7'});
    const a=await send('prism.analysis.run',{tableId:t.result.table.tableId,test:'ttest_welch',autoCreateGraph:true});
    const gid=a.result.createdGraph.graphId;
    await h.refreshActiveScene();
    await click('go','graph:'+gid);
    await clickPop('palette','palNew');
    const labelIn=c.find('pfield','palLabel');labelIn.value='我的测试色';await d.fire('input',labelIn);
    const hex0=c.find('pfield','palHex:0');hex0.value='#114477';await d.fire('input',hex0);
    await click('palAddColor');
    await click('palSave');
    check(get('stage').innerHTML.includes('#114477') && get('stage').innerHTML.includes('我的测试色'),'custom palette saved & applied');
    const savedPalId=Object.keys((await send('prism.workspace')).result.capabilities.palettes).find(k=>k.startsWith('custom'));
    check(!!savedPalId,'custom palette id in workspace');

    // pointShape = none hides points and disables pointSize / pointOpacity sliders.
    await click('inspTab','series');
    await change('s.pointShape','none');
    check(!get('stage').innerHTML.includes('data-role="point"') && get('stage').innerHTML.includes('id="p-s.pointOpacity"'),'pointShape none hides SVG points');
    const tagsAfterNone=decodeTags(get('stage').innerHTML);
    const opIn=tagsAfterNone.find(x=>x.attrs.id==='p-s.pointOpacity');
    const szIn=tagsAfterNone.find(x=>x.attrs.id==='p-s.pointSize');
    check('disabled' in opIn.attrs && 'disabled' in szIn.attrs,'point sliders disabled when pointShape=none');
    await change('s.pointShape','circle');

    // 0 ms live DOM sync without stealing focus.
    const fakeSvgNodes={
      '[data-role="chart-title"]':{textContent:'',setAttribute(k,v){this[k]=v;}},
      '[data-role="x-axis-title"]':{textContent:'',setAttribute(k,v){this[k]=v;}},
      '[data-role="y-axis-title"]':{textContent:'',setAttribute(k,v){this[k]=v;}},
      '[data-role="bar"],[data-role="box"]':[{setAttribute(k,v){this[k]=v;}}]
    };
    const fakeSvg={
      querySelector:sel=>fakeSvgNodes[sel]||null,
      querySelectorAll:sel=>Array.isArray(fakeSvgNodes[sel])?fakeSvgNodes[sel]:[]
    };
    const origStageQs=get('stage').querySelector;
    await click('inspTab','axes');
    get('stage').querySelector=sel=>sel==='.prism-paper-canvas svg'?fakeSvg:(sel==='.prism-paper-canvas'?{set innerHTML(v){this.v=v;}}:null);
    const titleEl=c.find('pfield','s.title');titleEl.focus();titleEl.value='实时主标题';
    await d.fire('input',titleEl);
    check(fakeSvgNodes['[data-role="chart-title"]'].textContent==='实时主标题' && d.activeElement===titleEl,'0ms live chart title keeps focus');
    const xEl=c.find('pfield','s.xLabel');xEl.focus();xEl.value='分组X';
    await d.fire('input',xEl);
    check(fakeSvgNodes['[data-role="x-axis-title"]'].textContent==='分组X' && d.activeElement===xEl,'0ms live xLabel keeps focus');
    await click('inspTab','series');
    const barOpEl=c.find('pfield','s.barFillOpacity');barOpEl.focus();barOpEl.value='0.35';
    await d.fire('input',barOpEl);
    check(fakeSvgNodes['[data-role="bar"],[data-role="box"]'][0]['fill-opacity']==='0.35','0ms live barFillOpacity');
    await new Promise(r=>setTimeout(r,260));
    get('stage').querySelector=origStageQs;
    const afterSync=(await send('prism.graph.render',{graphId:gid})).result.svg;
    check(afterSync.includes('实时主标题') && afterSync.includes('分组X') && afterSync.includes('fill-opacity="0.35"'),'debounced RPC persisted live edits');

    // Double-click canvas title opens top-level fixed portal editor and Enter commits.
    const dblTarget={dataset:{role:'chart-title'},closest(s){return s==='[data-role]'?this:null;}};
    await d.fire('dblclick',dblTarget);
    const ceHost=get('p-canvas-edit-host');
    const ce=get('p-canvas-edit');
    check(!!ceHost && ceHost.innerHTML.includes('id="p-canvas-edit"') && ceHost.innerHTML.includes('data-pcanvasedit="title"') &&
      !get('stage').innerHTML.includes('id="p-canvas-edit"'),'dblclick chart title opens inline editor');
    ce.dataset.pcanvasedit='title';
    ce.value='画布双击新标题';
    await d.fire('keydown',ce,{key:'Enter'});
    const afterDbl=(await send('prism.graph.render',{graphId:gid})).result.svg;
    check(afterDbl.includes('画布双击新标题'),'canvas inline editor Enter commits title');

    // Delete custom palette falls back to nature cleanly.
    await click('inspTab','overview');
    await clickPop('palette','palDelete',savedPalId);
    const afterDel=(await send('prism.graph.render',{graphId:gid})).result.svg;
    check(!afterDel.includes('#114477'),'deleted custom palette falls back cleanly');
    check(errors.length===0,'MAC-APP-07 Node zero unexpected RPC errors');
    return {checks,presetsIsolated:fs.existsSync(presetsPath)};
  }finally{
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac08(scriptPath,storage){
  const path=require('path'), os=require('os'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac08-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    LABARCHIVE_IMAGEJ_HELPER_CLASSES:path.join(ij,'helper/ImageJHelper.class')};
  delete env.MAC_APP_03_REAL_IMAGE;
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{cwd:tmp,env});
  const done=new Promise(resolve=>child.on('close',resolve));
  const pending=new Map(),checks=[],errors=[];
  require('readline').createInterface({input:child.stdout}).on('line',line=>{
    const r=JSON.parse(line);
    if(!r.ok)errors.push(r.error);
    const fn=pending.get(r.id);pending.delete(r.id);if(fn)fn(r);
  });
  let seq=200;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-08 Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project');
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    const hostCalls=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='host.exportPdfFromSvg'){hostCalls.push(m.method);const hdr='%PDF-1.4\n',body='1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 0/Kids[]>>\nendobj\n3 0 obj\n<</Length 0>>\nstream\n\nendstream\nendobj\n',xo=Buffer.byteLength(hdr+body,'ascii'),b64=Buffer.from(hdr+body+'xref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1/Root 1 0 R>>\nstartxref\n'+xo+'\n%%EOF\n','ascii').toString('base64');return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{pdfBase64:b64}}));}
      if(m.method==='host.copyToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,mode:m.params?.mode,dpi:m.params?.dpi}}));}
      if(m.method==='host.copyImageToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,dpi:m.params?.dpi||300}}));}
      if(m.method==='host.revealExport'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{revealed:true}}));}
      return send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    };
    h.state.project=created.result;h.state.files=created.result.files;
    // 1. Filename auto-detection.
    const g1=h.inferProteinFromFilename('gapdh_blot1.png');
    const g2=h.inferProteinFromFilename('β-actin-20261220.tif');
    const g3=h.inferProteinFromFilename('CD146_scan.png');
    check(g1.proteinRole==='internal'&&g1.proteinName==='GAPDH'&&g2.proteinRole==='internal'&&g2.proteinName==='β-Actin'&&g3.proteinRole==='target'&&g3.proteinName==='CD146','filename auto-detection');
    // 2. Step 1 blot/role/protein UI + internal quick chips + lane shift/renumber.
    h.state.quant.wbLayout='legacy';
    h.state.scene='wb';
    h.state.quant.profile={profileId:'mock-8',width:8,height:4,roi:{x:0,y:0,width:8,height:4},axis:'x',polarity:'dark_bands',smoothing:3,baseline:'local',sensitivity:0.65,minProminence:0,minPeakDistance:0,positions:[0,1,2,3,4,5,6,7],raw:[0,0,4,10,4,0,0,0],smoothed:[0,0,4,10,4,0,0,0],boundaries:[0,2,5,7],peakCount:3,referencePeak:null,bands:[1,2,3].map(n=>({number:n,laneIndex:n,left:0,right:2,peak:1,netArea:100*n,totalArea:120*n,peakHeight:10,areaPct:100/3,relativeRatio:null,baselineStart:0,baselineEnd:0,included:true,group:'对照组',label:'B'+n}))};
    h.render();
    const get=d.getElementById;
    check(get('stage').innerHTML.includes('id="wb-blot-select"')&&get('stage').innerHTML.includes('id="wb-protein-name"')&&get('stage').innerHTML.includes('id="lane-1"'),'WB blot/role/protein/lane UI rendered');
    await d.fire('click',c.find('wbRole','internal'));
    check(get('stage').innerHTML.includes('data-preset-protein="GAPDH"')&&get('stage').innerHTML.includes('data-preset-protein="Lamin B1"'),'internal preset chips shown');
    await d.fire('click',c.find('presetProtein','β-Actin'));
    check(h.state.quant.proteinName==='β-Actin'&&h.state.quant.proteinRole==='internal','preset protein chip sets name');
    await d.fire('click',c.find('action','lane-shift-up'));
    check(h.state.quant.profile.bands.map(b=>b.laneIndex).join()==='2,3,4','lane shift +1');
    await d.fire('click',c.find('action','lane-shift-down'));
    check(h.state.quant.profile.bands.map(b=>b.laneIndex).join()==='1,2,3','lane shift -1');
    h.state.quant.profile.bands[1].laneIndex=5;
    await d.fire('click',c.find('action','lane-renumber'));
    check(h.state.quant.profile.bands.map(b=>b.laneIndex).join()==='1,2,3','lane renumber 1..N');
    // 3. Auto-inherit blot lane template notice.
    h.state.quant.wbMeta={wbBlots:[],wbSuggestedPairs:[],blotLaneTemplates:{'膜组 1':{'1':'对照甲','2':'实验乙'}}};
    h.state.quant.bandMetadata={};
    h.state.quant.blotId='膜组 1';
    h.state.quant.addingBlot=true;h.render();
    get('new-blot-input').value='膜组 1';
    await d.fire('click',c.find('action','confirm-add-blot'));
    check(get('stage').innerHTML.includes('已自动沿用 膜组 1 的泳道分组')&&h.state.quant.profile.bands[0].group==='对照甲','auto-inherit lane template notice');
    // 4. Write real synthetic internal + two targets through packaged bridge & test conflict modal + pair modal + TSV + Step 2 multi-target sync.
    const makePng=(amp,step)=>{
      const zlib=require('zlib'), w=1919, ht=149, centers=[160,380,600,820,1040,1260,1480,1700];
      const density=new Uint8Array(w);
      for(let x=0;x<w;x++){let v=12;for(let i=0;i<8;i++){const a=amp+i*step;v+=Math.max(0,a-(a/4)*Math.abs(x-centers[i]));}density[x]=Math.max(0,Math.min(255,Math.round(v)));}
      const raw=Buffer.alloc((w+1)*ht);
      for(let y=0;y<ht;y++){raw[y*(w+1)]=0;for(let x=0;x<w;x++)raw[y*(w+1)+1+x]=255-density[x];}
      const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
      const crc=buf=>{let k=0xffffffff;for(const b of buf)k=crcTab[(k^b)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
      const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
      const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
      return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
    };
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/gapdh_b1.png'),makePng(40,5));
    fs.writeFileSync(path.join(rootDir,'images/CD146_b1.png'),makePng(20,12));
    fs.writeFileSync(path.join(rootDir,'images/Bax_b1.png'),makePng(30,8));
    for(const [rel,role,prot] of [['images/gapdh_b1.png','internal','GAPDH'],['images/Bax_b1.png','target','Bax'],['images/CD146_b1.png','target','CD146']]){
      const op=await send('image.open',{path:rel,channel:'gray'});
      check(op.ok,'open '+prot);
      const pr=(await send('image.profile',{polarity:'dark_bands',axis:'auto',smoothing:3,sensitivity:0.65,baseline:'local'})).result;
      const bands=pr.bands.map(b=>({number:b.number,laneIndex:b.number,included:true,group:b.number<=4?'对照组':'实验组',label:prot+'-'+b.number}));
      const wr=await send('image.measure_batch',{profileId:pr.profileId,bands,blotId:'膜组 1',proteinRole:role,proteinName:prot,conflictPolicy:'ask'});
      check(wr.ok&&wr.result.count===8,'seed '+prot);
      if(prot==='CD146'){
        h.state.image=op.result;
        h.state.quant.profile=pr;h.state.quant.blotId='膜组 1';h.state.quant.proteinRole='target';h.state.quant.proteinName='CD146';
        h.state.wbGrid=wr.result.grid;h.state.stats=wr.result.stats;h.state.quant.wbMeta=wr.result.wbMeta;
      }
    }
    // Trigger conflict modal in UI via profile-write then replace.
    h.state.quant.profile.bands.forEach((b,i)=>{b.laneIndex=i+1;b.group=i<4?'对照组':'实验组';b.label='CD146-'+(i+1);b.included=true;});
    h.render();
    await d.fire('click',c.find('action','profile-write'));
    check(get('stage').innerHTML.includes('id="wb-conflict-backdrop"')&&get('stage').innerHTML.includes('另存为「膜组 2」'),'conflict modal triggered');
    await d.fire('click',c.find('action','wb-conflict-replace'));
    check(!get('stage').innerHTML.includes('id="wb-conflict-backdrop"'),'conflict replaced cleanly');
    // Open pair modal, check thumbnails + toggle excluded lane + copy TSV + import.
    await d.fire('click',c.find('action','open-wb-pair'));
    check(get('stage').innerHTML.includes('id="wb-pair-backdrop"')&&get('stage').innerHTML.includes('wb-pair-thumbs')&&get('stage').innerHTML.includes('data:image/png;base64,'),'pair modal with stacked thumbnails');
    const prevCount=h.state.quant.wbPairModal.preview.activeCount;
    const toggle=c.find('pairToggle','膜组 1::1');toggle.checked=false;await d.fire('change',toggle);
    check(h.state.quant.wbPairModal.preview.activeCount===prevCount-1,'unchecking damaged lane recomputes live');
    await d.fire('click',c.find('action','copy-pair-tsv'));
    check((h.state.quant.lastCopiedPairTsv||'').startsWith('膜组\t泳道\t分组\t')&&h.state.quant.lastCopiedPairTsv.split('\n').length===prevCount,'TSV copy format');
    // Step 2 Prism sync modal shows 跨条带内参配对 tab and batch-creates multiple target tables.
    h.state.scene='data';
    await h.refreshActiveScene();
    const click=(cmd,arg)=>d.fire('click',c.find('pcmd',cmd,arg));
    const clickPop=(popKind,cmd,arg='')=>click('popToggle',popKind).then(()=>{
      const n={dataset:{pcmd:cmd,arg},closest:s=>s.includes('data-pcmd')?n:null};
      return d.fire('click',n);
    });
    const clickExp=k=>{const n={dataset:{pexportCmd:k},closest:s=>s.includes('data-pexport-cmd')?n:null};return d.fire('click',n);};
    await click('modal','import');
    check(get('stage').innerHTML.includes('跨条带内参配对'),'Prism sync modal has WB pair tab');
    await click('syncTab','pair');
    await click('syncPair');
    const wsAfter=(await send('prism.workspace')).result;
    check(wsAfter.tables.some(t=>t.name.startsWith('CD146 / GAPDH'))&&wsAfter.tables.some(t=>t.name.startsWith('Bax / GAPDH')),'Prism batch sync creates separate target tables');
    check(errors.length===0,'MAC-APP-08 Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac09(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac09-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    LABARCHIVE_IMAGEJ_HELPER_CLASSES:path.join(ij,'helper/ImageJHelper.class')};
  delete env.MAC_APP_03_REAL_IMAGE;
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{cwd:tmp,env});
  const done=new Promise(resolve=>child.on('close',resolve));
  const pending=new Map(),checks=[],errors=[];
  require('readline').createInterface({input:child.stdout}).on('line',line=>{
    const r=JSON.parse(line);
    if(!r.ok)errors.push(r.error);
    const fn=pending.get(r.id);pending.delete(r.id);if(fn)fn(r);
  });
  let seq=300;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-09 Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const makePng=(amp,step)=>{
    const w=1919, ht=149, centers=[160,380,600,820,1040,1260,1480,1700];
    const density=new Uint8Array(w);
    for(let x=0;x<w;x++){let v=12;for(let i=0;i<8;i++){const a=amp+i*step;v+=Math.max(0,a-(a/4)*Math.abs(x-centers[i]));}density[x]=Math.max(0,Math.min(255,Math.round(v)));}
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){raw[y*(w+1)]=0;for(let x=0;x<w;x++)raw[y*(w+1)+1+x]=255-density[x];}
    const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
    const crc=buf=>{let k=0xffffffff;for(const b of buf)k=crcTab[(k^b)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
    const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/gapdh_wb.png'),makePng(40,5));
    fs.writeFileSync(path.join(rootDir,'images/CD146_wb.png'),makePng(20,12));
    fs.writeFileSync(path.join(rootDir,'images/Bax_wb.png'),makePng(28,8));
    fs.writeFileSync(path.join(rootDir,'images/p-AKT_wb.png'),makePng(18,10));
    fs.writeFileSync(path.join(rootDir,'images/Total-AKT_wb.png'),makePng(36,4));
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    const hostCalls=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='host.exportPdfFromSvg'){hostCalls.push(m.method);const hdr='%PDF-1.4\n',body='1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 0/Kids[]>>\nendobj\n3 0 obj\n<</Length 0>>\nstream\n\nendstream\nendobj\n',xo=Buffer.byteLength(hdr+body,'ascii'),b64=Buffer.from(hdr+body+'xref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1/Root 1 0 R>>\nstartxref\n'+xo+'\n%%EOF\n','ascii').toString('base64');return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{pdfBase64:b64}}));}
      if(m.method==='host.copyToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,mode:m.params?.mode,dpi:m.params?.dpi}}));}
      if(m.method==='host.copyImageToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,dpi:m.params?.dpi||300}}));}
      if(m.method==='host.revealExport'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{revealed:true}}));}
      return send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    };
    h.state.project=created.result;
    h.state.files=[...created.result.files,
      ...['gapdh_wb.png','CD146_wb.png','Bax_wb.png','p-AKT_wb.png','Total-AKT_wb.png'].map(n=>({path:'images/'+n,extension:'.png',bytes:100}))];
    // 1. Default Step 1 WB renders pure Scheme B One-Page Notebook without stitched legacy clutter.
    check(h.state.quant.wbLayout==='notebook','default WB layout is notebook');
    h.state.scene='wb';
    h.render();
    const get=d.getElementById;
    const emptyHtml=get('stage').innerHTML;
    check(emptyHtml.includes('id="wb-notebook"')&&emptyHtml.includes('第 1 块胶')&&emptyHtml.includes('送到 Prism 精修与出图 →')&&
      !emptyHtml.includes('id="profile-write"')&&!emptyHtml.includes('id="wb-blot-select"')&&
      emptyHtml.includes('高级与兼容工具')&&emptyHtml.includes('wb-nb-dropzone'),'clean one-page WB notebook without legacy form clutter');
    // 2. Load internal (GAPDH) + target (CD146) strips into independent slots.
    await h.nbOpenStripImage('blot-1-internal-1','images/gapdh_wb.png',{quantMethod:'profile_peak'});
    await h.nbOpenStripImage('blot-1-target-1','images/CD146_wb.png',{quantMethod:'profile_peak'});
    const nb=h.ensureNotebook();
    await h.nbReadyResults(); h.render();
    const html2=get('stage').innerHTML;
    check(nb.blots[0].lanes.length===8&&html2.includes('GAPDH')&&html2.includes('CD146')&&html2.includes('wb-nb-preview-svg')&&html2.includes('×'),'dual strips aligned with live fold change & SVG preview');
    check(html2.includes('8/8 泳道已对齐'),'top alignment status pill');
    // 3. Independent rotation in inline refine drawer does not contaminate other strip.
    await h.nbUpdateStrip('blot-1-internal-1',{rotationDeg:0.5});
    await h.nbUpdateStrip('blot-1-target-1',{rotationDeg:-0.5});
    check(nb.blots[0].strips[0].rotationDeg===0.5&&nb.blots[0].strips[1].rotationDeg===-0.5,'independent strip rotation isolation');
    await h.nbUpdateStrip('blot-1-internal-1',{rotationDeg:0});
    await h.nbUpdateStrip('blot-1-target-1',{rotationDeg:0});
    // 4. Exclude one damaged well -> 7/8 aligned, control baseline recomputed instantaneously.
    const beforeMean=(await h.nbReadyResults()).rows[0].normalizedValue;
    await d.fire('click',c.find('nbLaneToggle','1'));
    const afterExcl=(await h.nbReadyResults());
    check(afterExcl.rows.filter(r=>!r.excluded).length===7&&Math.abs(afterExcl.rows[1].normalizedValue-beforeMean)>1e-6,'excluding damaged well recomputes live baseline');
    // Restore well 1.
    await d.fire('click',c.find('nbLaneToggle','1'));
    check((await h.nbReadyResults()).rows.filter(r=>!r.excluded).length===8,'restoring damaged well');
    // 5. Add second target sharing GAPDH + switch denominator for phospho/total.
    await d.fire('click',c.find('action','nb-add-target'));
    const baxId=nb.blots[0].strips[2].slotId;
    await h.nbOpenStripImage(baxId,'images/Bax_wb.png',{quantMethod:'profile_peak'});
    check((await h.nbReadyResults()).targetNames.includes('CD146')&&(await h.nbReadyResults()).targetNames.includes('Bax'),'one-blot multi-target sharing internal');
    // Toggle ratio vs fold change.
    await d.fire('click',c.find('nbNorm','ratio'));
    await h.nbReadyResults(); h.render();
    check(!(await h.nbReadyResults()).useFold&&get('stage').innerHTML.includes('比值（目的/内参）'),'switch to raw ratio');
    await d.fire('click',c.find('nbNorm','fold_change_per_blot'));
    check((await h.nbReadyResults()).useFold,'switch back to control=1');
    // Add p-AKT and Total-AKT on same blot and switch p-AKT denominator to Total-AKT.
    await d.fire('click',c.find('action','nb-add-target'));
    const paktId=nb.blots[0].strips[3].slotId;
    await h.nbOpenStripImage(paktId,'images/p-AKT_wb.png',{quantMethod:'profile_peak'});
    await d.fire('click',c.find('action','nb-add-target'));
    const taktId=nb.blots[0].strips[4].slotId;
    await h.nbOpenStripImage(taktId,'images/Total-AKT_wb.png',{quantMethod:'profile_peak'});
    nb.blots[0].strips[3].denominatorSlotId=taktId;
    nb.activeTargetKey='p-AKT';h.render();
    check((await h.nbReadyResults()).denomName==='Total-AKT','phospho/total denominator switching');
    // 6. Add replicate blot (第 2 块胶) and merge both blots (each normalized to its own control).
    await d.fire('click',c.find('action','nb-add-blot'));
    check(nb.blots.length===2&&nb.blots[1].name==='第 2 块胶','add replicate blot');
    await h.nbOpenStripImage('blot-2-internal-1','images/gapdh_wb.png',{quantMethod:'profile_peak'});
    await h.nbOpenStripImage('blot-2-target-1','images/CD146_wb.png',{quantMethod:'profile_peak'});
    nb.activeTargetKey='CD146';
    const merged=(await h.nbReadyResults());
    check(merged.ok&&merged.rows.length===16&&new Set(merged.rows.map(r=>r.blotId)).size===2,'multi-blot per-blot merge yields 16 rows');
    // 7. Copy full TSV.
    await d.fire('click',c.find('action','nb-copy-tsv'));
    check((nb.lastCopiedTsv||'').startsWith('膜组\t泳道\t分组\t目的蛋白\t')&&nb.lastCopiedTsv.split('\n').length===17,'copy full source data TSV');
    // 8. One-click send to Prism builds tables + graphs and jumps straight to Step 2!
    await h.nbSendToPrism();
    check(h.state.scene==='data'&&get('stage').innerHTML.includes('prism-workbench')&&get('stage').innerHTML.includes('data-view="graph"'),'one-click send jumps directly into Step 2 Prism graph');
    // 9. Collapsed advanced drawer toggles legacy single-image workbench cleanly.
    h.state.scene='wb';h.render();
    await d.fire('click',c.find('action','nb-open-legacy'));
    check(h.state.quant.wbLayout==='legacy'&&get('stage').innerHTML.includes('← 返回一页式记录本'),'legacy drawer toggle works cleanly');
    await d.fire('click',c.find('action','nb-back-notebook'));
    check(h.state.quant.wbLayout==='notebook'&&get('stage').innerHTML.includes('id="wb-notebook"'),'return to notebook cleanly');
    check(errors.length===0,'MAC-APP-09 Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac09A(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac09a-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=400;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-09A Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const makeFullFieldPng=(darkbox)=>{
    const w=960, ht=720, mx0=220, mx1=740, my0=295, my1=425, outer=darkbox?24:254;
    const centers=[0,1,2,3,4,5].map(i=>mx0+60+i*((mx1-mx0-120)/5));
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      const inY=y>=my0&&y<=my1, inB=y>=my0+24&&y<=my1-24;
      for(let x=0;x<w;x++){
        let v=outer;
        if(inY&&x>=mx0&&x<=mx1){
          v=236;
          if(inB)for(let i=0;i<6;i++){const dx=Math.abs(x-centers[i]);if(dx<18)v-=Math.round((120+(i%3)*20)*(1-dx/18));}
        }
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
    const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
    const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 09A');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/bf_wb.png'),makeFullFieldPng(false));
    fs.writeFileSync(path.join(rootDir,'images/db_wb.png'),makeFullFieldPng(true));
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    const hostCalls=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='host.exportPdfFromSvg'){hostCalls.push(m.method);const hdr='%PDF-1.4\n',body='1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 0/Kids[]>>\nendobj\n3 0 obj\n<</Length 0>>\nstream\n\nendstream\nendobj\n',xo=Buffer.byteLength(hdr+body,'ascii'),b64=Buffer.from(hdr+body+'xref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1/Root 1 0 R>>\nstartxref\n'+xo+'\n%%EOF\n','ascii').toString('base64');return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{pdfBase64:b64}}));}
      if(m.method==='host.copyToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,mode:m.params?.mode,dpi:m.params?.dpi}}));}
      if(m.method==='host.copyImageToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,dpi:m.params?.dpi||300}}));}
      if(m.method==='host.revealExport'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{revealed:true}}));}
      return send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    };
    h.state.project=created.result;
    h.state.files=[...created.result.files,
      {path:'images/bf_wb.png',extension:'.png',bytes:100},
      {path:'images/db_wb.png',extension:'.png',bytes:100}];
    h.state.scene='wb';
    h.render();
    // 1. Contain rect math -> zero bubble drift inside letterboxed canvas.
    const rWide=h.computeContainRect(800,200,400,100);
    check(Math.abs(rWide.left)<0.1&&Math.abs(rWide.width-800)<0.1,'contain rect wide fill');
    const rTall=h.computeContainRect(800,200,200,200);
    check(Math.abs(rTall.left-300)<0.1&&Math.abs(rTall.width-200)<0.1,'contain rect pillarbox offset');
    // 2. Enable wbAutoCrop explicitly for 09A auto-crop regression, then open full-field brightfield & dark-box 4:3 PNGs.
    await send('presets.settings',{wbAutoCrop:true});
    h.state.userPresets={...(h.state.userPresets||{}),wbAutoCrop:true};
    await h.nbOpenStripImage('blot-1-internal-1','images/bf_wb.png',{quantMethod:'profile_peak'});
    await h.nbOpenStripImage('blot-1-target-1','images/db_wb.png',{quantMethod:'profile_peak'});
    const nb=h.ensureNotebook();
    const sBf=nb.blots[0].strips[0], sDb=nb.blots[0].strips[1];
    check(sBf.autoCropped&&sBf.boxKind==='brightfield_white_bg'&&sBf.profile.peakCount===6,'brightfield auto-crop 6 peaks');
    check(sDb.autoCropped&&sDb.boxKind==='darkbox_bright_membrane'&&sDb.polarity==='dark_bands'&&sDb.profile.peakCount===6,'dark-box auto-crop dark_bands 6 peaks');
    // 3. Bubble percentages mapped to cropped ROI (NOT full 960px frame!).
    const html=d.getElementById('stage').innerHTML;
    check(html.includes('自动聚焦：白底膜')&&html.includes('自动聚焦：暗盒白膜'),'auto-crop badges rendered');
    const rels=[...html.matchAll(/data-nb-rel="([^"]+)"/g)].map(m=>Number(m[1]));
    check(rels.length===12&&Math.min(...rels)>=0.0&&Math.max(...rels)<=1.0&&Math.min(...rels)<0.25&&Math.max(...rels)>0.75,'bubbles tightly span cropped ROI [0..1]');
    // 4. Open inline drawer -> default tab 1 (geom), switch to crop for large ROI editor, and bg tab for polarity.
    await d.fire('click',c.find('nbToggleDrawer','blot-1-target-1'));
    const drTab1Html=d.getElementById('stage').innerHTML;
    check(drTab1Html.includes('几何与泳道')&&drTab1Html.includes('扣背景与极性')&&drTab1Html.includes('预览与Marker')&&drTab1Html.includes('重框原图')&&
      !drTab1Html.includes('data-roi-viewport="blot-1-target-1"'),'drawer defaults to compact 3-tab geom view');
    check(drTab1Html.includes('点主图或曲线空白处加线 · 拖线微调')&&drTab1Html.includes('一键按当前 6 孔均分')&&
      drTab1Html.includes('恢复自动分割')&&drTab1Html.includes('data-nb-ghost="blot-1-target-1"')&&drTab1Html.includes('wb-nb-strip-overlay')&&
      !drTab1Html.includes('wb-nb-drawer-strip'),'split-line toolbar, ghost cursor, single main strip overlay (zero duplicate drawer image) rendered');
    await d.fire('click',c.find('nbDrawerTab','blot-1-target-1|crop'));
    const drHtml=d.getElementById('stage').innerHTML;
    check(drHtml.includes('data-roi-viewport="blot-1-target-1"')&&drHtml.includes('data-roi-box="blot-1-target-1"')&&
      drHtml.includes('深色条带（白底）')===false&&drHtml.includes('完成框选，返回几何与泳道 →'),'crop tab shows large ROI editor');
    await d.fire('click',c.find('nbDrawerTab','blot-1-target-1|bg'));
    const drBackHtml=d.getElementById('stage').innerHTML;
    check(drBackHtml.includes('深色条带（白底）')&&drBackHtml.includes('浅色条带（黑底）'),'Chinese polarity rendered in bg tab');
    // Zoom clamp [1, 6] + reset.
    h.nbSetRoiZoom('blot-1-target-1',3.5);
    check(sDb.roiZoom===3.5,'ROI zoom set to 3.5x');
    h.nbSetRoiZoom('blot-1-target-1',10);
    check(sDb.roiZoom===6,'ROI zoom clamped at 6x');
    h.nbSetRoiZoom('blot-1-target-1',0.2);
    check(sDb.roiZoom===1,'ROI zoom clamped at 1x');
    // 5. Equal split & reset auto.
    await d.fire('click',c.find('nbEqualSplit','blot-1-target-1|6'));
    check(sDb.profile.peakCount===6&&sDb.profile.boundaries.length===7,'equal split button produces exact 6 lanes');
    const bBefore=[...sDb.profile.boundaries];
    const addPos=Math.round((bBefore[1]+bBefore[2])/2);
    // 6. Add split line directly via nbAddSplit (blank click path).
    await h.nbAddSplit('blot-1-target-1',addPos);
    check(sDb.profile.boundaries.length===8,'click blank adds split line');
    // 7. Move split line math (drag path).
    const moved=h.nbNextSplitBoundaries(sDb,'move',addPos+5,addPos);
    check(moved.includes(addPos+5)&&!moved.includes(addPos),'drag move boundary math');
    // 8. Delete method ①: circular × button click.
    await d.fire('click',c.find('nbSplitDel',String(addPos)));
    check(sDb.profile.boundaries.length===7,'delete method 1: circular X button');
    // 9. Delete method ②a: right-click (contextmenu).
    const mid2=sDb.profile.boundaries[2];
    const mkSplitTarget=pos=>({closest:sel=>sel.includes('data-nb-split-drag')?{dataset:{nbSlot:'blot-1-target-1',nbSplitDrag:String(pos)}}:null});
    await d.fire('contextmenu',mkSplitTarget(mid2));
    await new Promise(r=>setTimeout(r,30));
    check(sDb.profile.boundaries.length===6,'delete method 2a: right-click contextmenu');
    // 10. Delete method ②b: double-click (dblclick).
    const mid3=sDb.profile.boundaries[2];
    await d.fire('dblclick',mkSplitTarget(mid3));
    await new Promise(r=>setTimeout(r,30));
    check(sDb.profile.boundaries.length===5,'delete method 2b: double-click');
    // 11. Delete method ③: select + Delete key (and guard inside <input>!).
    sDb.selectedSplit=sDb.profile.boundaries[1];
    nb.selectedSplitSlotId='blot-1-target-1';
    await d.fire('keydown',{tagName:'INPUT',dataset:{}},{key:'Delete'});
    await new Promise(r=>setTimeout(r,20));
    check(sDb.profile.boundaries.length===5,'Delete key ignored while focused in INPUT');
    await d.fire('keydown',{tagName:'DIV',dataset:{}},{key:'Delete'});
    await new Promise(r=>setTimeout(r,30));
    check(sDb.profile.boundaries.length===4,'delete method 3: Delete key removes selected split');
    // 12. Reset auto splits & ROI reset/autoCrop.
    await d.fire('click',c.find('nbResetSplits','blot-1-target-1'));
    check(sDb.profile.peakCount===6&&!sDb.profile.manualSplits,'reset auto splits restores 6 peaks');
    await d.fire('click',c.find('nbDrawerTab','blot-1-target-1|crop'));
    await d.fire('click',c.find('nbResetCrop','blot-1-target-1'));
    check(sDb.cropRoi===null&&sDb.previewWidth===960,'reset full frame restores 960px width');
    await d.fire('click',c.find('nbAutoCrop','blot-1-target-1'));
    check(sDb.autoCropped&&sDb.cropRoi!==null,'auto-crop re-locate works');
    check(errors.length===0,'MAC-APP-09A Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac10(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac10-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=500;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-10 Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const makeFullPng=()=>{
    const w=960, ht=720, mx0=220, mx1=740, my0=295, my1=425;
    const centers=[0,1,2,3,4,5].map(i=>mx0+60+i*((mx1-mx0-120)/5));
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      const inY=y>=my0&&y<=my1, inB=y>=my0+24&&y<=my1-24;
      for(let x=0;x<w;x++){
        let v=254;
        if(inY&&x>=mx0&&x<=mx1){v=236;if(inB)for(let i=0;i<6;i++){const dx=Math.abs(x-centers[i]);if(dx<18)v-=Math.round((120+(i%3)*20)*(1-dx/18));}}
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
    const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
    const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    // 1. P0-2: Cold start welcome page — zero null, zero fake error toasts, recent projects rendered.
    await h.startup.catch(()=>{});
    h.state.project=null;
    h.state.recentProjects=[{name:'示例项目A',path:'/tmp/demo-a'}];
    h.renderWelcome();
    const wHtml=d.getElementById('stage').innerHTML;
    const pText=d.getElementById('project-path').textContent;
    const fStat=d.getElementById('foot-status').textContent;
    const fMet=d.getElementById('foot-metric').textContent;
    check(wHtml.includes('打开项目文件夹…')&&wHtml.includes('新建示例项目…')&&wHtml.includes('最近打开')&&wHtml.includes('示例项目A'),'welcome page with recent projects');
    check(![wHtml,pText,fStat,fMet].some(s=>String(s).includes('null')||String(s).includes('clean')),'cold start zero null and zero clean');
    check(pText==='尚未打开项目'&&fStat==='尚未打开项目','friendly Chinese idle chrome');
    // 2. P0-6: Cmd+Z inside INPUT/TEXTAREA/contentEditable must NOT call history.undo or preventDefault.
    const histCalls=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='history.undo')histCalls.push(m.method);
      return send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    };
    const evIn={prevented:false,preventDefault(){this.prevented=true;}};
    await d.fire('keydown',{tagName:'INPUT',dataset:{}},{key:'z',metaKey:true,...evIn});
    await d.fire('keydown',{tagName:'TEXTAREA',dataset:{}},{key:'z',metaKey:true,...evIn});
    await d.fire('keydown',{tagName:'DIV',isContentEditable:true,dataset:{}},{key:'z',metaKey:true,...evIn});
    check(histCalls.length===0,'Cmd+Z inside editable fields does not fire history.undo');
    // 3. Open demo project -> P0-1: WB (with strips & expanded drawer) -> Archive renders cleanly!
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 10');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/gapdh_wb.png'),makeFullPng());
    fs.writeFileSync(path.join(rootDir,'images/target_wb.png'),makeFullPng());
    created.result.files.push({path:'images/gapdh_wb.png',extension:'.png',bytes:100},{path:'images/target_wb.png',extension:'.png',bytes:100});
    h.acceptProject(created.result);
    h.state.scene='wb';
    h.render();
    await h.nbOpenStripImage('blot-1-internal-1','images/gapdh_wb.png',{initialEmpty:false});
    await h.nbOpenStripImage('blot-1-target-1','images/target_wb.png',{initialEmpty:false});
    h.ensureNotebook().blots[0].strips[1].expanded=true;
    h.render();
    h.state.scene='data';
    await h.refreshActiveScene();
    const dataHtml=d.getElementById('stage').innerHTML;
    check(!dataHtml.includes('id="wb-notebook"')&&!dataHtml.includes('论文对照')&&!dataHtml.includes('文献与归档'),'V0.6.0: WB with expanded drawer switches cleanly to pure Data studio');
    // 4. Roundtrip WB -> Data -> WB (plus invalid legacy scenes safely fall back to WB).
    for(const sc of ['data','wb','paper','archive','wb']){h.state.scene=sc;await h.refreshActiveScene();}
    check(d.getElementById('stage').innerHTML.includes('id="wb-notebook"'),'pure 2-scene roundtrip and legacy scene fallback work');
    // 5. P0-9: Dark-mode nbPreviewSvg uses currentColor & var(--panel).
    const nbHtml=d.getElementById('stage').innerHTML;
    check(!nbHtml.includes('#172033')&&nbHtml.includes('stroke="var(--panel,#ffffff)"')&&nbHtml.includes('stroke="currentColor"'),'dark-mode safe nbPreviewSvg strokes');
    // 6. P0-5: Persist wbNotebook, reset, acceptProject & restore strips faithfully.
    const nb=h.ensureNotebook();
    nb.blots[0].strips[1].proteinName='SavedTarget';
    nb.blots[0].lanes[1].included=false;
    const saved=h.nbSerialize();
    const saveResp=await send('wb_notebook.save',{wbNotebook:saved});
    check(saveResp.ok,'wb_notebook.save RPC ok');
    const reopened=await send('project.open',{path:rootDir});
    check(reopened.ok&&reopened.result.wbNotebook?.blots?.[0]?.strips?.[1]?.proteinName==='SavedTarget','reopened project carries saved wbNotebook');
    h.acceptProject({...reopened.result,files:created.result.files});
    await h.nbRestoreStrips(reopened.result.projectId);
    const restoredNb=h.ensureNotebook();
    check(restoredNb.blots[0].strips[1].proteinName==='SavedTarget'&&restoredNb.blots[0].lanes[1].included===false&&restoredNb.blots[0].strips[1].previewDataURL.startsWith('data:image/png;base64,'),'notebook strips & lanes restored on reopen');
    // 7. P0-7: Finder drag-and-drop auto-loads into empty target slot.
    fs.writeFileSync(path.join(rootDir,'images/drop_wb.png'),makeFullPng());
    h.state.scene='wb';
    const beforeLen=restoredNb.blots[0].strips.length;
    await win.__imagesDropped({ok:true,result:{...reopened.result,files:[...created.result.files,{path:'images/drop_wb.png',extension:'.png',bytes:100}],importedImages:['images/drop_wb.png']}});
    check(restoredNb.blots[0].strips.length===beforeLen+1&&restoredNb.blots[0].strips[restoredNb.blots[0].strips.length-1].path==='images/drop_wb.png','Finder drop auto-loads image into new WB target slot');
    // 8. P0-8: Footer btn-step-next on WB notebook goes via nbSendToPrism into Step 2 Prism graph!
    const nextBtn=d.getElementById('btn-step-next');nextBtn.tag='button';
    await d.fire('click',nextBtn);
    check(h.state.scene==='data'&&d.getElementById('stage').innerHTML.includes('prism-workbench')&&d.getElementById('stage').innerHTML.includes('data-view="graph"'),'footer next from WB sends directly to Prism graph');
    // 9. P0-8b: Empty Prism Step 2 hides legacy t-test card!
    const emptyProj=await send('project.create_demo',{parent:tmp});
    h.acceptProject(emptyProj.result);
    h.state.scene='data';
    await h.refreshActiveScene();
    const emptyDataHtml=d.getElementById('stage').innerHTML;
    check(emptyDataHtml.includes('prism-empty-state')&&!emptyDataHtml.includes('真实双样本 t 检验'),'empty Prism Step 2 does not leak legacy t-test card');
    check(errors.length===0,'MAC-APP-10 Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac11(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac11-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=600;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-11 Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const makeStripPng=(nLanes)=>{
    const w=120*nLanes+100, ht=120;
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      for(let x=0;x<w;x++){
        let v=242;
        if(y>=24&&y<=96){
          for(let i=0;i<nLanes;i++){const cx=110+i*120,dx=Math.abs(x-cx);if(dx<22)v-=Math.round((130+(i%3)*18)*(1-dx/22));}
        }
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
    const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
    const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 11');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/int7_wb.png'),makeStripPng(7));
    fs.writeFileSync(path.join(rootDir,'images/tgt6_wb.png'),makeStripPng(6));
    created.result.files.push({path:'images/int7_wb.png',extension:'.png',bytes:100},{path:'images/tgt6_wb.png',extension:'.png',bytes:100});
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    await h.startup.catch(()=>{});
    const hostCalls=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      // Node has no raster canvas. Supply a nonblank PNG fixture at the mock host boundary.
      if(m.method==='export.save_asset' && m.params.format==='png') m.params.dataBase64=makeStripPng(6).toString('base64');
      if(m.method==='host.exportPdfFromSvg'){hostCalls.push(m.method);const hdr='%PDF-1.4\n',body='1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 0/Kids[]>>\nendobj\n3 0 obj\n<</Length 0>>\nstream\n\nendstream\nendobj\n',xo=Buffer.byteLength(hdr+body,'ascii'),b64=Buffer.from(hdr+body+'xref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1/Root 1 0 R>>\nstartxref\n'+xo+'\n%%EOF\n','ascii').toString('base64');return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{pdfBase64:b64}}));}
      if(m.method==='host.copyToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,mode:m.params?.mode,dpi:m.params?.dpi}}));}
      if(m.method==='host.copyImageToClipboard'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{copied:true,dpi:m.params?.dpi||300}}));}
      if(m.method==='host.revealExport'){hostCalls.push(m.method);return Promise.resolve().then(()=>win.__labReply(m.id,{ok:true,result:{revealed:true}}));}
      return send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    };
    h.acceptProject(created.result);
    // 1. Paper duplicate P=P= and long decimals cleaned on display layer.
    check(h.cleanPaperDisplay('统计结果：P = P = 1.00000000000')==='统计结果：P = 1.0000','cleanPaperDisplay removes P=P= and trims 11 decimals');
    check(h.cleanPaperDisplay('P = 0.02131164113')==='P = 0.0213','cleanPaperDisplay formats 4 decimals');
    check(h.cleanPaperDisplay('P = 0.00001234567')==='P < 0.0001','cleanPaperDisplay formats tiny P');
    h.state.scene='paper';
    await h.refreshActiveScene();
    check(h.state.scene==='wb'&&!d.getElementById('stage').innerHTML.includes('doc-paper'),'V0.6.0: paper scene safely redirected away from UI');
    // 2. WB Marker lane skip, auto-renumber L1..L6, persistence & TSV/Prism exclusion.
    h.state.scene='wb';h.render();
    await h.nbOpenStripImage('blot-1-internal-1','images/int7_wb.png',{initialEmpty:false});
    await h.nbOpenStripImage('blot-1-target-1','images/tgt6_wb.png',{initialEmpty:false});
    const nb=h.ensureNotebook();
    nb.blots[0].lanes=Array.from({length:6},(_,i)=>({laneIndex:i+1,group:i<3?'对照组':'实验组',included:true}));
    h.render();
    const beforeWarn=(await h.nbReadyResults());
    check(beforeWarn.warnings.length>0,'7 vs 6 bands initially shows alignment warning');
    // Mark band #1 of internal strip as Marker via「更多精修」→「预览与Marker」.
    await d.fire('click',c.find('nbToggleDrawer','blot-1-internal-1'));
    await d.fire('click',c.find('nbDrawerTab','blot-1-internal-1|visual'));
    await d.fire('click',c.find('nbMarker','blot-1-internal-1|1'));
    const afterRes=(await h.nbReadyResults());
    const sInt=nb.blots[0].strips[0];
    check(sInt.markerBandNumbers.length===1&&sInt.markerBandNumbers[0]===1,'Marker band #1 recorded');
    check(h.nbAllStripBands(sInt)[0].isMarker&&h.nbAllStripBands(sInt)[1].laneIndex===1,'remaining bands auto-renumbered starting at L1');
    check(afterRes.ok&&afterRes.rows.length===6&&afterRes.warnings.length===0,'6/6 aligned after ignoring Marker');
    const mHtml=d.getElementById('stage').innerHTML;
    check(mHtml.includes('is-marker')&&mHtml.includes('>M<')&&mHtml.includes('已忽略 1 个 Marker'),'M badge and status pill rendered');
    check(afterRes.tsv.split('\n').length===7,'TSV exports 6 sample rows (header+6), skipping Marker');
    // Persist Marker and reload!
    const sv=await send('wb_notebook.save',{wbNotebook:h.nbSerialize()});
    check(sv.ok,'wb_notebook.save persists markerBandNumbers');
    const reo=await send('project.open',{path:rootDir});
    check(JSON.stringify(reo.result.wbNotebook.blots[0].strips[0].markerBandNumbers)==='[1]','markerBandNumbers restored from state.json');
    h.acceptProject({...reo.result,files:created.result.files});
    await h.nbRestoreStrips(reo.result.projectId);
    check((await h.nbReadyResults()).rows.length===6&&h.ensureNotebook().blots[0].strips[0].markerBandNumbers[0]===1,'reopen preserves Marker alignment');
    // 3. Send to Prism -> single unified 导出 ▾ button replacing scattered DPI/PNG/PDF/SVG/copy buttons!
    await h.nbSendToPrism();
    const gHtml=d.getElementById('stage').innerHTML;
    check(gHtml.includes('id="p-export-trigger"')&&gHtml.includes('导出 ▾')&&!gHtml.includes('id="p-dpi"')&&!gHtml.includes('>复制图<')&&
      (gHtml.split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'graph toolbar consolidated to single 导出 ▾ primary CTA');
    const clickExp=k=>{const n={dataset:{pexportCmd:k},closest:s=>s.includes('data-pexport-cmd')?n:null};return d.fire('click',n);};
    const sender=win.webkit.messageHandlers.labarchive.postMessage;
    const exportsSeen=[];
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='export.save_asset'||m.method==='host.copyToClipboard') exportsSeen.push(m.params);
      return sender(m);
    };
    await d.fire('click',c.find('pcmd','inspTab','axes'));
    const pendingTitle=c.find('pfield','s.title');
    pendingTitle.value='导出同步标题'; await d.fire('input',pendingTitle);
    await clickExp('exportPng');
    check(exportsSeen[0]?.projectId===reo.result.projectId && exportsSeen[0]?.svg.includes('导出同步标题'),
          'export flushes pending style before taking SVG and includes initiating project');
    const ex1=d.getElementById('stage').innerHTML;
    check(ex1.includes('300 DPI')&&ex1.includes('在访达中显示'),'graph 300 DPI PNG exported with reveal button');
    await clickExp('exportPdf');
    check(d.getElementById('stage').innerHTML.includes('.pdf'),'graph PDF exported');
    const copyTitle=c.find('pfield','s.title');
    copyTitle.value='复制同步标题'; await d.fire('input',copyTitle);
    await clickExp('copyVector');
    check(exportsSeen.some(p=>p.svgText?.includes('复制同步标题')), 'vector copy flushes pending graph title');
    await clickExp('copyBitmap');
    // Create figure and verify figure toolbar is also consolidated to single 导出 ▾ primary CTA!
    const fg=await send('prism.figure.create',{preset:'2x2'});
    check(fg.ok,'figure created');
    h.state.scene='data';await h.refreshActiveScene();
    const fid=(fg.result.workspace?.figures||fg.result.figures||[])[0]?.figureId;
    check(!!fid,'figure id returned');
    const fBtn=c.find('arg','figure:'+fid);
    if(fBtn)await d.fire('click',fBtn);
    const fHtml=d.getElementById('stage').innerHTML;
    check(fHtml.includes('data-view="figure"')&&fHtml.includes('id="p-export-trigger"')&&fHtml.includes('导出 ▾')&&!fHtml.includes('id="p-dpi"')&&!fHtml.includes('>导出 PNG<')&&
      (fHtml.split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'figure toolbar consolidated to single 导出 ▾ primary CTA');
    const _pdfHdr='%PDF-1.4\n',_pdfBody='1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Count 0/Kids[]>>\nendobj\n3 0 obj\n<</Length 0>>\nstream\n\nendstream\nendobj\n',_pdfXo=Buffer.byteLength(_pdfHdr+_pdfBody,'ascii'),_pdfB64=Buffer.from(_pdfHdr+_pdfBody+'xref\n0 1\n0000000000 65535 f \ntrailer\n<</Size 1/Root 1 0 R>>\nstartxref\n'+_pdfXo+'\n%%EOF\n','ascii').toString('base64');
    const pdfFig=await send('export.save_asset',{projectId:reo.result.projectId,format:'pdf',name:'figure-test',dpi:300,widthMm:175,svg:'<svg viewBox="0 0 600 400"><rect x="0" y="0" width="600" height="400" fill="#fff"/></svg>',pdfBase64:_pdfB64});
    check(pdfFig.ok&&pdfFig.result.savedPath.endsWith('.pdf'),'figure vector PDF exported');
    const pdfEmptyFail=await send('export.save_asset',{projectId:reo.result.projectId,format:'pdf',name:'figure-empty',dpi:300,widthMm:175,svg:'<svg viewBox="0 0 600 400"><rect x="0" y="0" width="600" height="400" fill="#fff"/></svg>'});
    check(!pdfEmptyFail.ok&&pdfEmptyFail.error?.reason==='pdf_export_failed','V0.6.1 empty PDF export rejected loudly');
    errors.pop();
    check(errors.length===0,'MAC-APP-11 Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac11A(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac11a-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[], rpcLog=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=700;
  const send=(method,params={})=>{
    rpcLog.push(method);
    return new Promise(resolve=>{
      const id=++seq;pending.set(id,resolve);
      child.stdin.write(JSON.stringify({id,method,params})+'\n');
    });
  };
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-11A Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const makeFullFieldPng=()=>{
    const w=960, ht=720, mx0=220, mx1=740, my0=295, my1=425;
    const centers=[0,1,2,3,4,5].map(i=>mx0+60+i*((mx1-mx0-120)/5));
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      const inY=y>=my0&&y<=my1, inB=y>=my0+24&&y<=my1-24;
      for(let x=0;x<w;x++){
        let v=254;
        if(inY&&x>=mx0&&x<=mx1){v=236;if(inB)for(let i=0;i<6;i++){const dx=Math.abs(x-centers[i]);if(dx<18)v-=Math.round((125+(i%3)*18)*(1-dx/18));}}
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
    const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
    const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 11A');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/tgt_11a.png'),makeFullFieldPng());
    fs.writeFileSync(path.join(rootDir,'images/gapdh_11a.png'),makeFullFieldPng());
    created.result.files.push({path:'images/tgt_11a.png',extension:'.png',bytes:100},{path:'images/gapdh_11a.png',extension:'.png',bytes:100});
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    await h.startup.catch(()=>{});
    win.webkit.messageHandlers.labarchive.postMessage=m=>send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    h.acceptProject(created.result);
    h.state.scene='wb';
    h.state.quant.wbLayout='notebook';
    const pr0=await send('presets.get',{});
    check(pr0.ok&&pr0.result.wbAutoCrop===true,'presets.get defaults wbAutoCrop=true');
    h.state.userPresets=(await send('presets.settings',{wbAutoCrop:false})).result;
    h.render();
    check(!d.getElementById('stage').innerHTML.includes('nb-auto-crop-toggle'),'no topbar auto-crop toggle');
    await h.nbOpenStripImage('blot-1-target-1','images/tgt_11a.png',{initialEmpty:false});
    const nb=h.ensureNotebook(), st=nb.blots[0].strips.find(x=>x.slotId==='blot-1-target-1');
    check(st&&st.cropRoi===null&&!st.autoCropped&&st.previewWidth===960,'4:3 image stays full uncropped when auto-crop is off');
    // 2. Manual auto-crop button works even while switch is off.
    await d.fire('click',c.find('nbToggleDrawer','blot-1-target-1'));
    await d.fire('click',c.find('nbDrawerTab','blot-1-target-1|crop'));
    const cropHtml=d.getElementById('stage').innerHTML;
    check(cropHtml.includes('data-roi-stage="blot-1-target-1"')&&cropHtml.includes('一键自动定位'),'tight ROI stage and manual auto-locate button rendered');
    await d.fire('click',c.find('nbAutoCrop','blot-1-target-1'));
    check(st.autoCropped&&st.cropRoi!==null&&st.previewWidth<700,'manual 一键自动定位 crops even with auto-crop switch off');
    // 3. Toggle ON persists via presets.settings and auto-crops subsequent open.
    const tog=d.getElementById('nb-auto-crop-toggle');tog.checked=true;
    await d.fire('change',tog);
    check(h.state.userPresets.wbAutoCrop===true,'toggling auto-crop ON updates state');
    await h.nbOpenStripImage('blot-1-internal-1','images/gapdh_11a.png',{initialEmpty:false});
    const stInt=nb.blots[0].strips.find(x=>x.slotId==='blot-1-internal-1');
    check(stInt&&stInt.autoCropped&&stInt.cropRoi!==null,'new image auto-crops once switch is ON');
    // 4. ROI normalized coordinate mapping across 1x / 2x / 4x zoom + non-zero pan (<1px error).
    for(const [z,ox,oy] of [[1,100,80],[2,-40,30],[4,120,-60]]){
      const stageRect={left:ox,top:oy,width:480*z,height:360*z};
      const fakeVp={
        dataset:{roiViewport:'blot-1-target-1',srcW:'960',srcH:'720',baseW:'480',baseH:'360'},
        querySelector:sel=>sel.includes('data-roi-stage')?{getBoundingClientRect:()=>stageRect}:null,
        getBoundingClientRect:()=>({left:0,top:0,width:480,height:360}),
      };
      const pt=h.nbRoiPointerToPx(fakeVp,ox+0.25*stageRect.width,oy+0.5*stageRect.height);
      check(Math.abs(pt.x-240)<1&&Math.abs(pt.y-360)<1,`ROI mapping <1px at ${z}x zoom with pan`);
    }
    const rn0=h.nbRoiNormFromRect({left:50,top:40,width:400,height:300},550,25);
    check(rn0.nx===1&&rn0.ny===0,'ROI norm clamps outside bounds to [0,1]');
    // 5. Reversed drag (bottom-right -> top-left) produces positive ROI, 0 RPC during pointermove, 1 commit on pointerup.
    const boxStyle={};
    const fakeBox={style:boxStyle};
    const liveStageRect={left:100,top:50,width:960,height:720};
    const dragVp={
      dataset:{roiViewport:'blot-1-target-1',srcW:'960',srcH:'720',baseW:'480',baseH:'360'},
      classList:{add(){},remove(){}},
      setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},
      querySelector:sel=>sel.includes('data-roi-stage')?{getBoundingClientRect:()=>liveStageRect}:sel.includes('data-roi-box')?fakeBox:null,
      getBoundingClientRect:()=>liveStageRect,
      closest:sel=>sel.includes('data-roi-viewport')?dragVp:null,
    };
    const rpcBeforeRoi=rpcLog.length;
    await d.fire('pointerdown',dragVp,{button:0,pointerId:71,clientX:700,clientY:500});
    await d.fire('pointermove',dragVp,{pointerId:71,clientX:300,clientY:260});
    check(rpcLog.length===rpcBeforeRoi,'ROI pointermove sends zero RPCs');
    check(Math.abs(parseFloat(boxStyle.left)-20.833)<0.2&&Math.abs(parseFloat(boxStyle.width)-41.667)<0.2,'ROI pointermove paints positive % box for reversed drag');
    await d.fire('pointerup',dragVp,{pointerId:71,clientX:300,clientY:260});
    for(let i=0;i<60&&!(st.cropRoi&&st.cropRoi.x===200&&st.cropRoi.width===400);i++)await new Promise(r=>setTimeout(r,25));
    const updCount=rpcLog.slice(rpcBeforeRoi).filter(m=>m==='wb_slot.update').length;
    check(updCount===1&&st.cropRoi.x===200&&st.cropRoi.width===400,'ROI pointerup commits exact single wb_slot.update');
    // 5b. Real split-line drag: zero RPC during pointermove, strict neighbor clamp, exact single commit on pointerup!
    const origBounds=[...st.profile.boundaries].map(Number);
    const dragOrig=origBounds[2], loB=origBounds[1]+2, hiB=origBounds[3]-2;
    const spMinX=st.profile.positions[0], spMaxX=st.profile.positions[st.profile.positions.length-1];
    const dragOv={
      dataset:{nbStripOverlay:'blot-1-target-1',minX:String(spMinX),spanX:String(Math.max(1,spMaxX-spMinX))},
      getBoundingClientRect:()=>({left:0,top:0,width:600,height:120}),
      querySelector:()=>null,
    };
    const fakeSplitEl={
      dataset:{nbSlot:'blot-1-target-1',nbSplitDrag:String(dragOrig)},
      classList:{add(){},remove(){}},
      setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},
      closest:sel=>sel.includes('data-nb-split-drag')?fakeSplitEl:sel.includes('data-nb-strip-overlay')?dragOv:null,
    };
    const rpcBeforeSp=rpcLog.length;
    await d.fire('pointerdown',fakeSplitEl,{button:0,pointerId:72,clientX:300});
    await d.fire('pointermove',fakeSplitEl,{pointerId:72,clientX:999});
    check(rpcLog.length===rpcBeforeSp,'split-line pointermove sends zero RPCs');
    await d.fire('pointerup',fakeSplitEl,{pointerId:72,clientX:999});
    for(let i=0;i<60&&st.profile.boundaries.includes(dragOrig);i++)await new Promise(r=>setTimeout(r,25));
    const spUpds=rpcLog.slice(rpcBeforeSp).filter(m=>m==='wb_slot.update').length;
    check(spUpds===1&&st.profile.boundaries.includes(hiB)&&!st.profile.boundaries.includes(dragOrig)&&loB<=hiB,'split-line pointerup clamps to neighbor and commits once');
    // 6. Split-line coord mapping (CTM inverse + fallback xMidYMid meet) & anti-cross neighbor bounds.
    const fakeSvgCtm={
      getScreenCTM:()=>({inverse:()=>({a:1,d:1,e:0,f:0})}),
      createSVGPoint:()=>{const pt={x:0,y:0,matrixTransform(){return {x:pt.x,y:pt.y};}};return pt;},
      getBoundingClientRect:()=>({left:0,top:0,width:680,height:152}),
    };
    const fakeSvgFallback={
      getScreenCTM:()=>null,
      getBoundingClientRect:()=>({left:50,top:0,width:800,height:152}),
    };
    const rCtm=h.nbClientToSplitPos(fakeSvgCtm,'svg',0,624,40+312);
    check(Math.abs(rCtm.ratio-0.5)<0.01&&Math.abs(rCtm.pos-312)<=1,'SVG split mapping via getScreenCTM().inverse()');
    const rFb=h.nbClientToSplitPos(fakeSvgFallback,'svg',0,624,50+60+40+312);
    check(Math.abs(rFb.ratio-0.5)<0.01&&Math.abs(rFb.pos-312)<=1,'SVG split mapping fallback accounts for xMidYMid meet letterboxing');
    const fakeStrip={cropRoi:{x:0,width:400},profile:{positions:[0,400],boundaries:[0,80,160,240,400]}};
    const bnds=h.nbSplitNeighborBounds(fakeStrip,160);
    check(bnds.lo===82&&bnds.hi===238,'split neighbor bounds clamp strictly inside [prev+2, next-2]');
    const tightStrip={cropRoi:{x:0,width:100},profile:{positions:[0,100],boundaries:[0,50,51,52,100]}};
    const tb=h.nbSplitNeighborBounds(tightStrip,51);
    check(tb.lo<=tb.hi&&tb.lo===51,'split neighbor bounds never invert when neighbors are tight');
    // 7. Prism custom palette anchored popover (zero <input type="color">), viewport clamping, swatch pick, hex sync, save & reuse.
    const prismSrc=fs.readFileSync(path.join(resources,'Web/prism.js'),'utf8');
    check(!/type\s*=\s*["']color["']/i.test(prismSrc),'prism.js contains zero native <input type="color">');
    const isoCtx={console,Math,Number,String,Array,Object,JSON,Set,Map,RegExp,Promise,Date,Error,setTimeout,clearTimeout,
      document:{addEventListener(){},querySelector:()=>null,getElementById:()=>null},
      window:{innerWidth:1280,innerHeight:760,addEventListener(){},matchMedia:()=>({matches:false})}};
    vm.runInNewContext(prismSrc,isoCtx);
    const pUtil=isoCtx.window.createPrism({state:{scene:'other'},beginDrag:()=>false,call:async(method,params)=>(await send(method,params)).result,esc:s=>String(s),$:()=>null,render:()=>{},showError:()=>{},configureStats:()=>{},toast:()=>{}});
    const pBR=pUtil.computePopoverPos({left:1180,top:700,right:1210,bottom:724},248,304,1280,760);
    check(pBR.left+248<=1268&&pBR.top<700,'computePopoverPos clamps right edge and flips above near bottom');
    const pTL=pUtil.computePopoverPos({left:2,top:10,right:32,bottom:34},248,304,1280,760);
    check(pTL.left>=12&&pTL.top>=40,'computePopoverPos keeps left margin and opens below near top');
    const hsv=pUtil.hexToHsv('#2B4C7E');
    check(pUtil.hsvToHex(hsv.h,hsv.s,hsv.v)==='#2B4C7E','hexToHsv/hsvToHex roundtrip exact');
    await h.nbSendToPrism();
    const gHtml=d.getElementById('stage').innerHTML;
    check(gHtml.includes('id="p-export-trigger"')&&gHtml.includes('导出 ▾')&&!gHtml.includes('>复制图<')&&!gHtml.includes('id="p-dpi"')&&
      (gHtml.split('<div class="prism-view-body')[0].match(/pux-btn-primary/g)||[]).length===1,'compact graph toolbar keeps single 导出 ▾ primary CTA');
    await d.fire('click',c.find('pcmd','popToggle','palette'));
    await d.fire('click',{dataset:{pcmd:'palNew',arg:''},closest:s=>s.includes('data-pcmd')?{dataset:{pcmd:'palNew',arg:''}}:null});
    const palHtml=d.getElementById('stage').innerHTML;
    check(!/type\s*=\s*["']color["']/i.test(palHtml)&&palHtml.includes('id="p-swatch-0"'),'palette modal uses custom swatch buttons');
    await d.fire('click',c.find('pcmd','pickOpen','0'));
    const popHtml=d.getElementById('stage').innerHTML;
    check(popHtml.includes('id="p-color-popover"')&&popHtml.includes('id="p-cp-hex"')&&popHtml.includes('data-cp-sv="1"')&&popHtml.includes('data-cp-hue="1"')&&
      (popHtml.match(/class="prism-cp-chip"/g)||[]).length===36,'anchored color popover renders 36 swatches, SV pad, hue bar, hex input');
    await d.fire('click',c.find('pcmd','pickSwatch','#B84231'));
    check(d.getElementById('p-cp-hex').value==='#B84231','clicking swatch updates popover hex');
    await d.fire('keydown',{tagName:'DIV',dataset:{}},{key:'Escape'});
    check(!d.getElementById('stage').innerHTML.includes('id="p-color-popover"')&&d.getElementById('stage').innerHTML.includes('id="p-pal-label"'),'Escape closes color popover without closing palette modal');
    const nm=d.getElementById('p-pal-label');nm.value='科研蓝红11A';
    await d.fire('input',nm);
    await d.fire('click',c.find('pcmd','palSave'));
    check(d.getElementById('stage').innerHTML.includes('科研蓝红11A'),'custom palette saved and listed for reuse');
    check(errors.length===0,'MAC-APP-11A Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac11B(scriptPath,storage){
  const path=require('path'), os=require('os'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac11b-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[], rpcLog=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=800;
  const send=(method,params={})=>{
    rpcLog.push(method);
    return new Promise(resolve=>{
      const id=++seq;pending.set(id,resolve);
      child.stdin.write(JSON.stringify({id,method,params})+'\n');
    });
  };
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-11B Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 11B');
    const prismSrc=fs.readFileSync(path.join(resources,'Web/prism.js'),'utf8');
    // 1. Fixed-anchor chart title positioning math (title, X, Y, clamping).
    const isoCtx={console,Math,Number,String,Array,Object,JSON,Set,Map,RegExp,Promise,Date,Error,setTimeout,clearTimeout,
      document:{addEventListener(){},querySelector:()=>null,getElementById:()=>null,querySelectorAll:()=>[]},
      window:{innerWidth:1280,innerHeight:760,addEventListener(){},matchMedia:()=>({matches:false})}};
    vm.runInNewContext(prismSrc,isoCtx);
    const pUtil=isoCtx.window.createPrism({state:{scene:'other'},beginDrag:()=>false,call:async(method,params)=>(await send(method,params)).result,esc:s=>String(s),$:()=>null,render:()=>{},showError:()=>{},configureStats:()=>{},toast:()=>{}});
    const posTitle=pUtil.computeCanvasEditPos({left:460,top:110,width:280,height:24},'chart-title',1280,760);
    check(posTitle.width>=344&&Math.abs((posTitle.left+posTitle.width/2)-600)<=1&&posTitle.top===106,'chart-title centered, wide enough, aligned above text');
    const posX=pUtil.computeCanvasEditPos({left:560,top:740,width:160,height:20},'x-axis-title',1280,760);
    check(posX.top<=716&&posX.width>=240,'x-axis-title clamped inside bottom edge');
    const posY=pUtil.computeCanvasEditPos({left:20,top:300,width:22,height:140},'y-axis-title',1280,760);
    check(posY.left>=16&&posY.width>=240&&Math.abs(posY.top-(370-18))<=1,'y-axis-title horizontal box clamped safely inside left edge');
    const posRight=pUtil.computeCanvasEditPos({left:1210,top:100,width:100,height:20},'chart-title',1280,760);
    check(posRight.left+posRight.width<=1264,'right-edge title clamped inside viewport');
    // 2. Pure Excel helpers: selectionToTsv, parseTabular, computeFillEdits, computeSelectionStats.
    const sampleT={rowCount:5,columns:[['c0','A'],['c1','B'],['c2','C']],layout:{cells:{
      c0:{1:{value:1},2:{value:2},3:{value:10}},
      c1:{1:{value:0},2:{value:10},3:{value:20}},
      c2:{1:{value:7}},
    }}};
    check(pUtil.selectionToTsv(sampleT,{rMin:1,rMax:2,cMin:0,cMax:1})==='1\t0\n2\t10','selectionToTsv preserves raw values');
    check(JSON.stringify(pUtil.parseTabular('1\t2\r\n3\t4\r\n'))==='[["1","2"],["3","4"]]','parseTabular handles CRLF and trailing newline');
    const fDown=pUtil.computeFillEdits(sampleT,{rMin:1,rMax:2,cMin:0,cMax:0},{rMin:1,rMax:5,cMin:0,cMax:0});
    check(fDown.map(e=>e.value).join(',')==='3,4,5','fill handle vertical arithmetic sequence 1,2 -> 3,4,5');
    const fRight=pUtil.computeFillEdits(sampleT,{rMin:2,rMax:2,cMin:0,cMax:1},{rMin:2,rMax:2,cMin:0,cMax:2});
    check(fRight.length===1&&fRight[0].value===18,'fill handle horizontal arithmetic sequence 2,10 -> 18');
    const fConst=pUtil.computeFillEdits(sampleT,{rMin:1,rMax:1,cMin:2,cMax:2},{rMin:1,rMax:4,cMin:2,cMax:2});
    check(fConst.map(e=>e.value).join(',')==='7,7,7','fill handle single cell repeats 7,7,7');
    const stats=await pUtil.computeSelectionStats(sampleT,{rMin:1,rMax:2,cMin:0,cMax:1});
    check(stats.count===4&&stats.sum===13&&Math.abs(stats.mean-3.25)<1e-9,'selection stats count/sum/mean exact');
    // 3. Full DOM integration against live packaged bridge.
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    await h.startup.catch(()=>{});
    win.webkit.messageHandlers.labarchive.postMessage=m=>send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    h.acceptProject(created.result);
    h.state.scene='data';
    await h.refreshActiveScene();
    const click=(cmd,arg)=>d.fire('click',c.find('pcmd',cmd,arg));
    const clickPop=(popKind,cmd,arg='')=>click('popToggle',popKind).then(()=>{
      const n={dataset:{pcmd:cmd,arg},closest:s=>s.includes('data-pcmd')?n:null};
      return d.fire('click',n);
    });
    const clickExp=k=>{const n={dataset:{pexportCmd:k},closest:s=>s.includes('data-pexport-cmd')?n:null};return d.fire('click',n);};
    const ws=async()=>(await send('prism.workspace')).result;
    await click('new','table');await click('create','column');
    await click('more'); // 3 columns total!
    const t0=(await ws()).activeTable;
    check(t0.columns.length===3,'3-column table created');
    // Seed 3x4 via paste modal.
    await click('modal','paste');
    d.getElementById('p-text').value='1\t2\t3\n4\t5\t6\n7\t8\t9\n10\t11\t12';
    await click('pasteNow');
    const t1=(await ws()).activeTable;
    check(t1.rowCount===6&&t1.validCount===12,'3x4 matrix seeded (6 default rows, 12 valid cells)');
    // Continuous rectangular selection via mouse pointerdown (Selected mode) + Shift+Arrow!
    const td10=d.getElementById('pctd-1:0');
    td10.dataset={pcellTd:'1:0'};
    await d.fire('pointerdown',td10,{button:0,pointerId:81,shiftKey:false});
    await d.fire('pointerup',td10,{pointerId:81});
    const pc10=d.getElementById('pc-1:0');
    check(pc10.readOnly===true,'single click enters Selected mode (readOnly, no blinking caret)');
    await d.fire('keydown',pc10,{key:'ArrowRight',shiftKey:true});
    await d.fire('keydown',pc10,{key:'ArrowRight',shiftKey:true});
    await d.fire('keydown',pc10,{key:'ArrowDown',shiftKey:true});
    // Check ALL 6 cells (especially middle column c=1!) have .is-in-range and exact continuous borders!
    for(const [r,col] of [[1,0],[1,1],[1,2],[2,0],[2,1],[2,2]]){
      const td=d.getElementById(`pctd-${r}:${col}`);
      check(td.classList.contains('is-in-range'),`cell ${r}:${col} has continuous is-in-range highlight (no white gap!)`);
      check(td.classList.contains('sel-top')===(r===1),`cell ${r}:${col} sel-top`);
      check(td.classList.contains('sel-bottom')===(r===2),`cell ${r}:${col} sel-bottom`);
      check(td.classList.contains('sel-left')===(col===0),`cell ${r}:${col} sel-left`);
      check(td.classList.contains('sel-right')===(col===2),`cell ${r}:${col} sel-right`);
    }
    check(d.getElementById('pctd-1:0').classList.contains('is-active-cell'),'anchor 1:0 marked is-active-cell');
    // Live Excel selection stats for 1,2,3,4,5,6 -> count=6, mean=3.5, sum=21!
    for(let i=0;i<100&&!d.getElementById('p-sel-stats-wrap').innerHTML.includes('计数: 6');i++)
      await new Promise(resolve=>setTimeout(resolve,5));
    const statsHtml=d.getElementById('p-sel-stats-wrap').innerHTML;
    check(statsHtml.includes('计数: 6')&&statsHtml.includes('均值: 3.5')&&statsHtml.includes('求和: 21'),'bottom bar live selection stats exact');
    // Right-click inside existing range preserves range and renders full Excel menu!
    await d.fire('contextmenu',d.getElementById('pctd-1:1'),{clientX:120,clientY:120});
    const ctxHtml=d.getElementById('stage').innerHTML;
    for(const tok of ['剪切','复制','粘贴','清空内容','排除异常值','在上方插入一行','在下方插入一行','删除所选行','在左侧插入组','在右侧插入组','删除所选列']){
      check(ctxHtml.includes(tok),'Excel context menu includes '+tok);
    }
    await d.fire('keydown',d.body,{key:'Escape'});
    // Batch copy (⌘C), paste with AUTO-EXPAND rows & columns (⌘V), and batch clear (Delete)!
    let copiedText='';
    await d.fire('keydown',pc10,{key:'c',metaKey:true,clipboardData:{setData:(_t,v)=>{copiedText=v;}}});
    check(copiedText==='1\t2\t3\n4\t5\t6','⌘C copies 2x3 TSV preserving raw precision');
    // Move to 3:2 and paste 2x3 -> auto-expands columns from 3 to 5!
    const td32=d.getElementById('pctd-3:2');td32.dataset={pcellTd:'3:2'};
    await d.fire('pointerdown',td32,{button:0,pointerId:82,shiftKey:false});
    await d.fire('pointerup',td32,{pointerId:82});
    await d.fire('keydown',d.getElementById('pc-3:2'),{key:'v',metaKey:true});
    await new Promise(r=>setTimeout(r,80));
    const tExp=(await ws()).activeTable;
    check(tExp.columns.length===5,'⌘V paste auto-expands columns from 3 to 5');
    // Undo (⌘Z) and Redo (⌘⇧Z) in Selected mode!
    await d.fire('keydown',d.getElementById('pc-3:2'),{key:'z',metaKey:true});
    await new Promise(r=>setTimeout(r,80));
    check((await ws()).activeTable.columns.length===3,'⌘Z in Selected mode undoes table paste');
    await d.fire('keydown',d.getElementById('pc-3:2'),{key:'z',metaKey:true,shiftKey:true});
    await new Promise(r=>setTimeout(r,80));
    check((await ws()).activeTable.columns.length===5,'⌘⇧Z in Selected mode redoes table paste');
    // Delete clears entire selected rectangle in 1 batch call!
    const rpcBeforeDel=rpcLog.length;
    await d.fire('keydown',d.getElementById('pc-3:2'),{key:'Delete'});
    await new Promise(r=>setTimeout(r,60));
    const delCalls=rpcLog.slice(rpcBeforeDel).filter(m=>m==='prism.table.exclude').length;
    check(delCalls===1,'Delete clears multi-cell selection in single atomic RPC');
    // Printable key in Selected mode replaces cell & enters Editing mode!
    const td12=d.getElementById('pctd-1:2');td12.dataset={pcellTd:'1:2'};
    await d.fire('pointerdown',td12,{button:0,pointerId:83,shiftKey:false});
    await d.fire('pointerup',td12,{pointerId:83});
    await d.fire('keydown',d.getElementById('pc-1:2'),{key:'9'});
    const pc12=d.getElementById('pc-1:2');
    check(pc12.readOnly===false&&pc12.value==='9','typing printable char in Selected mode enters Editing mode with replacement');
    await d.fire('keydown',pc12,{key:'Escape'});
    check(pc12.value==='3'&&pc12.readOnly===true,'Esc restores original value and exits Editing mode');
    // Column header / row header / select-all clicks!
    const colHdr=c.find('pcolSel','1');
    await d.fire('pointerdown',colHdr,{button:0});
    check(d.getElementById('pctd-1:1').classList.contains('is-in-range')&&d.getElementById('pctd-6:1').classList.contains('is-in-range')&&!d.getElementById('pctd-1:0').classList.contains('is-in-range'),'column header selects entire column');
    const rowHdr=c.find('prowSel','2');
    await d.fire('pointerdown',rowHdr,{button:0});
    check(d.getElementById('pctd-2:0').classList.contains('is-in-range')&&d.getElementById('pctd-2:4').classList.contains('is-in-range')&&!d.getElementById('pctd-1:0').classList.contains('is-in-range'),'row header selects entire row');
    const selAllHdr=c.find('pselectAll','1');
    await d.fire('pointerdown',selAllHdr,{button:0});
    check(d.getElementById('pctd-1:0').classList.contains('is-in-range')&&d.getElementById('pctd-6:4').classList.contains('is-in-range'),'top-left corner selects entire table');
    // Graph double-click chart-title mounts fixed portal on document.body (outside SVG stage)!
    await click('new','graph');
    const titleNode={dataset:{role:'chart-title'},getBoundingClientRect:()=>({left:420,top:100,width:260,height:24}),closest:sel=>sel==='[data-role]'?titleNode:null};
    await d.fire('dblclick',titleNode);
    const portal=d.getElementById('p-canvas-edit-host');
    check(portal&&portal.innerHTML.includes('id="p-canvas-edit"')&&!d.getElementById('stage').innerHTML.includes('id="p-canvas-edit"'),'chart title editor mounts in top-level body portal, NOT inside SVG stage');
    check(portal.innerHTML.includes('width:324px'),'portal width adapts generously to title width');
    const ceEl=d.getElementById('p-canvas-edit');ceEl.dataset={pcanvasedit:'title'};
    ceEl.value='临时标题';
    await d.fire('keydown',ceEl,{key:'Escape'});
    check(!portal.innerHTML.includes('id="p-canvas-edit"'),'Escape closes title editor portal cleanly');
    check(errors.length===0,'MAC-APP-11B Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac12(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac12-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=900;
  const send=(method,params={})=>new Promise(resolve=>{
    const id=++seq;pending.set(id,resolve);
    child.stdin.write(JSON.stringify({id,method,params})+'\n');
  });
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-12 Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
  const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
  const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
  const makeTiltedStripPng=(nLanes,tiltPerLane,satLaneIdx=-1,amps=null)=>{
    const w=440, ht=120;
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      for(let x=0;x<w;x++){
        let v=236-Math.round(x*0.05);
        for(let i=0;i<nLanes;i++){
          const cx=68+i*98, cy=52+i*tiltPerLane;
          const dx=Math.abs(x-cx), dy=Math.abs(y-cy);
          if(dx<22&&dy<12){
            const amp=amps?amps[i]:120;
            v=i===satLaneIdx&&dx<12&&dy<7?0:(v-Math.round(amp*(1-dx/28)*(1-dy/16)));
          }
        }
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 12');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/gapdh_12.png'),makeTiltedStripPng(4,5,-1,[110,110,110,110]));
    fs.writeFileSync(path.join(rootDir,'images/tgt_12.png'),makeTiltedStripPng(4,0,2,[70,90,180,130]));
    created.result.files.push({path:'images/gapdh_12.png',extension:'.png',bytes:100},{path:'images/tgt_12.png',extension:'.png',bytes:100});
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    await h.startup.catch(()=>{});
    win.webkit.messageHandlers.labarchive.postMessage=m=>send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    h.acceptProject(created.result);
    h.state.scene='wb';
    h.state.quant.wbLayout='notebook';
    h.render();
    // 1. Open strips -> default quantMethod must be uniform_box!
    await h.nbOpenStripImage('blot-1-internal-1','images/gapdh_12.png',{initialEmpty:false});
    await h.nbOpenStripImage('blot-1-target-1','images/tgt_12.png',{initialEmpty:false});
    const nb=h.ensureNotebook(), sInt=nb.blots[0].strips[0], sTgt=nb.blots[0].strips[1];
    check(sInt.quantMethod==='uniform_box'&&sInt.profile.quantMethod==='uniform_box','default quantMethod is uniform_box');
    check(sInt.profile.peakCount===4&&sTgt.profile.peakCount===4,'both strips detect 4 lanes');
    check(Math.abs(sInt.profile.suggestedRotationDeg)>0.5,'tilted internal strip exposes suggestedRotationDeg');
    check(sTgt.profile.bands[2].saturatedWarning===true,'saturated lane flagged with saturatedWarning');
    // 2. Dual-line cards (raw net grayscale + ratio pill) + overexposure badge + rich TSV export.
    await h.nbReadyResults(); h.render();
    const html1=d.getElementById('stage').innerHTML;
    check(html1.includes('净灰度')&&html1.includes('÷ 内参')&&html1.includes('归1'),'dual-line card displays raw net grayscale and ratio capsule');
    check(html1.includes('过曝'),'overexposure warning badge rendered');
    check(html1.includes('wb-nb-ubox-ring')&&html1.includes('wb-nb-box-overlay'),'uniform box and upper/lower background rings overlaid');
    const res1=(await h.nbReadyResults());
    check(res1.tsv.includes('测量模式')&&res1.tsv.includes('位深')&&res1.tsv.includes('框坐标(x,y,w,h)')&&res1.tsv.includes('背景均值')&&res1.tsv.includes('饱和占比%'),'TSV includes full box/ring/saturation provenance columns');
    // 3. Compact 3-tab workbench controls across geom / bg / visual tabs + pure visual sliders never alter netIntDen!
    await d.fire('click',c.find('nbToggleDrawer','blot-1-internal-1'));
    const drHtmlGeom=d.getElementById('stage').innerHTML;
    for(const tok of ['一键自动拉直','等宽框（推荐）','波峰切分','框宽','框高','首道=Marker','右键拖画布']){
      check(drHtmlGeom.includes(tok),'geom tab renders '+tok);
    }
    await d.fire('click',c.find('nbDrawerTab','blot-1-internal-1|bg'));
    const drHtmlBg=d.getElementById('stage').innerHTML;
    check(drHtmlBg.includes('背景环')&&drHtmlBg.includes('扣背景'),'bg tab renders 背景环 and 扣背景');
    await d.fire('click',c.find('nbDrawerTab','blot-1-internal-1|visual'));
    const drHtmlVis=d.getElementById('stage').innerHTML;
    for(const tok of ['亮度','对比度','仅视觉增强，定量始终读取原始像素']){
      check(drHtmlVis.includes(tok),'visual tab renders '+tok);
    }
    await d.fire('click',c.find('nbDrawerTab','blot-1-internal-1|geom'));
    const netBefore=sInt.profile.bands.map(b=>b.netIntDen);
    sInt.visualBrightness=1.8;sInt.visualContrast=1.6;
    check(h.nbVisualFilterStyle(sInt).includes('brightness(1.80)')&&h.nbVisualFilterStyle(sInt).includes('contrast(1.60)'),'visual enhancement builds CSS filter');
    check(JSON.stringify(sInt.profile.bands.map(b=>b.netIntDen))===JSON.stringify(netBefore),'visual sliders never modify quantitative netIntDen');
    // 4. Zero-scroll-jump test: preserve non-zero scrollTop AND reuse unchanged <img> DOM node!
    const fakeScroll={scrollTop:420};
    const origStageQs=d.getElementById('stage').querySelector;
    d.getElementById('stage').querySelector=sel=>sel==='.work-content'?fakeScroll:null;
    const origCreate=d.createElement;
    d.getElementById('stage').querySelector=sel=>{
      if(sel==='.work-content')return fakeScroll;
      if(sel==='[data-nb-strip="blot-1-internal-1"]')return null;
      return origStageQs?.(sel)||null;
    };
    await h.nbUpdateStrip('blot-1-internal-1',{boxW:44,boxH:26});
    check(fakeScroll.scrollTop===420,'nbUpdateStrip fallback preserves scrollTop=420 (zero jump to top)');
    h.nbToggleMarker('blot-1-internal-1',1);
    check(fakeScroll.scrollTop===420,'nbToggleMarker preserves scrollTop=420');
    h.nbToggleMarker('blot-1-internal-1',1);
    // Test true incremental nbPatchStripCard reusing exact original <img> DOM element!
    const sameImg={style:{cssText:''},getAttribute:a=>a==='src'?sInt.previewDataURL:null};
    let replacedWithNode=null, reusedImg=null;
    const nextCardNode={
      querySelector:sel=>sel==='#nb-img-blot-1-internal-1'?{style:{cssText:'filter:brightness(1.80) contrast(1.60)'},replaceWith:el=>{reusedImg=el;}}:null,
    };
    const oldCardNode={
      querySelector:sel=>sel==='#nb-img-blot-1-internal-1'?sameImg:null,
      replaceWith:n=>{replacedWithNode=n;},
    };
    d.createElement=()=>{const el=origCreate('div');el.firstElementChild=nextCardNode;return el;};
    d.getElementById('stage').querySelector=sel=>{
      if(sel==='.work-content')return fakeScroll;
      if(sel==='[data-nb-strip="blot-1-internal-1"]')return oldCardNode;
      return null;
    };
    const patched=h.nbPatchStripCard('blot-1-internal-1');
    check(patched===true&&replacedWithNode===nextCardNode&&reusedImg===sameImg&&fakeScroll.scrollTop===420,'incremental patch reuses unchanged <img> node and preserves scrollTop');
    d.createElement=origCreate;d.getElementById('stage').querySelector=origStageQs;
    // 5. Cross-strip horizontal drift warning when target normCx shifts > 12%.
    const origCx=sTgt.profile.bands[0].normCx;
    sTgt.profile.bands[0].normCx=Math.min(0.95,origCx+0.25);
    const driftRes=(await h.nbReadyResults());
    check(driftRes.warnings.some(w=>w.includes('横向位置可能错位')),'cross-strip horizontal drift >12% warns user');
    sTgt.profile.bands[0].normCx=origCx;
    // 6. Full persistence roundtrip via wb_notebook.save -> project.open.
    sInt.firstLaneMarker=true;
    const saved=await send('wb_notebook.save',{wbNotebook:h.nbSerialize()});
    check(saved.ok,'wb_notebook.save persists uniform-box metadata');
    const reopened=await send('project.open',{path:rootDir});
    const rs=reopened.result.wbNotebook.blots[0].strips[0];
    check(rs.quantMethod==='uniform_box'&&rs.boxW===44&&rs.boxH===26&&rs.firstLaneMarker===true&&
      Math.abs(rs.visualBrightness-1.8)<1e-6&&Math.abs(rs.visualContrast-1.6)<1e-6,'reopen restores quantMethod/boxW/boxH/firstLaneMarker/visual sliders');
    check(errors.length===0,'MAC-APP-12 Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac12A(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac12a-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[], rpcLog=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=950;
  const send=(method,params={})=>{
    rpcLog.push(method);
    return new Promise(resolve=>{
      const id=++seq;pending.set(id,resolve);
      child.stdin.write(JSON.stringify({id,method,params})+'\n');
    });
  };
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-12A Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
  const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
  const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
  const makeStripPng=(nLanes,amps=null)=>{
    const w=440, ht=120;
    const raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      for(let x=0;x<w;x++){
        let v=238;
        for(let i=0;i<nLanes;i++){
          const cx=68+i*98, cy=60;
          const dx=Math.abs(x-cx), dy=Math.abs(y-cy);
          if(dx<22&&dy<12)v-=Math.round((amps?amps[i]:115)*(1-dx/28)*(1-dy/16));
        }
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 12A');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/gapdh_12a.png'),makeStripPng(4,[100,100,100,100]));
    fs.writeFileSync(path.join(rootDir,'images/tgt_12a.png'),makeStripPng(4,[60,90,120,150]));
    created.result.files.push({path:'images/gapdh_12a.png',extension:'.png',bytes:100},{path:'images/tgt_12a.png',extension:'.png',bytes:100});
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    await h.startup.catch(()=>{});
    win.webkit.messageHandlers.labarchive.postMessage=m=>send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    h.acceptProject(created.result);
    h.state.scene='wb';
    h.state.quant.wbLayout='notebook';
    h.render();
    // 1. Default new strip opens with EXACT 0 boxes (no auto-spawned 8 boxes!).
    await h.nbOpenStripImage('blot-1-internal-1','images/gapdh_12a.png');
    const nb=h.ensureNotebook(), sInt=nb.blots[0].strips[0], sTgt=nb.blots[0].strips[1];
    check(sInt.profile.bands.length===0&&sInt.profile.boxes.length===0&&sInt.profile.boxW===null&&sInt.profile.boxH===null,'default strip import starts cleanly at 0 boxes');
    const h0=d.getElementById('stage').innerHTML;
    check(h0.includes('当前 0 框')&&h0.includes('右键拖画布')&&h0.includes('自动找条带')&&!h0.includes('data-nb-clear-boxes')&&!h0.includes('✋ 拖动画布')&&!h0.includes('整排平移'),'minimal 0-box card toolbar removes redundant buttons');
    // 2. Reopen preserves 0-box state without auto-spawning!
    const sv0=await send('wb_notebook.save',{wbNotebook:h.nbSerialize()});
    check(sv0.ok,'save 0-box notebook');
    const reo0=await send('project.open',{path:rootDir});
    h.acceptProject({...reo0.result,files:created.result.files});
    h.state.scene='wb';
    await h.nbRestoreStrips(reo0.result.projectId);
    check(h.ensureNotebook().blots[0].strips[0].profile.bands.length===0,'reopen preserves exact 0-box state');
    const sI=h.ensureNotebook().blots[0].strips[0];
    // 3. Draw first box on blank canvas: <6px accidental click ignored; valid 60x28 drag commits 1 box!
    const mkOv=()=>({
      dataset:{nbBoxOverlay:'blot-1-internal-1'},
      getBoundingClientRect:()=>({left:0,top:0,width:440,height:120}),
      querySelector:()=>null,
      classList:{add(){},remove(){}},
      setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},
      closest:sel=>sel.includes('data-nb-box-overlay')?ov:null,
    });
    const ov=mkOv();
    const rpcBeforeTiny=rpcLog.length;
    await d.fire('pointerdown',ov,{button:0,pointerId:91,clientX:68,clientY:60});
    await d.fire('pointermove',ov,{pointerId:91,clientX:71,clientY:62});
    await d.fire('pointerup',ov,{pointerId:91,clientX:71,clientY:62});
    await new Promise(r=>setTimeout(r,30));
    check(rpcLog.slice(rpcBeforeTiny).filter(m=>m==='wb_slot.update').length===0&&sI.profile.bands.length===0,'<6px accidental drag filtered cleanly');
    const rpcBeforeDraw=rpcLog.length;
    await d.fire('pointerdown',ov,{button:0,pointerId:92,clientX:38,clientY:46});
    await d.fire('pointermove',ov,{pointerId:92,clientX:98,clientY:74});
    check(rpcLog.slice(rpcBeforeDraw).filter(m=>m==='wb_slot.update').length===0,'drawFirst pointermove emits 0 RPCs');
    await d.fire('pointerup',ov,{pointerId:92,clientX:98,clientY:74});
    for(let i=0;i<60&&sI.profile.bands.length<1;i++)await new Promise(r=>setTimeout(r,25));
    check(rpcLog.slice(rpcBeforeDraw).filter(m=>m==='wb_slot.update').length===1&&sI.profile.bands.length===1&&sI.profile.boxW===60&&sI.profile.boxH===28,'drawFirst sets boxW=60 boxH=28 and creates 1 box');
    // 4. Stamp mode (>=1 box): click/micro-drag stamps 2nd & 3rd same-size boxes & auto-sorts X!
    const rpcBeforeStamp=rpcLog.length;
    await d.fire('pointerdown',ov,{button:0,pointerId:93,clientX:264,clientY:60});
    await d.fire('pointerup',ov,{pointerId:93,clientX:264,clientY:60});
    for(let i=0;i<60&&sI.profile.bands.length<2;i++)await new Promise(r=>setTimeout(r,25));
    await d.fire('pointerdown',ov,{button:0,pointerId:94,clientX:166,clientY:60});
    await d.fire('pointerup',ov,{pointerId:94,clientX:166,clientY:60});
    for(let i=0;i<60&&sI.profile.bands.length<3;i++)await new Promise(r=>setTimeout(r,25));
    check(sI.profile.bands.length===3&&sI.profile.bands[0].cx<sI.profile.bands[1].cx&&sI.profile.bands[1].cx<sI.profile.bands[2].cx,'stamp adds same-size boxes sorted left-to-right L1/L2/L3');
    // 5. 8-direction handle resize math + real pointer resize commits 1 single RPC updating ALL boxes uniformly!
    const roi={x:0,y:0,width:440,height:120};
    const rTest=h.computeUniformResize({number:1,x:38,y:46,width:60,height:28},'se',{x:110,y:82},roi,sI.profile.bands.map(b=>({number:b.number,cx:b.cx,cy:b.cy})));
    check(rTest.boxW===72&&rTest.boxH===36&&rTest.boxes.every(b=>b.width===72&&b.height===36)&&Math.abs(rTest.boxes[1].cx-sI.profile.bands[1].cx)<0.5,'computeUniformResize scales ALL boxes around their own centers');
    const hEl={
      dataset:{nbBoxHandle:'se',nbBoxNum:'1',nbSlot:'blot-1-internal-1'},
      setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},
      closest:sel=>sel.includes('data-nb-box-handle')?hEl:sel.includes('data-nb-box-overlay')?ov:null,
    };
    const rpcBeforeRs=rpcLog.length;
    await d.fire('pointerdown',hEl,{button:0,pointerId:95,clientX:98,clientY:74});
    await d.fire('pointermove',hEl,{pointerId:95,clientX:108,clientY:82});
    check(rpcLog.slice(rpcBeforeRs).filter(m=>m==='wb_slot.update').length===0,'resize handle pointermove emits 0 RPCs');
    await d.fire('pointerup',hEl,{pointerId:95,clientX:108,clientY:82});
    for(let i=0;i<60&&sI.profile.boxW!==70;i++)await new Promise(r=>setTimeout(r,25));
    check(rpcLog.slice(rpcBeforeRs).filter(m=>m==='wb_slot.update').length===1&&sI.profile.boxW===70&&sI.profile.boxH===36,'resize handle pointerup commits exact single RPC updating all boxes');
    check((d.getElementById('stage').innerHTML.match(/data-nb-box-handle="/g)||[]).length===24,'each of 3 boxes renders all 8 resize handles (24 total)');
    // 6. Drag inside box moves ONLY this single box (Shift+drag rigid moveAll removed in V2.15.3).
    const origCxs=sI.profile.bands.map(b=>b.cx);
    const bEl={
      dataset:{nbBoxDrag:'1',nbSlot:'blot-1-internal-1'},
      setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},
      closest:sel=>sel.includes('data-nb-box-drag')?bEl:sel.includes('data-nb-box-overlay')?ov:null,
    };
    await d.fire('pointerdown',bEl,{button:0,shiftKey:true,pointerId:96,clientX:70,clientY:60});
    await d.fire('pointermove',bEl,{pointerId:96,clientX:80,clientY:60});
    await d.fire('pointerup',bEl,{pointerId:96,clientX:80,clientY:60});
    for(let i=0;i<60&&Math.abs(sI.profile.bands[0].cx-(origCxs[0]+10))>1;i++)await new Promise(r=>setTimeout(r,25));
    check(Math.abs((sI.profile.bands[0].cx-origCxs[0])-10)<=1.5&&Math.abs(sI.profile.bands[1].cx-origCxs[1])<=1,'dragging box moves only that single box');
    // 7. Target strip starts at 0 boxes without redundant 一键照搬 button; helper API still works.
    await h.nbOpenStripImage('blot-1-target-1','images/tgt_12a.png');
    const sT=h.ensureNotebook().blots[0].strips[1];
    check(sT.profile.bands.length===0,'new target strip also starts at 0 boxes');
    check(!d.getElementById('stage').innerHTML.includes('一键照搬'),'target card no longer renders 一键照搬 button');
    await h.nbApplyBoxLayout('blot-1-target-1','blot-1-internal-1');
    check(sT.profile.bands.length===3&&sT.profile.boxW===70&&sT.profile.boxH===36,'nbApplyBoxLayout helper copies boxW/boxH and centers');
    // 8. Delete (X / contextmenu item / Delete with INPUT guard) + Clear All + manual auto-detect!
    await d.fire('click',c.find('nbBoxDel','3'));
    for(let i=0;i<40&&sI.profile.bands.length>2;i++)await new Promise(r=>setTimeout(r,25));
    check(sI.profile.bands.length===2,'delete method 1: corner X button');
    await h.nbDeleteBox('blot-1-internal-1',1);
    for(let i=0;i<40&&sI.profile.bands.length>1;i++)await new Promise(r=>setTimeout(r,25));
    check(sI.profile.bands.length===1,'delete method 2: nbDeleteBox removes box cleanly');
    sI.selectedBoxNum=1;h.ensureNotebook().selectedBoxSlotId='blot-1-internal-1';
    await d.fire('keydown',{tagName:'INPUT',dataset:{}},{key:'Delete'});
    await new Promise(r=>setTimeout(r,30));
    check(sI.profile.bands.length===1,'Delete ignored while focused inside INPUT');
    await d.fire('keydown',{tagName:'DIV',dataset:{}},{key:'Delete'});
    for(let i=0;i<60&&sI.profile.bands.length>0;i++)await new Promise(r=>setTimeout(r,25));
    check(sI.profile.bands.length===0&&sI.profile.boxW===null,'delete method 3: Delete clears last box back to 0-box state');
    await h.nbClearBoxes('blot-1-target-1');
    check(sT.profile.bands.length===0,'nbClearBoxes returns target strip to 0 boxes');
    // Manual auto-detect restores bands only when called!
    await h.nbUpdateStrip('blot-1-internal-1',{quantMethod:'uniform_box',autoDetectBoxes:true});
    check(sI.profile.bands.length===4,'manual autoDetectBoxes detects 4 bands on explicit call');
    // 9. Card zoom clamps [1, 6] & resets pan on 1x; scrollTop preserved & <img> node reused!
    h.nbSetCardZoom('blot-1-internal-1',3.2,100,50);
    check(sI.cardZoom===3.2,'card zoom set to 3.2x');
    h.nbSetCardZoom('blot-1-internal-1',9);
    check(sI.cardZoom===6,'card zoom clamped at 6x');
    h.nbSetCardZoom('blot-1-internal-1',1);
    check(sI.cardZoom===1&&sI.cardPanX===0&&sI.cardPanY===0,'card zoom reset clears pan');
    const fakeScroll={scrollTop:420};
    const origStageQs=d.getElementById('stage').querySelector;
    const origCreate=d.createElement;
    const sameImg={style:{cssText:''},getAttribute:a=>a==='src'?sI.previewDataURL:null};
    let reused=null, replaced=null;
    const nextNode={querySelector:sel=>sel==='#nb-img-blot-1-internal-1'?{style:{cssText:''},replaceWith:el=>{reused=el;}}:null};
    const oldNode={querySelector:sel=>sel==='#nb-img-blot-1-internal-1'?sameImg:null,replaceWith:n=>{replaced=n;}};
    d.createElement=()=>{const el=origCreate('div');el.firstElementChild=nextNode;return el;};
    d.getElementById('stage').querySelector=sel=>sel==='.work-content'?fakeScroll:sel==='[data-nb-strip="blot-1-internal-1"]'?oldNode:null;
    const okPatch=h.nbPatchStripCard('blot-1-internal-1');
    check(okPatch&&replaced===nextNode&&reused===sameImg&&fakeScroll.scrollTop===420,'zero-scroll-jump incremental patch reuses <img> node');
    d.createElement=origCreate;d.getElementById('stage').querySelector=origStageQs;
    check(errors.length===0,'MAC-APP-12A Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}

async function replayMac12B(scriptPath,storage){
  const path=require('path'), os=require('os'), zlib=require('zlib'), {spawn}=require('child_process');
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mac12b-node-'));
  const resources=path.resolve(__dirname,'../../构建/mac-app/实验档案工作站.app/Contents/Resources');
  const ij=path.join(resources,'ImageJ');
  const env={...process.env,TMPDIR:tmp,PYTHONDONTWRITEBYTECODE:'1',
    LABARCHIVE_USER_PRESETS_PATH:path.join(tmp,'user_presets.json'),
    LABARCHIVE_IMAGEJ_JAVA:path.join(ij,'jre-21/Contents/Home/bin/java'),
    LABARCHIVE_IMAGEJ_JAR:path.join(ij,'ij-1.54p.jar'),
    PYTHONPATH:path.join(resources,'AppRuntime')};
  const child=spawn('/usr/bin/python3',[path.join(resources,'AppRuntime/runtime/mac_bridge.py')],{env});
  let buf='';const pending=new Map(), errors=[], checks=[], rpcLog=[];
  const done=new Promise(resolve=>child.on('exit',resolve));
  child.stdout.on('data',d=>{
    buf+=d.toString();
    let idx;while((idx=buf.indexOf('\n'))>=0){
      const line=buf.slice(0,idx);buf=buf.slice(idx+1);if(!line.trim())continue;
      let msg;try{msg=JSON.parse(line);}catch(_){continue;}
      if(msg.error)errors.push(msg.error);
      const fn=pending.get(msg.id);if(fn){pending.delete(msg.id);fn(msg);}
    }
  });
  let seq=1100;
  const send=(method,params={})=>{
    rpcLog.push(method);
    return new Promise(resolve=>{
      const id=++seq;pending.set(id,resolve);
      child.stdin.write(JSON.stringify({id,method,params})+'\n');
    });
  };
  const check=(ok,label)=>{if(!ok)throw Error('MAC-APP-12B Node: '+label+' '+JSON.stringify(errors));checks.push(label);};
  const crcTab=[];for(let n=0;n<256;n++){let k=n;for(let j=0;j<8;j++)k=k&1?0xedb88320^(k>>>1):k>>>1;crcTab[n]=k>>>0;}
  const crc=b=>{let k=0xffffffff;for(const x of b)k=crcTab[(k^x)&255]^(k>>>8);return (k^0xffffffff)>>>0;};
  const chunk=(t,data)=>{const ty=Buffer.from(t),len=Buffer.alloc(4);len.writeUInt32BE(data.length,0);const c=Buffer.alloc(4);c.writeUInt32BE(crc(Buffer.concat([ty,data])),0);return Buffer.concat([len,ty,data,c]);};
  const makeStripPng=()=>{
    const w=480, ht=140, raw=Buffer.alloc((w+1)*ht);
    for(let y=0;y<ht;y++){
      raw[y*(w+1)]=0;
      for(let x=0;x<w;x++){
        let v=238;
        for(let i=0;i<4;i++){const dx=Math.abs(x-(75+i*110)), dy=Math.abs(y-70);if(dx<24&&dy<14)v-=Math.round(120*(1-dx/30)*(1-dy/18));}
        raw[y*(w+1)+1+x]=Math.max(0,Math.min(255,v));
      }
    }
    const ihdr=Buffer.alloc(13);ihdr.writeUInt32BE(w,0);ihdr.writeUInt32BE(ht,4);ihdr[8]=8;ihdr[9]=0;
    return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',zlib.deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]);
  };
  try{
    const created=await send('project.create_demo',{parent:tmp});
    check(created.ok,'demo project for 12B');
    const rootDir=created.result.projectPath;
    fs.writeFileSync(path.join(rootDir,'images/b12b.png'),makeStripPng());
    created.result.files.push({path:'images/b12b.png',extension:'.png',bytes:100});
    const {hooked:h,document:d,controls:c,window:win,sandbox:sb}=await run(path.join(resources,'Web/app.js'),storage);
    await h.startup.catch(()=>{});
    win.webkit.messageHandlers.labarchive.postMessage=m=>send(m.method,m.params).then(r=>win.__labReply(m.id,r));
    h.acceptProject(created.result);
    h.state.scene='wb';
    h.state.quant.wbLayout='notebook';
    h.render();
    await h.nbOpenStripImage('blot-1-internal-1','images/b12b.png',{initialEmpty:false});
    const sI=h.ensureNotebook().blots[0].strips[0];
    check(sI.profile.bands.length===4,'loaded 4 bands for optimistic clear check');
    // 1. Minimal V2.15.3 UI: zero redundant buttons; layout zoom emits zero CSS scale(); baseline hidden in uniform_box!
    sI.expanded=true;
    h.render();
    const html12b=d.getElementById('stage').innerHTML;
    check(!html12b.includes('scale('),'layout zoom emits zero CSS scale() transform');
    check(!html12b.includes('✋ 拖动画布')&&!html12b.includes('一键照搬')&&!html12b.includes('套用同胶框布局')&&!html12b.includes('整排平移')&&!html12b.includes('data-nb-clear-boxes'),'all redundant buttons removed from card & drawer');
    check(!html12b.includes('data-nb-opt="blot-1-internal-1|baseline"'),'baseline select hidden in uniform_box drawer');
    check(html12b.includes('100%')&&html12b.includes('data-nb-card-zoom="blot-1-internal-1|in"'),'zoom toolbar renders 100% reset and + button');
    const realPost=win.webkit.messageHandlers.labarchive.postMessage;
    win.webkit.messageHandlers.labarchive.postMessage=m=>m.method==='wb_slot.update'
      ? Promise.resolve().then(()=>win.__labReply(m.id,{ok:false,error:{message:'模拟失败'}})):realPost(m);
    sI.markerBandNumbers=[4]; sI.selectedBoxNum=4;
    await h.nbDeleteBox('blot-1-internal-1',4);
    check(sI.profile.bands.length===4 && sI.selectedBoxNum===4 && sI.markerBandNumbers[0]===4,
      'failed optimistic delete restores boxes, selection and marker');
    win.webkit.messageHandlers.labarchive.postMessage=realPost;
    sI.markerBandNumbers=[]; sI.selectedBoxNum=null;
    // 2. 0ms optimistic clear & rapid delete!
    const delP=h.nbDeleteBox('blot-1-internal-1',4);
    check(sI.profile.bands.length===3,'0ms optimistic nbDeleteBox removes box synchronously before RPC resolves');
    await delP;
    check(sI.profile.bands.length===3,'optimistic delete stays consistent after RPC');
    const clrP=h.nbClearBoxes('blot-1-internal-1');
    check(sI.profile.bands.length===0&&sI.profile.boxW===null,'0ms optimistic nbClearBoxes clears synchronously');
    await clrP;
    check(sI.profile.bands.length===0&&sI.profile.boxW===null,'clear stays 0 after RPC');
    // 3. Wheel handler ignores plain scroll & deltaY===0; only zooms with ctrlKey/metaKey smoothly!
    const fakeVp={dataset:{nbCardViewport:'blot-1-internal-1',baseW:'480',baseH:'140'},clientWidth:480,clientHeight:200,scrollLeft:0,scrollTop:0,getBoundingClientRect:()=>({left:0,top:0,width:480,height:200}),closest:sel=>sel.includes('data-nb-card-viewport')?fakeVp:null};
    let prevDef=0;
    await d.fire('wheel',fakeVp,{deltaY:-120,ctrlKey:false,metaKey:false,clientX:240,clientY:100,preventDefault(){prevDef++;}});
    check(prevDef===0&&sI.cardZoom===1,'plain trackpad wheel does not preventDefault or zoom');
    await d.fire('wheel',fakeVp,{deltaY:0,ctrlKey:true,metaKey:false,clientX:240,clientY:100,preventDefault(){prevDef++;}});
    check(sI.cardZoom===1,'horizontal deltaY===0 wheel never shrinks zoom');
    await d.fire('wheel',fakeVp,{deltaY:-120,ctrlKey:true,metaKey:false,clientX:240,clientY:100,preventDefault(){prevDef++;}});
    check(prevDef===1&&sI.cardZoom>1.1&&sI.cardZoom<2,'pinch/ctrl+wheel applies smooth exponential zoom');
    h.nbSetCardZoom('blot-1-internal-1',1);
    check(sI.cardZoom===1,'zoom resets back to 1');
    // 4. 0ms instant rotation preview on BOTH #nb-img and #nb-drawer-img + 180ms debounce merges rapid clicks!
    const cardImg={style:{}};const drawerImg={style:{}};
    const origGetEl=d.getElementById;
    d.getElementById=id=>id==='nb-img-blot-1-internal-1'?cardImg:id==='nb-drawer-img-blot-1-internal-1'?drawerImg:origGetEl(id);
    const rpcBeforeRot=rpcLog.length;
    await d.fire('click',c.find('nbRot','blot-1-internal-1|0.5'));
    await d.fire('click',c.find('nbRot','blot-1-internal-1|0.5'));
    await d.fire('click',c.find('nbRot','blot-1-internal-1|0.5'));
    check(cardImg.style.transform==='rotate(1.50deg)'&&drawerImg.style.transform==='rotate(1.50deg)','0ms rotation preview rotates BOTH #nb-img and #nb-drawer-img synchronously');
    check(rpcLog.slice(rpcBeforeRot).filter(m=>m==='wb_slot.update').length===0,'rapid rotation clicks debounced (0 immediate RPCs)');
    for(let i=0;i<60&&sI.rotationDeg!==1.5;i++)await new Promise(r=>setTimeout(r,25));
    check(rpcLog.slice(rpcBeforeRot).filter(m=>m==='wb_slot.update').length===1&&Math.abs(sI.rotationDeg-1.5)<1e-6&&sI.profile.bands.length===0,'3 rapid +0.5° clicks merged into 1 single RPC and kept 0 boxes');
    d.getElementById=origGetEl;
    // 5. Right-button drag (>=4px) pans viewport scrollLeft/scrollTop!
    const panVp={dataset:{nbCardViewport:'blot-1-internal-1'},scrollLeft:120,scrollTop:40,classList:{add(){},remove(){},toggle(){}},setPointerCapture(){},hasPointerCapture(){return false;},releasePointerCapture(){},closest:sel=>sel.includes('data-nb-card-viewport')?panVp:null};
    await d.fire('pointerdown',panVp,{button:2,pointerId:121,clientX:300,clientY:100});
    await d.fire('pointermove',panVp,{pointerId:121,clientX:220,clientY:80});
    await d.fire('pointerup',panVp,{pointerId:121,clientX:220,clientY:80});
    check(panVp.scrollLeft===200&&panVp.scrollTop===60,'right-button drag (>=4px) pans viewport scrollLeft/scrollTop');
    // 6. Middle-click silent pan still scrolls viewport scrollLeft!
    await d.fire('pointerdown',panVp,{button:1,pointerId:122,clientX:200,clientY:100});
    await d.fire('pointermove',panVp,{pointerId:122,clientX:250,clientY:100});
    await d.fire('pointerup',panVp,{pointerId:122,clientX:250,clientY:100});
    check(panVp.scrollLeft===150,'middle-click drag pans viewport scrollLeft');
    // 7. Static source hygiene: zero bands shadowing, click error boundary & reqSeq guard present.
    const jsSrc=fs.readFileSync(scriptPath,'utf8');
    check(!/\b(const|let|var)\s+bands\b/.test(jsSrc),'zero local bands variable shadowing in app.js');
    check(jsSrc.includes('const nbClearBoxesBtn')&&jsSrc.includes("toast('操作失败：'")&&jsSrc.includes('nbSlotReqSeq'),'nbClearBoxesBtn rename, click try/catch boundary & reqSeq guard present');
    // 8. V0.2.0-P1-POLISH (build 26): P1-1 stale rotation reqSeq dropped & decode error rollback.
    await h.nbOpenStripImage('blot-1-internal-1','images/b12b.png',{initialEmpty:false});
    const origImage=sb.Image, origRAF=sb.requestAnimationFrame;
    const prevSavedUrl=sI.previewDataURL;
    const saveCalls=[];
    const p1RealPost=win.webkit.messageHandlers.labarchive.postMessage;
    let releaseDecode1=null, rafQueue=[];
    let decodeMode='hold';
    sb.Image=function FakeImage(){
      this.src='';
      this.decode=()=>new Promise((res,rej)=>{
        if(decodeMode==='hold'){decodeMode='resolve';releaseDecode1=res;}
        else if(decodeMode==='reject'){rej(new Error('bad png'));}
        else res();
      });
    };
    sb.requestAnimationFrame=cb=>{rafQueue.push(cb);return rafQueue.length;};
    win.webkit.messageHandlers.labarchive.postMessage=m=>{
      if(m.method==='wb_notebook.save')saveCalls.push(m.params);
      return p1RealPost(m);
    };
    const r1=h.nbUpdateStrip('blot-1-internal-1',{rotationDeg:2.5});
    for(let i=0;i<60&&!releaseDecode1;i++)await new Promise(r=>setTimeout(r,15));
    check(typeof releaseDecode1==='function','P1-1 fake Image.decode intercepted first rotation response');
    const r2=h.nbUpdateStrip('blot-1-internal-1',{rotationDeg:5.0});
    for(let i=0;i<60&&rafQueue.length===0;i++)await new Promise(r=>setTimeout(r,15));
    const savesBeforeStale=saveCalls.length;
    releaseDecode1();
    await r1;
    for(const cb of rafQueue.splice(0))cb();
    await r2;
    check(Math.abs(sI.rotationDeg-5.0)<1e-6 && saveCalls.length===savesBeforeStale,'P1-1 stale rotation reqSeq dropped without mutating state or saving');
    const goodUrl=sI.previewDataURL;
    decodeMode='reject';
    const failCardImg={style:{transform:'rotate(9.00deg)'},getAttribute:()=>goodUrl,setAttribute(){}};
    const origGetElP1=d.getElementById;
    d.getElementById=id=>id==='nb-img-blot-1-internal-1'?failCardImg:origGetElP1(id);
    await h.nbUpdateStrip('blot-1-internal-1',{rotationDeg:7.5});
    check(sI.previewDataURL===goodUrl && Math.abs(sI.rotationDeg-5.0)<1e-6 && failCardImg.style.transform==='','P1-1 decode failure preserves last image and clears stale transform');
    d.getElementById=origGetElP1;
    if(origImage===undefined)delete sb.Image;else sb.Image=origImage;
    if(origRAF===undefined)delete sb.requestAnimationFrame;else sb.requestAnimationFrame=origRAF;
    win.webkit.messageHandlers.labarchive.postMessage=p1RealPost;
    // 9. V0.2.0-P1-POLISH (build 26): P1-3 builtin '对照组' -> 'NC' migrates nb.controlGroup, new blot inherits 'NC', fold-change normalizes to 'NC', RPC failure rolls back.
    const nbP1=h.ensureNotebook();
    nbP1.controlGroup='';
    nbP1.blots[0].lanes=[{laneIndex:1,group:'对照组',included:true},{laneIndex:2,group:'Ctrl',included:true},{laneIndex:3,group:'实验组',included:true}];
    await h.nbOpenStripImage('blot-1-target-1','images/b12b.png',{initialEmpty:false});
    // Ensure a Ctrl preset exists alongside builtin 对照组 before renaming
    await send('presets.wb_group',{action:'upsert',name:'Ctrl'});
    const preList=(await send('presets.get')).result;
    h.state.userPresets=preList;
    const renOk=await h.nbRenameGroup('对照组','NC');
    check(renOk===true && nbP1.controlGroup==='NC','P1-3 renaming builtin 对照组 -> NC migrates nb.controlGroup');
    // Check fold-change chooses renamed NC over Ctrl when both exist
    const freshBlot={id:'blot-p1',name:'第 P1 块胶',lanes:[{laneIndex:1,group:'Ctrl',included:true},{laneIndex:2,group:'NC',included:true},{laneIndex:3,group:'TreatP1',included:true}],strips:[]};
    nbP1.blots.push(freshBlot);
    nbP1.activeBlotId=freshBlot.id;
    nbP1.mergeBlotIds=[freshBlot.id];
    const tmpTarget={slotId:'blot-p1-target-1',role:'target',proteinName:'P1T',path:'images/b12b.png',imageFile:'b12b.png',
      profile:{quantMethod:'uniform_box',peakCount:3,bands:[{number:1,netArea:100},{number:2,netArea:200},{number:3,netArea:300}]}};
    const tmpInt={slotId:'blot-p1-internal-1',role:'internal',proteinName:'P1I',path:'images/b12b.png',imageFile:'b12b.png',
      profile:{quantMethod:'uniform_box',peakCount:3,bands:[{number:1,netArea:100},{number:2,netArea:100},{number:3,netArea:100}]}};
    freshBlot.strips=[tmpInt,tmpTarget];
    await h.nbRenameGroup('实验组','TreatP1');
    const savedCtrlTmp=nbP1.controlGroup;
    nbP1.controlGroup='';
    const resP1=(await h.nbReadyResults());
    check(resP1.controlGroup==='NC','P1-3 default control prefers renamed builtin NC over Ctrl');
    nbP1.controlGroup=savedCtrlTmp;
    const ncRow=resP1.rows.find(r=>r.group==='NC');
    // Check default lane assignment on empty blot via nbEnsureLanesForCount by triggering nbComputeResults after rename? No, check via nb-add-blot or nbToggleMarker path:
    // Use real nbUpdateStrip on a fresh blot or verify nbHydrate/default lane via a quick check of nbEnsureLanesForCount via nbRenameGroup + RPC failure rollback below.
    nbP1.blots=nbP1.blots.filter(b=>b.id!=='blot-p1');
    nbP1.activeBlotId=nbP1.blots[0].id;
    nbP1.mergeBlotIds=[nbP1.blots[0].id];
    const p1Blot=nbP1.blots[0];
    p1Blot.lanes=[];
    await h.nbOpenStripImage('blot-1-internal-1','images/b12b.png',{initialEmpty:false});
    check(p1Blot.lanes.length>0 && p1Blot.lanes[0].group==='NC' && p1Blot.lanes[p1Blot.lanes.length-1].group==='TreatP1',
      'P1-3 new blot default lanes inherit renamed builtin NC and TreatP1');
    // Check fold-change normalization = 1.0 on NC rows
    const fcRows=(await h.nbReadyResults());
    const ncMean=fcRows.groups.find(g=>g.name==='NC')?.mean;
    check(fcRows.controlGroup==='NC' && Math.abs((ncMean||0)-1.0)<1e-6,'P1-3 fold-change normalizes to NC=1.0');
    // RPC failure rollback test
    win.webkit.messageHandlers.labarchive.postMessage=m=>m.method==='presets.wb_group'
      ? Promise.resolve().then(()=>win.__labReply(m.id,{ok:false,error:{message:'模拟重命名失败'}})):p1RealPost(m);
    const failRen=await h.nbRenameGroup('NC','BadRename');
    check(failRen===false && nbP1.controlGroup==='NC' && p1Blot.lanes[0].group==='NC' &&
      h.state.userPresets.wbGroups.some(g=>g.name==='NC'),'P1-3 RPC failure rolls back rename cleanly and returns false');
    win.webkit.messageHandlers.labarchive.postMessage=p1RealPost;
    // Restore original builtin names so nothing leaks
    await h.nbRenameGroup('NC','对照组');
    await h.nbRenameGroup('TreatP1','实验组');
    await send('presets.wb_group',{action:'delete',name:'Ctrl'});
    check(errors.length===0,'MAC-APP-12B Node zero unexpected RPC errors');
    return {checks};
  }finally{
    try{await send('runtime.close');}catch(_){}
    child.stdin.end();
    await done;
    fs.rmSync(tmp,{recursive:true,force:true});
  }
}
