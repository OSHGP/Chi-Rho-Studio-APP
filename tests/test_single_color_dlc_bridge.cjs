'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const renderer=fs.readFileSync(path.join(root,'templates/standard_renderer/index.html'),'utf8');
const start=renderer.indexOf('function workerDrawingAppearance()');
const end=renderer.indexOf('function syncWorkerBackground(',start);
assert(start>=0 && end>start);
const drawingCode=renderer.slice(start,end);
function appearance(singleColor,theme='9, 18, 27') {
 const stage={classList:{contains:()=>true},dataset:{}};
 const sandbox={stage,backgroundHost:{parentElement:{}},document:{hidden:false},embeddedOutput:false,embeddedRendererActive:true,
  getComputedStyle:()=>({getPropertyValue:key=>key==='--crs-single-color'?singleColor:key==='--crs-background-rgb'?theme:'',display:'block',opacity:'1'})};
 vm.createContext(sandbox);vm.runInContext(drawingCode+'\nresult=workerDrawingAppearance();',sandbox);
 return sandbox.result;
}
assert.equal(appearance('#235789').colors.singleColor,'#235789');
assert.equal(appearance('#000000').colors.singleColor,'#000000');
assert.equal(appearance('#FFFFFF').colors.singleColor,'#FFFFFF');
assert.equal(appearance('#235789').colors.background,'#09121b','Custom color must not replace the Theme palette');
assert.equal(appearance('url(https://example.invalid/x)').colors.singleColor,'#09121b');
assert.equal(appearance('var(--church-background)').colors.singleColor,'#09121b');
assert.equal(appearance('#123456').colors.singleColor,'#123456');
assert.equal(appearance('#abcdef').colors.singleColor,'#abcdef','Independent snapshots retain independent custom colors');
const bootstrap=fs.readFileSync(path.join(root,'templates/component_html/bootstrap.js'),'utf8').replace('__CRS_HOST_ORIGIN__',JSON.stringify('http://127.0.0.1:8765'));
function bridge() {
 const properties=new Map();const parent={postMessage:()=>{}};let handler;
 const stage={style:{setProperty:(k,v)=>properties.set(k,v)},classList:{toggle:()=>{}}};
 const sandbox={parent,document:{getElementById:()=>stage,getAnimations:()=>[]},window:{addEventListener:(name,fn)=>{handler=fn;}},requestAnimationFrame:fn=>fn()};
 vm.createContext(sandbox);vm.runInContext(bootstrap,sandbox);
 return {properties,send:(state,origin='http://127.0.0.1:8765',source=parent)=>handler({source,origin,data:{type:'crs-worker-state',state}})};
}
for(const color of ['#235789','#000000','#FFFFFF']){
 const view=bridge();view.send(appearance(color));
 assert.equal(view.properties.get('--crs-single-color'),color);
 assert.equal(view.properties.get('--crs-background'),'#09121b');
 assert.match(view.properties.get('--crs-single-color-rgb'),/^\d+,\d+,\d+$/);
}
const untrusted=bridge();untrusted.send({colors:{singleColor:'#123456'}},'https://example.invalid');assert.equal(untrusted.properties.size,0);
untrusted.send({colors:{singleColor:'#123456'}},undefined,{});assert.equal(untrusted.properties.size,0);
const invalid=bridge();invalid.send({colors:{singleColor:'url(https://example.invalid/x)'}});assert.equal(invalid.properties.has('--crs-single-color'),false);
console.log('Single Color DLC bridge: custom/Theme palette, black/white, independent snapshots and message/color validation passed.');
