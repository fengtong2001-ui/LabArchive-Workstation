const {JSDOM}=require("jsdom"),fs=require('fs'),assert=require('node:assert/strict'),{createCanvas}=require('@napi-rs/canvas');
const path=require('node:path'),os=require('node:os');
const src=fs.readFileSync(path.join(__dirname,'../../工作台.html'),'utf8');
const output=fs.mkdtempSync(path.join(os.tmpdir(),'lab-wb-'));
function create(storage){
 const dom=new JSDOM(src,{url:'https://local.invalid/',runScripts:'dangerously',pretendToBeVisual:true,beforeParse(w){
   w.innerWidth=1440;w.innerHeight=900;w.Blob=Blob;
   if(storage)w.localStorage.setItem('labarchive.wb.demo.1',storage);
   const native=w.document.createElement.bind(w.document);
   w.document.createElement=(tag,...args)=>tag==='canvas'?createCanvas(480,144):native(tag,...args);
   w.HTMLElement.prototype.setPointerCapture=()=>{};
 }});
 return dom.window;
}
(async()=>{
const win=create(),doc=win.document,ev=q=>win.eval(q),get=k=>doc.querySelector('[data-act="'+k+'"]');
const click=k=>{assert.ok(get(k),k);get(k).dispatchEvent(new win.MouseEvent('click',{bubbles:true}))};
const key=(key,c={})=>doc.dispatchEvent(new win.KeyboardEvent('keydown',{key,bubbles:true,...c}));
const check=(expr,val)=>assert.equal(ev(expr),val,expr);
function pointer(type,x,y,target=doc.getElementById('desk')){
 target.dispatchEvent(new win.PointerEvent('pointer'+type,{bubbles:true,isPrimary:true,pointerId:1,clientX:x,clientY:y,button:0}));
}
function scale(){
 const svg=doc.querySelector('svg');
 Object.defineProperty(svg,'width',{value:{baseVal:{value:1440}},configurable:true});
 svg.getBoundingClientRect=()=>({left:0,top:0,width:1440});
}
check('rows.length',7);
const before=ev('JSON.stringify(rows)');click('measure');check('rows.length',8);check('rows[7].mean.toFixed(2)','137.59');
key('m');check('rows.length',8);
key('n');check('image',2);key('m');check('rows.length',9);check('rows[8].i',2);
check('JSON.stringify(rows.slice(0,7))',before);
click('close-wb');check('panes.join()','ij,xl');click('toggle-pr');check('panes.join()','ij,xl,pr');
check('groups().length',3);click('sd');check('metric','sd');check('groups()[2].sd',null);
click('row-0');check('image',0);check('JSON.stringify(roi)',ev('JSON.stringify(rect(0))'));
check('groups()[0].avg.toFixed(2)','158.04');check('groups()[0].sd.toFixed(2)','23.47');
key('z',{ctrlKey:true});check('rows.length',8);check('groups().length',2);
key('z',{metaKey:true,shiftKey:true});check('rows.length',9);
click('close-xl');click('close-ij');click('toggle-xl');click('toggle-ij');check('rows.length',9);
click('close-pr');click('toggle-wb');check('panes.join()','wb,xl,ij');
scale();const x=ev('slots[1].x'),dest=ev('slots[2].x');
pointer('down',x+50,105,get('drag-xl'));pointer('move',dest+50,105);pointer('up',dest+50,105);
check('panes.join()','wb,ij,xl');
click('img-3');scale();
const {x:l,y:b,u}=ev('area');
pointer('down',l+2*u,b+3*u,get('canvas'));pointer('move',l+4*u,b+5*u);pointer('up',l+4*u,b+5*u);
check('JSON.stringify(roi)','{"x":2,"y":3,"w":2,"h":2}');
click('measure');check('rows.length',10);
check('rows[9].mean',ev('([1442,1443,1922,1923].reduce((n,j)=>n+images[3].pix[j],0))/4'));
click('close-wb');click('analyze');check('groups().length',4);check('rows.length',10);
click('close-pr');click('toggle-pr');check('rows.length',10);
click('toggle-wb');click('max-ij');check('slots.length',1);key('Escape');check('slots.length',4);
const blob=ev('workbook()');fs.writeFileSync(output+'/test.xlsx',Buffer.from(await blob.arrayBuffer()));
const restore=create(win.localStorage.getItem('labarchive.wb.demo.1'));
assert.equal(restore.eval('JSON.stringify(rows)'),ev('JSON.stringify(rows)'));
assert.equal(restore.eval('panes.join()'),'wb,ij,xl,pr');
for(const k of ['wb','ij','xl','pr'])click('close-'+k);click('default');check('rows.length',10);
ev('for(let j=0;j<24;j++){roi=moved(roi,1,0);append()}draw()');check('rows.length',34);click('pageup');click('pagedown');click('undo');check('rows.length',33);
console.log(output+'/test.xlsx');
for(const [width,height] of [[1024,700],[1440,900],[1920,1080]]){
 win.innerWidth=width;win.innerHeight=height;
 for(let bits=0;bits<16;bits++){
   ev('panes=methods.filter((k,i)=>('+bits+'>>i)&1);draw()');
   check('slots.length===panes.length',true);
   for(const rect of doc.querySelectorAll('rect')){
    for(const attr of ['x','y','width','height'])assert.ok(Number.isFinite(+rect.getAttribute(attr))&&+rect.getAttribute(attr)>=0,rect.outerHTML);
   }
 }
}
const sharp=require('sharp');
for(const [name,code] of [['layout','reset()'],['prism','reset(); append(); panes=analysis.slice()']]){
 win.innerWidth=1440;win.innerHeight=900;
 const svg=ev(code+';saved=false;render(1440,900)');
 await sharp(Buffer.from(svg),{density:144}).png().toFile(path.join(output,name+'.png'));
}
console.log('OK DOM actions / M N / undo redo / views / drag reorder / ROI pixels / table / Prism / reopen / pagination / XLSX');
win.close();restore.close();
})().catch(e=>{console.error(e);process.exit(1)})
