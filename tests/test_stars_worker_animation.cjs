const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../chi_rho_studio/component_packages/bundled/backgrounds/stars/worker.js'),'utf8');
function fixture(now=1000){
  const calls=[],timers=new Map();let id=0;
  const gradient={addColorStop(){}};
  const ctx={createLinearGradient:()=>gradient,createRadialGradient:()=>gradient,clearRect(){},fillRect(){},beginPath(){},arc(){},fill(){},drawImage(...args){calls.push(args.slice(1));}};
  const c={onmessage:null,Math,Number,Date:{now:()=>c.now},performance:{now:()=>c.now},now,
    OffscreenCanvas:class{getContext(){return ctx;}},setTimeout(fn){timers.set(++id,fn);return id;},clearTimeout(id){timers.delete(id);},postMessage(){}};
  vm.createContext(c);vm.runInContext(source,c);
  const state={width:1280,height:720,animate:true,visible:true,gentle:false,speed:35,direction:'right_to_left',flareIntensity:.6,intensity:.5,
    colors:{textPrimary:'#ffffff',accentSecondary:'#abcdef',background:'#05080c',backgroundAlt:'#101820',primary:'#123456'},
    timeline:{css_time_ms:48000,css_rate:1,timestamp_ms:1000}};
  c.onmessage({data:{type:'init',canvas:{getContext:()=>ctx},state}});
  return {c,state,calls,timers,read:s=>vm.runInContext(s,c),update:s=>c.onmessage({data:{type:'state',state:s}})};
}
const preview=fixture(),obs=fixture(6000);
preview.c.now=6000;vm.runInContext('tick()',preview.c);
assert.equal(preview.read('clock'),obs.read('clock'));
assert.equal(preview.read('stars.length'),160);
assert.equal(preview.read('paletteKey'),'#ffffff|#abcdef|0.6');
const paused={...obs.state,animate:false,timeline:{css_time_ms:53000,css_rate:0,timestamp_ms:6000}};
obs.update(paused);const held=obs.read('clock');obs.c.now=60000;obs.update(paused);
assert.equal(obs.read('clock'),held);assert.equal(obs.timers.size,0);
obs.update({...paused,flareIntensity:0,intensity:0});assert.equal(obs.read('flareIntensity'),0);assert.equal(obs.read('intensity'),0);
for(const direction of ['left_to_right','right_to_left','up_to_down','down_to_up']){
  obs.update({...paused,direction});assert.equal(obs.read('direction'),direction);
}
obs.update({...obs.state,visible:false});assert.equal(obs.timers.size,0);
obs.update({...obs.state,gentle:true});assert.equal(obs.read('gentle'),true);assert.equal(obs.read('duration'),43.5*2.8);
// Appearance refreshes replace the timer rather than accumulating animation loops.
for(let i=0;i<10;i++)obs.update(obs.state);assert.equal(obs.timers.size,1);
assert.doesNotMatch(source,/document\.|window\.|getComputedStyle|fetch\(/);
const bridge=fs.readFileSync(path.join(__dirname,'../templates/component_worker/bootstrap.js'),'utf8').replace('__CRS_HOST_ORIGIN__','"http://127.0.0.1:8765"');
let listener,payload;
const parent={postMessage(){}};
const context={parent,innerWidth:1280,innerHeight:720,document:{getElementById:()=>({transferControlToOffscreen:()=>({})})},
  window:{addEventListener(type,fn){if(type==='message')listener=fn;}},ResizeObserver:class{observe(){}},
  Worker:class{postMessage(m){payload=m.state;}terminate(){}}};
vm.createContext(context);vm.runInContext(bridge,context);
listener({source:parent,origin:'http://127.0.0.1:8765',data:{type:'crs-worker-state',state:{...obs.state,text:'PRIVATE',url:'/api/state'}}});
assert.equal(payload.direction,'right_to_left');assert.equal(payload.flareIntensity,.6);
assert.equal(payload.colors.accentSecondary,'#abcdef');assert.equal(payload.timeline.css_time_ms,48000);
assert.equal(payload.text,undefined);assert.equal(payload.url,undefined);
console.log('PASS: seeded Stars, synchronized playhead, pause, zero flare/intensity, directions, gentle motion, single timer and appearance-only bridge.');
