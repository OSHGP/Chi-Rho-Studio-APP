// Production output-shell lifecycle and compositing-model regression checks.
// This VM does not stand in for a browser compositor or an OBS visual test.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const html=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/output_shell.html'),'utf8');
const css=html.match(/<style>([\s\S]*?)<\/style>/)[1];
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
assert.match(css,/\.output-crossfade\s*\{[\s\S]*?isolation:\s*isolate/);
assert.match(css,/\.output-crossfade\s*>\s*\.output-layer\s*\{\s*mix-blend-mode:\s*plus-lighter/);

// Independent premultiplied-alpha reference: opaque backgrounds must not
// expose the camera; transparency must interpolate without a black matte.
const mix=(a,b,t)=>a.map((value,i)=>value*(1-t)+b[i]*t);
const premultiply=(rgb,alpha)=>[...rgb.map(c=>c*alpha),alpha];
const overCamera=(pixel,camera)=>pixel.slice(0,3).map((c,i)=>c+camera[i]*(1-pixel[3]));
const near=(actual,expected)=>actual.forEach((value,i)=>assert.ok(Math.abs(value-expected[i])<1e-12));
for(const t of [0,.1,.25,.5,.75,.9,1]) {
  const opaque=mix(premultiply([1,0,0],1),premultiply([0,0,1],1),t);
  assert.equal(opaque[3],1);
  near(overCamera(opaque,[0,1,0]),[1-t,0,t]);
  const white=mix(premultiply([1,1,1],1),premultiply([1,1,1],1),t);
  near(white,[1,1,1,1]);
  const toClear=mix(premultiply([1,0,0],1),premultiply([0,0,0],0),t);
  assert.equal(toClear[3],1-t);
  near(overCamera(toClear,[0,1,0]),[1-t,t,0]);
  const fromClear=mix(premultiply([0,0,0],0),premultiply([0,0,1],1),t);
  assert.equal(fromClear[3],t);
  const clear=mix(premultiply([1,0,0],0),premultiply([0,0,1],0),t);
  assert.deepEqual(overCamera(clear,[0,1,0]),[0,1,0]);
  const partial=mix(premultiply([1,0,0],.4),premultiply([0,0,1],.8),t);
  assert.ok(Math.abs(partial[3]-(.4*(1-t)+.8*t))<1e-12);
}
assert.equal(.5+.5*(1-.5),.75,'Old source-over midpoint exposes 25% backdrop');

function harness() {
  let now=0, nextTimer=0;
  const timers=new Map(), raf=[];
  const elements={};
  for(const id of ['outputCanvas','layerA','layerB']) {
    const classes=new Set();
    elements[id]={style:{},messages:[],listeners:{},
      classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c)},
      addEventListener(type,fn){this.listeners[type]=fn;},
      contentWindow:{postMessage(message){elements[id].messages.push(message);}}};
  }
  const context=vm.createContext({document:{getElementById:id=>elements[id]},
    window:{innerWidth:1920,innerHeight:1080,addEventListener(){}},
    location:{origin:'http://127.0.0.1:8765'},console,
    fetch:()=>new Promise(()=>{}),
    requestAnimationFrame:fn=>raf.push(fn),
    setTimeout:(fn,delay)=>{const id=++nextTimer;timers.set(id,{fn,at:now+delay});return id;},
    clearTimeout:id=>timers.delete(id)});
  vm.runInContext(script+`\nthis.api={beginTake,clearVisualTransition,transitionRunners,
    ready:()=>frameReady.fill(true),
    ack:()=>{const id=Math.max(...pendingRequests.keys());const entry=pendingRequests.get(id);
      pendingRequests.delete(id);finishPreparedTake(entry);},
    view:()=>({activeIndex,prepareInProgress,transitionInProgress,pending:pendingTakeState,
      serial:currentTakeSerial,owner:transportOwnerIndex}),
    invalidate:()=>++currentTakeSerial};`,context);
  context.api.ready();
  return {api:context.api,elements,
    paint(){for(let round=0;round<2;round++){const callbacks=raf.splice(0);for(const fn of callbacks)fn();}},
    advance(delta){now+=delta;let found;
      do{found=[...timers].find(([,v])=>v.at<=now);if(found){timers.delete(found[0]);found[1].fn();}}while(found);},
    classes(){return elements.outputCanvas.classList.contains('output-crossfade');}};
}
const state=(id,kind='fade')=>({id,output_transition_kind:kind,output_transition_revision:id,
  output_transition_duration:1000});
const h=harness();
h.api.beginTake(state(1));h.api.ack();
assert.equal(h.classes(),false,'First scene is a cut');
assert.equal(h.api.view().owner,0);
h.api.beginTake(state(2));h.api.ack();
assert.equal(h.classes(),true);
assert.equal(h.elements.layerA.style.opacity,'1');
assert.equal(h.elements.layerB.style.opacity,'0');
assert.equal(h.api.view().owner,0,'Outgoing owns audio initially');
h.paint();
assert.equal(h.elements.layerA.style.transition,'opacity 1000ms linear');
assert.equal(h.elements.layerB.style.transition,'opacity 1000ms linear');
h.api.beginTake(state(3));h.api.beginTake(state(4));
assert.equal(h.api.view().pending.id,4,'Rapid changes retain newest take');
assert.equal(h.classes(),true,'Pending take must not reset active fade');
h.advance(500);
assert.equal(h.api.view().owner,1,'Audio transfers at midpoint');
h.advance(580);
assert.equal(h.classes(),false,'Finish restores normal compositing');
assert.equal(h.elements.layerA.style.opacity,'0');
assert.equal(h.elements.layerB.style.opacity,'1');
assert.equal(h.api.view().prepareInProgress,true,'Newest pending take is prepared next');
h.api.ack();h.paint();
assert.equal(h.classes(),true,'Alternating renderer direction also fades');
h.advance(1080);
assert.equal(h.classes(),false);
assert.equal(h.api.view().activeIndex,0);
h.api.beginTake(state(5,'none'));h.api.ack();
assert.equal(h.classes(),false,'Cut stays in normal compositing');
for(const kind of ['slide_left','swipe_right']) {
  const index=1-h.api.view().activeIndex;
  h.api.transitionRunners[kind](index,1000,h.api.view().serial);h.paint();
  assert.equal(h.classes(),false,kind+' does not use additive blending');
  h.advance(1080);
}
const stale=harness();stale.api.beginTake(state(1));stale.api.ack();
stale.api.beginTake(state(2));stale.api.ack();stale.api.invalidate();
stale.paint();
assert.equal(stale.elements.layerB.style.transition,'none','Stale callback cannot start fade');
stale.api.clearVisualTransition();
assert.equal(stale.classes(),false,'Cancelled visual transition clears blend mode');
console.log('PASS: isolated Fade rules, opaque/transparent compositing model, alternating layers, queued takes, cleanup and audio handoff');
