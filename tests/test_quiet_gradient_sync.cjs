const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
const code=source.split('// BEGIN QUIET GRADIENT')[1].split('// END QUIET GRADIENT')[0];
let now=1000;
const config={active:true,animate:true,mode:'scroll',direction:'right_to_left',speed:1,angle:0,gentle:false,intensity:65,colors:['#663399','#AA8899','#DDCCAA']};
function renderer(){
 let id=0,frames=new Map(),phase=-1,draws=0;const events={};
 const ctx={clearRect(){draws++},fillRect(){},createPattern(){return {setTransform(){}}},createRadialGradient(){return {addColorStop(){}}}};
 const canvas={style:{},getContext:()=>ctx,getBoundingClientRect:()=>({width:1280,height:720})};
 const env={Date:{now:()=>(now+10000)*1000},estimatedServerNow:()=>now,document:{hidden:false,getElementById:()=>canvas,createElement:()=>({getContext:()=>ctx}),addEventListener(k,f){events[k]=f},removeEventListener(){}},window:{addEventListener(){},removeEventListener(){}},ResizeObserver:class{observe(){}disconnect(){}},DOMMatrix:class{translate(){return this}rotate(){return this}scale(){return this}},requestAnimationFrame(f){frames.set(++id,f);return id},cancelAnimationFrame(i){frames.delete(i)}};
 vm.createContext(env);vm.runInContext(code+'\nglobalThis.controller=quietGradient;',env);
 const pose=env.quietGradientPose;env.quietGradientPose=(p,...args)=>{phase=p;return pose(p,...args)};
 return {env,events,controller:env.controller,setOffset(v){vm.runInContext(`gradientClockOffsetSeconds=${v}`,env)},get phase(){return phase},get draws(){return draws},
   tick(t){const pending=[...frames.values()];frames.clear();pending.forEach(f=>f(t));assert(frames.size<=1)},
   hide(value){env.document.hidden=value;events.visibilitychange()}};
}
const timeline={phase:0,rate:1/90,timestamp:1000};
const preview=renderer();preview.controller.syncTimeline(timeline);preview.controller.update(config);preview.tick(0);
now=1045;preview.tick(45000);
const obs=renderer();obs.setOffset(10000);obs.controller.syncTimeline(timeline);obs.controller.update(config);obs.tick(0);
assert.equal(preview.phase,.5);assert.equal(obs.phase,preview.phase);
// Different cadence and a long stall must not produce different motion phases.
now=1050;obs.tick(5000);now=1060;preview.tick(60000);obs.tick(15000);
assert.equal(preview.phase,obs.phase);assert(Math.abs(preview.phase-2/3)<1e-12);
preview.hide(true);now=1090;obs.tick(45000);preview.hide(false);assert.equal(preview.phase,obs.phase);
// Idle/back and Theme changes preserve the shared phase without drawing hidden content.
preview.controller.update({...config,active:false});now=1090;
preview.controller.update({...config,colors:['#123456','#654321','#ABCDEF']});
assert.equal(preview.phase,obs.phase);
// Refresh late, even after a renderer was hidden, rejoins the same phase.
const refreshed=renderer();refreshed.controller.syncTimeline(timeline);refreshed.controller.update(config);assert.equal(refreshed.phase,1);
const stopped={phase:1,rate:0,timestamp:1090};
for(const r of [preview,obs]){r.controller.syncTimeline(stopped);r.controller.update({...config,animate:false})}
now=1200;for(const r of [preview,obs]){r.hide(true);r.hide(false);assert.equal(r.phase,0)}
const fast={phase:1,rate:1/6,timestamp:1200};
for(const r of [preview,obs]){r.controller.syncTimeline(fast);r.controller.update({...config,speed:100});r.tick(0)}
now=1206;preview.tick(6000);obs.tick(6000);assert.equal(preview.phase,2);assert.equal(obs.phase,2);
// Timeline heartbeats must not reset RAF or rebuild the visual configuration.
const before=preview.draws;preview.controller.syncTimeline({phase:2,rate:1/6,timestamp:1206});preview.controller.update({...config,speed:100});assert.equal(preview.draws,before);
// A separate inspection/Presentation renderer still uses its local clock.
const independent=renderer();independent.controller.update(config);assert.equal(independent.phase,0);
// Details captures its position; all newly opened views use that saved phase.
independent.tick(0);independent.tick(100);
assert(independent.phase>0);
const localPhase=independent.phase;
independent.controller.update({...config,animate:false,frozenPhase:localPhase});
const lateStatic=renderer();lateStatic.controller.update({...config,animate:false,frozenPhase:localPhase});
assert.equal(independent.phase,localPhase);assert.equal(lateStatic.phase,localPhase);
independent.hide(true);independent.hide(false);assert.equal(independent.phase,localPhase);
independent.controller.update({...config,frozenPhase:localPhase});assert.equal(independent.phase,localPhase);
// Both motion types use the same still pose across local and shared renderers,
// even when an incoming timeline is still moving during an appearance change.
for(const mode of ['scroll','orbital']) {
 const still={...config,mode,animate:false,frozenPhase:2.375};
 for(const r of [preview,obs,independent,lateStatic]) {
  r.controller.update(still);assert.equal(r.phase,2.375);
  r.controller.update({...still,colors:['#123456','#654321','#ABCDEF']});
  assert.equal(r.phase,2.375);
  r.controller.update({...still,active:false});r.controller.update(still);
  assert.equal(r.phase,2.375);
 }
}
console.log('PASS: saved shared/local Animate-off composition, late opening, Theme changes, hide/show, inactive/back and retained local resume position.');
for(const m of source.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g))new vm.Script(m[1]);
console.log('PASS: late join, refresh, divergent cadence, long stall, hide/resume, pause, speed continuity, heartbeat stability and independent local clock; full renderer syntax.');

// Exercise the production embedded message guard, including stale outgoing layers.
const marker='if (embeddedOutput) {\n  window.addEventListener("message", event => {';
const handlerCode=source.slice(source.indexOf(marker),source.indexOf('let lastSettingsPreviewRevision'));
let listener,updates=0;const parent={postMessage(){}};
const guarded={embeddedOutput:true,parent,location:{origin:'http://127.0.0.1:8765'},window:{addEventListener(k,f){listener=f}},currentState:{revision:7},quietGradient:{syncTimeline(){updates++}},gradientClockOffsetSeconds:null};
vm.createContext(guarded);vm.runInContext(handlerCode,guarded);
const message={type:'chi-rho-gradient-clock',revision:7,offsetSeconds:10000,timeline};
listener({origin:'http://other',source:parent,data:message});assert.equal(updates,0);
listener({origin:guarded.location.origin,source:{},data:message});assert.equal(updates,0);
listener({origin:guarded.location.origin,source:parent,data:{...message,revision:8}});assert.equal(updates,0);
listener({origin:guarded.location.origin,source:parent,data:message});assert.equal(updates,1);
const shell=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/output_shell.html'),'utf8');
for(const m of shell.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g))new vm.Script(m[1]);
const clockCode=shell.slice(shell.indexOf('    const receivedAt = Date.now()/1000;'),shell.indexOf('    consecutiveStatePollFailures = 0;',shell.indexOf('    const receivedAt = Date.now()/1000;')));
const sent=[];const shellEnv={Date:{now:()=>11002000},requestedAt:11000,state:{server_time:1001,gradient_timeline:timeline,revision:7},frames:[{},{}],send:(i,m)=>sent.push([i,m])};
vm.createContext(shellEnv);vm.runInContext(clockCode,shellEnv);
assert.equal(sent.length,2);assert.equal(sent[0][1].offsetSeconds,10000);assert.equal(shellEnv.state.gradient_clock_offset,10000);
console.log('PASS: differing client/server clocks, initial shell calibration, authenticated parent messages and outgoing revision guard.');

// Execute the production appearance-to-controller wiring for every role.
const wiring=source.slice(source.indexOf('  if (embeddedOutput && Number.isFinite(state.gradient_clock_offset))'),source.indexOf('  const capabilities = state.background_capabilities || {};',source.indexOf('  if (embeddedOutput && Number.isFinite(state.gradient_clock_offset))')));
for(const role of ['preview','output','presentation','settings-preview']) {
 const r=renderer();
 const state={background_animate:false,background_gradient_phase:2.375,
   gradient_timeline:{phase:9,rate:.1,timestamp:now},
   gradient_preview_timeline:role==='settings-preview'?{phase:2.375,rate:0,timestamp:now}:null};
 const env={embeddedOutput:false,state,role,queueThumbnailMode:false,quietGradient:r.controller,
   backgroundId:'gradient',backgroundImageSource:false,themeColors:{primary:'#663399',secondary:'#AA8899',accent:'#DDCCAA'}};
 vm.runInNewContext(wiring,env);assert.equal(r.phase,2.375);
}
console.log('PASS: production Preview/OBS/Presentation/Details wiring uses the saved frozen position.');
