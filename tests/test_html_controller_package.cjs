'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const code=fs.readFileSync(path.join(root,'examples/controller-test/controller.js'),'utf8');
const native=fs.readFileSync(path.join(root,'cef_custom_html_runtime/src/crs_cef_osr_helper.cpp'),'utf8');
const operation=new Function('return ('+native.match(/R"OPERATORJS\(([\s\S]*?)\)OPERATORJS"/)[1]+')')();
let listener;
const elements=new Map();
const document={getElementById(id){if(!elements.has(id))elements.set(id,{style:{},attrs:{},setAttribute(k,v){this.attrs[k]=v;}});return elements.get(id);}};
const browser={addEventListener(type,handler){if(type==='message')listener=handler;}};browser.parent=browser;
vm.runInNewContext(code,{window:browser,document,console});
global.window=browser;
function deliver(layout='All controls',start='overview',cities=true,era='early'){
 listener({source:browser,data:{type:'chi-rho-scene-state',schema:'chi-rho-studio.scene-state',version:1,controls:{layout,start,cities,era}}});
}
const api=browser.ChiRhoOperatorControls;
const act=(id,...value)=>operation({action:id,menu_revision:api.getState().revision,...(value.length?{value:value[0]}:{})},true);
(async()=>{
 assert.throws(()=>api.getState());assert.throws(()=>browser.ChiRhoViewState.capture());
 deliver();
 const initial=JSON.stringify(browser.ChiRhoViewState.capture());
 assert.equal((await operation({},false)).ok,true);
 assert.equal(JSON.stringify(browser.ChiRhoViewState.capture()),initial);
 assert.equal((await act('stop-b')).ok,true);
 assert.equal(browser.ChiRhoViewState.capture().destination,'stop-b');
 assert.equal((await act('cities',false)).ok,true);
 assert.equal(elements.get('cities').style.display,'none');
 assert.equal((await act('era','late')).ok,true);
 assert.equal(elements.get('land').attrs.fill,'#c4a77a');
 const remembered=browser.ChiRhoViewState.capture();
 deliver();assert.deepEqual(browser.ChiRhoViewState.capture(),remembered); // Repeated initial delivery never resets live state.
 await act('overview');assert.equal(browser.ChiRhoViewState.capture().destination,'overview');
 browser.ChiRhoViewState.restore(remembered);
 assert.deepEqual(browser.ChiRhoViewState.capture(),remembered);
 assert.throws(()=>browser.ChiRhoViewState.restore({destination:'missing',cities:true,era:'early'}));
 deliver('Tree only');assert.deepEqual(Array.from(api.getState().controls,c=>c.type),['tree']);
 assert.equal((await operation({},false)).ok,true);
 assert.equal((await act('overview')).ok,false);
 assert.equal((await act('stop-c')).ok,true);
 deliver('Buttons only');assert.ok(api.getState().controls.every(c=>c.type==='button'));
 assert.equal((await operation({},false)).ok,true);
 assert.equal((await act('stop-a')).ok,true);
 assert.equal((await act('cities',true)).ok,false);
 console.log('PASS: actual demonstration package API, initial-state readiness, authored layouts, live values, view capture/restore and fixed native operation.');
})().catch(error=>{console.error(error);process.exitCode=1;});
