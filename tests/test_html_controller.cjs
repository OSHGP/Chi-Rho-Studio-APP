'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root=path.resolve(__dirname,'..');
const native=fs.readFileSync(path.join(root,'cef_custom_html_runtime/src/crs_cef_osr_helper.cpp'),'utf8');
const operator=new Function('return ('+native.match(/R"OPERATORJS\(([\s\S]*?)\)OPERATORJS"/)[1]+')')();
const base=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/controller_v2.json')));
const copy=value=>JSON.parse(JSON.stringify(value));
let state=copy(base), calls=[];
global.window={ChiRhoOperatorControls:{version:2,getState:()=>copy(state),activate(id,value){
  calls.push([id,value]);
  if(id==='cities')state.controls[2].value=value;
  else if(id==='era')state.controls[3].value=value;
  else if(id.startsWith('stop-'))state.controls[1].current=id;
  state.revision='r'+(calls.length+1);
}}};
const action=(id,...value)=>operator({action:id,menu_revision:state.revision,...(value.length?{value:value[0]}:{})},true);
(async()=>{
  assert.equal((await operator({},false)).ok,true);
  assert.equal(calls.length,0);
  for(const [id,values] of [['regions',[]],['closed',[]],['missing',[]],['overview',[true]],
    ['cities',[]],['cities',[1]],['cities',[null]],['era',['future']],['era',['unknown']],['era',[{}]]]){
    assert.equal((await action(id,...values)).ok,false,id);
  }
  assert.equal(calls.length,0);
  assert.equal((await action('stop-b')).state.controls[1].current,'stop-b');
  assert.equal((await action('cities',false)).state.controls[2].value,false);
  assert.equal((await action('era','late')).state.controls[3].value,'late');
  assert.equal((await operator({action:'overview',menu_revision:'r1'},true)).ok,false);
  assert.equal(calls.length,3);
  state.controls[1].nodes[0].enabled=false;
  assert.equal((await action('stop-a')).ok,false);
  state=copy(base);
  const invalid=[m=>m.controls[0].icon='../bad.svg',m=>m.controls[0].extra='script',
    m=>m.controls[0].enabled=1,m=>m.controls[0].type='webview',
    m=>m.controls[1].current='regions',m=>m.controls[2].value=0,
    m=>m.controls[3].value='unknown',m=>m.controls[1].nodes[0].children=[],
    m=>m.controls[1].nodes[0].children[0].id='overview',
    m=>m.controls[3].options.push({id:'early',label:'Duplicate'}),
    m=>m.controls[0].id='bad\n'];
  for(const mutate of invalid){state=copy(base);mutate(state);assert.equal((await operator({},false)).ok,false);}
  state=copy(base);let nodes=[{id:'leaf',label:'Leaf'}];
  for(let n=0;n<16;n++)nodes=[{id:'branch-'+n,label:'Branch',children:nodes}];
  state.controls=[{type:'tree',id:'tree',label:'Tree',nodes}];
  assert.equal((await operator({},false)).ok,false);
  state.controls=[{type:'tree',id:'tree',label:'Tree',nodes:Array.from({length:1025},(_,i)=>({id:'x'+i,label:'X'}))}];
  assert.equal((await operator({},false)).ok,false);
  state.controls=[{type:'tree',id:'tree',label:'Tree',nodes:Array.from({length:1024},(_,i)=>({id:'x'+i,label:'Ж'.repeat(160)}))}];
  assert.equal((await operator({},false)).ok,false);
  state=copy(base);
  const validAPI=window.ChiRhoOperatorControls;
  validAPI.activate=()=>{window.ChiRhoOperatorControls={...validAPI};};
  assert.equal((await action('overview')).ok,false);
  console.log('PASS: actual native Controller v2 operation: typed values, tree leaves, inherited disabled state, stale revision, strict schema and data bounds.');
})().catch(error=>{console.error(error);process.exitCode=1;});
