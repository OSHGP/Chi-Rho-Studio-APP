const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert/strict');
const root=path.resolve(__dirname,'..');
const html=fs.readFileSync(path.join(root,'templates/standard_renderer/index.html'),'utf8');
for(const match of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(match[1]);
function extract(name){const start=html.indexOf(`function ${name}(`);assert(start>=0);const end=html.indexOf('\n}',start)+2;return html.slice(start,end);}
const stage={dataset:{workerMotionAngle:'35',workerMotionSlant:'right'},classList:{contains:()=>false}};
const env={stage,document:{hidden:false},embeddedOutput:false,backgroundHost:{parentElement:{}},
 getComputedStyle:()=>({display:'block',opacity:'1',getPropertyValue:()=>''})};
vm.createContext(env);vm.runInContext(extract('workerDrawingAppearance'),env);
assert.equal(env.workerDrawingAppearance().angle,35);assert.equal(env.workerDrawingAppearance().slant,'right');
stage.dataset.workerMotionAngle='0';stage.dataset.workerMotionSlant='bad';assert.equal(env.workerDrawingAppearance().angle,0);assert.equal(env.workerDrawingAppearance().slant,'left');
env.presentationVisualRole=()=>true;
vm.runInContext(extract('effectivePresentationAppearance'),env);
const state={background_motion_angle:25,background_motion_slant:'right',presentation_background_mode:'fixed',
 presentation_background_motion_angle:0,presentation_background_motion_slant:'left'};
assert.equal(env.effectivePresentationAppearance(state).background_motion_angle,0);
assert.equal(env.effectivePresentationAppearance(state).background_motion_slant,'left');
assert.equal(env.effectivePresentationAppearance({...state,presentation_background_mode:'follow'}).background_motion_slant,'right');
env.presentationVisualRole=()=>false;
assert.equal(env.effectivePresentationAppearance(state).background_motion_slant,'right');
// Exercise the actual constrained worker bootstrap, including origin validation.
const source=fs.readFileSync(path.join(root,'templates/component_worker/bootstrap.js'),'utf8').replace('__CRS_HOST_ORIGIN__',JSON.stringify('http://127.0.0.1:8765'));
let handler,messages=[],terminated=false;
const parent={postMessage(){}};
const boot={parent,innerWidth:1280,innerHeight:720,
 document:{getElementById:()=>({transferControlToOffscreen:()=>({})})},
 window:{addEventListener:(name,fn)=>{if(name==='message')handler=fn;else if(name==='pagehide')boot.dispose=fn}},
 ResizeObserver:class{observe(){}},Worker:class{postMessage(m){messages.push(m)}terminate(){terminated=true}}};
vm.createContext(boot);vm.runInContext(source,boot);
const send=(state,origin='http://127.0.0.1:8765')=>handler({source:parent,origin,data:{type:'crs-worker-state',state}});
send({angle:35,slant:'right',secret:'must not cross'});assert.equal(messages.at(-1).state.angle,35);assert.equal(messages.at(-1).state.slant,'right');assert(!('secret' in messages.at(-1).state));
send({angle:0,slant:'left'});assert.equal(messages.at(-1).state.angle,0);
send({angle:999,slant:'bad'});assert.equal(messages.at(-1).state.angle,45);assert.equal(messages.at(-1).state.slant,'left');
const count=messages.length;send({angle:12},'https://untrusted.invalid');assert.equal(messages.length,count);
boot.dispose();assert(terminated);
console.log('PASS: complete renderer syntax; drawing appearance angle/slant; worker boundary clamps, zero, origin check, field whitelist and disposal.');
