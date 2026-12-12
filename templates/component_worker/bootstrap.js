"use strict";
const hostOrigin = __CRS_HOST_ORIGIN__;
const canvas = document.getElementById("decoration");
let worker = null, state = null, ready = false;
function report(type, message) { parent.postMessage({type:`crs-worker-${type}`,message},hostOrigin); }
function sendState() {
  if (!worker || !state) return;
  const scale = Math.min(1,1280/Math.max(1,innerWidth),960/Math.max(1,innerHeight));
  const appearance = {...state,width:Math.max(1,Math.round(innerWidth*scale)),height:Math.max(1,Math.round(innerHeight*scale))};
  if (!ready) {
    const offscreen=canvas.transferControlToOffscreen(); ready=true;
    worker.postMessage({type:"init",canvas:offscreen,state:appearance},[offscreen]);
  } else worker.postMessage({type:"state",state:appearance});
}
window.addEventListener("message",event=>{
  if(event.source!==parent || event.origin!==hostOrigin || !event.data || event.data.type!=="crs-worker-state")return;
  const incoming=event.data.state;
  if(!incoming || typeof incoming!=="object")return;
  // Only drawing inputs cross this boundary. No URLs, text, or output state.
  state={animate:incoming.animate===true,gentle:incoming.gentle===true,visible:incoming.visible===true,
    speed:Math.max(1,Math.min(100,Number(incoming.speed)||15)),rotation:Math.max(0,Math.min(1,Number(incoming.rotation)||0)),
    opening:Math.max(0,Math.min(1,Number(incoming.opening)||0)),intensity:Math.max(0,Math.min(1,Number(incoming.intensity)||0)),flareIntensity:Math.max(0,Math.min(1,Number(incoming.flareIntensity)||0)),
    angle:Math.max(0,Math.min(45,Number(incoming.angle)||0)),slant:incoming.slant === "right" ? "right" : "left",
    direction:["left_to_right","right_to_left","up_to_down","down_to_up"].includes(incoming.direction)?incoming.direction:"right_to_left",colors:{}};
  const timeline=incoming.timeline;
  if(timeline && ["phase","spin","phase_rate","spin_rate","timestamp_ms"].every(key=>Number.isFinite(timeline[key]))) {
    state.timeline={phase:Math.max(0,Math.min(1,timeline.phase)),spin:Math.max(0,Math.min(2*Math.PI,timeline.spin)),
      phase_rate:Math.max(0,Math.min(.03,timeline.phase_rate)),spin_rate:Math.max(0,Math.min(.05,timeline.spin_rate)),
      timestamp_ms:timeline.timestamp_ms};
  }
  if(timeline && ["css_time_ms","css_rate","timestamp_ms"].every(key=>Number.isFinite(timeline[key]))
      && timeline.css_time_ms>=0 && timeline.css_rate>=0 && timeline.css_rate<=5) {
    state.timeline={...(state.timeline||{}),css_time_ms:timeline.css_time_ms,css_rate:timeline.css_rate,timestamp_ms:timeline.timestamp_ms};
  }
  for(const key of ["primary","secondary","accent","accentSecondary","background","backgroundAlt","textPrimary","textSecondary"]){
    const value=incoming.colors?.[key];
    if(typeof value==="string" && /^#[a-f0-9]{6}$/i.test(value))state.colors[key]=value;
  }
  if(!worker){
    if(!canvas.transferControlToOffscreen || typeof Worker==="undefined") {report("error","OffscreenCanvas worker unavailable");return;}
    worker=new Worker("/worker.js");
    worker.onerror=()=>report("error","Drawing worker failed");
    // Worker messages are advisory; they cannot change CRS properties or routes.
    worker.onmessage=event=>{if(event.data?.type==="ready")report("painted","");};
  }
  sendState();
});
new ResizeObserver(sendState).observe(canvas);
window.addEventListener("pagehide",()=>{if(worker)worker.terminate();});
report("ready","");
