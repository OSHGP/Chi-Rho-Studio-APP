'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/../templates/component_html/bootstrap.js','utf8')
  .replace('__CRS_HOST_ORIGIN__',JSON.stringify('http://127.0.0.1:8765'));
const properties={},classes={},messages=[];
let receive;
const parent={postMessage:(message,origin)=>messages.push({message,origin})};
const sandbox={parent,Number,Math,Object,parseInt,
  window:{addEventListener:(_name,fn)=>{receive=fn;}},
  document:{getAnimations:()=>[],getElementById:()=>({style:{setProperty:(key,value)=>{properties[key]=value;}},
    classList:{toggle:(key,value)=>{classes[key]=value;}}})},
  requestAnimationFrame:fn=>fn()};
vm.createContext(sandbox);vm.runInContext(source,sandbox);
assert.equal(messages[0].message.type,'crs-worker-ready');
const state={text:'PRIVATE SCRIPTURE',colors:{primary:'#abcdef',accent:'url(/api/state)'},
  animate:true,gentle:true,visible:true,speed:10000,rotation:-5};
const emit=(origin,who=parent)=>receive({origin,source:who,data:{type:'crs-worker-state',state}});
emit('http://127.0.0.1:8766');emit('http://127.0.0.1:8765',{});
assert.equal(Object.keys(properties).length,0);
emit('http://127.0.0.1:8765');
assert.equal(properties['--crs-primary'],'#abcdef');
assert.equal(properties['--crs-primary-rgb'],'171,205,239');
assert.equal(properties['--crs-accent'],undefined);
assert.equal(properties['--crs-background-rotation'],'0');
assert.equal(properties['--crs-motion-duration'],'48s');
assert(!JSON.stringify(properties).includes('PRIVATE SCRIPTURE'));
state.animate=false;state.visible=false;emit('http://127.0.0.1:8765');
assert.equal(properties['--crs-animation-play-state'],'paused');
assert.equal(classes['motion-off'],true);
state.frost=0;state.iceCoverage=50;state.colors.cardBackground='#123456';emit('http://127.0.0.1:8765');
assert.equal(properties['--crs-card-frost'],'0');
assert.equal(properties['--crs-card-ice-coverage'],'1');
assert.equal(properties['--crs-card-background-rgb'],'18,52,86');
console.log('PASS: HTML/CSS bridge authenticates the host, bounds controls, accepts only colors and excludes text.');
