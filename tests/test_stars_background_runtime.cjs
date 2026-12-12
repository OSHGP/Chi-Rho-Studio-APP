const fs = require('fs');
const vm = require('vm');
const assert = require('assert/strict');
const source = fs.readFileSync(__dirname + '/../chi_rho_studio/component_packages/bundled/backgrounds/stars/script.js', 'utf8');
function fixture() {
  const classes = new Set(), listeners = new Map(), frames = new Map();
  const calls = [], paintRects = []; let serial = 0, observer;
  const palette = {'--crs-text-primary':'#ffffff','--crs-accent-secondary':'#8fd5f5','--crs-motion-speed':'43.5s','--crs-motion-direction':'right_to_left'};
  const stage = {dataset:{backgroundId:'stars'},classList:{contains:c=>classes.has(c)}};
  const host = {clientWidth:1280,clientHeight:720,children:[],appendChild(c){this.children.push(c)}};
  function add(type, fn){if(!listeners.has(type))listeners.set(type,new Set());listeners.get(type).add(fn)}
  function remove(type,fn){listeners.get(type)?.delete(fn)}
  function emit(type,detail){for(const fn of [...(listeners.get(type)||[])])fn({detail})}
  const document = {hidden:false,getElementById:id=>id==='stage'?stage:host,addEventListener:add,removeEventListener:remove,
    createElement(){const node={setAttribute(){},remove(){host.children=host.children.filter(c=>c!==node)},getContext(){return {
      clearRect(){if(host.children.includes(node))calls.length=0},drawImage(...args){if(host.children.includes(node))calls.push(args.slice(1))},
      createRadialGradient(){return{addColorStop(){}}},fillRect(...args){paintRects.push(args)},beginPath(){},arc(){},fill(){},
    }}};return node}};
  const env={document,window:{addEventListener:add,removeEventListener:remove},getComputedStyle:()=>({getPropertyValue:key=>palette[key]||''}),
    ResizeObserver:class{constructor(fn){this.fn=fn;this.disconnected=false;observer=this}observe(){}disconnect(){this.disconnected=true}},
    requestAnimationFrame:fn=>{frames.set(++serial,fn);return serial},cancelAnimationFrame:id=>frames.delete(id),Math};
  const context=vm.createContext(env);
  const run=()=>vm.runInContext(source,context);
  const step=ms=>{for(const [id,fn] of [...frames]){frames.delete(id);fn(ms)}};
  return {stage,host,classes,listeners,frames,calls,paintRects,palette,document,run,step,emit,observer:()=>observer};
}
const f=fixture();f.classes.add('motion-off');f.run();
assert.equal(f.host.children.length,1);assert.equal(f.frames.size,0);
assert(f.calls.length>=160);assert(new Set(f.calls.map(c=>c[0].toFixed(1))).size>100);
const staticImage=JSON.stringify(f.calls);
f.paintRects.length=0;f.palette['--crs-background-flare-intensity']='0';f.emit('chi-rho-state');
assert.equal(f.paintRects.length,3,'zero flare generates only halo rectangles, no ray arms');
const pointsOnly=JSON.stringify(f.calls);assert.equal(f.frames.size,0);
f.paintRects.length=0;f.palette['--crs-background-flare-intensity']='1';f.emit('chi-rho-state');
assert(f.paintRects.length>100,'full flare regenerates ray sprites');
assert.notEqual(JSON.stringify(f.calls),pointsOnly);assert.equal(f.frames.size,0);
delete f.palette['--crs-background-flare-intensity'];f.emit('chi-rho-state');
assert.equal(JSON.stringify(f.calls),staticImage);

f.emit('chi-rho-state');assert.equal(JSON.stringify(f.calls),staticImage);
f.classes.delete('motion-off');f.emit('chi-rho-state');assert.equal(f.frames.size,1);
for(let i=0;i<10;i++)f.emit('chi-rho-state');assert.equal(f.frames.size,1);
f.step(0);f.step(40);assert.notEqual(JSON.stringify(f.calls),staticImage);
let timestamp=40;
for(const direction of ['left_to_right','right_to_left','up_to_down','down_to_up']){
  f.palette['--crs-motion-direction']=direction;f.emit('chi-rho-state');
  const before=f.calls[0].slice();f.step(timestamp+=40);f.step(timestamp+=40);
  const after=f.calls[0];
  if(direction==='left_to_right')assert(after[0]>before[0]);
  if(direction==='right_to_left')assert(after[0]<before[0]);
  if(direction==='up_to_down')assert(after[1]>before[1]);
  if(direction==='down_to_up')assert(after[1]<before[1]);
}
f.classes.add('motion-reduced');f.emit('chi-rho-state');assert(f.calls.length<120);
f.document.hidden=true;f.emit('visibilitychange');assert.equal(f.frames.size,0);
f.document.hidden=false;f.emit('visibilitychange');assert.equal(f.frames.size,1);
f.classes.add('motion-off');f.emit('chi-rho-state');assert.equal(f.frames.size,0);assert(f.calls.length>0);
f.emit('chi-rho-component-unload',{kind:'card'});assert.equal(f.host.children.length,1);
f.emit('chi-rho-component-unload',{kind:'background'});assert.equal(f.host.children.length,0);
assert.equal(f.frames.size,0);assert(f.observer().disconnected);
for(const group of f.listeners.values())assert.equal(group.size,0);
f.classes.delete('motion-reduced');f.run();assert.equal(JSON.stringify(f.calls),staticImage);
f.host.clientWidth=960;f.host.clientHeight=720;f.observer().fn();assert.equal(f.host.children[0].width,960);
f.emit('chi-rho-component-unload',{kind:'background'});
console.log('Stars runtime checks passed: visible/deterministic static field, one loop, four Directions, Gentle Motion, hidden pause/resume, resize, and complete unload.');
