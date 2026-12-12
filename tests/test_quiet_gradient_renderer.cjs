const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
const code=source.split('// BEGIN QUIET GRADIENT')[1].split('// END QUIET GRADIENT')[0];
let frames=new Map(),id=0,draws=0,textures=0,rect={width:1920,height:1080},observer;
const events={},windowEvents={};
const ctx={clearRect(){draws++},fillRect(){},createPattern(){return {setTransform(){}}},createRadialGradient(){return {addColorStop(){}}}};
const canvas={style:{},getContext:()=>ctx,getBoundingClientRect:()=>rect};
const env={document:{hidden:false,getElementById:()=>canvas,createElement(){textures++;return {getContext:()=>ctx}},addEventListener(k,f){events[k]=f},removeEventListener(k){delete events[k]}},window:{addEventListener(k,f){windowEvents[k]=f},removeEventListener(k){delete windowEvents[k]}},ResizeObserver:class{constructor(f){observer=f}observe(){}disconnect(){observer=null}},DOMMatrix:class{translate(){return this}rotate(){return this}scale(){return this}},requestAnimationFrame(f){frames.set(++id,f);return id},cancelAnimationFrame(i){frames.delete(i)}};
vm.createContext(env);vm.runInContext(code+'\nglobalThis.controller=quietGradient;',env);
const base={active:true,animate:true,mode:'scroll',direction:'right_to_left',speed:35,angle:0,gentle:false,intensity:65,colors:['#663399','#AA8899','#DDCCAA']};
function update(overrides={}){env.controller.update({...base,...overrides})}
function tick(t){const pending=[...frames.values()];frames.clear();pending.forEach(f=>f(t));assert(frames.size<=1)}
update();assert.equal(draws,1);assert.equal(textures,2);assert.equal(canvas.width,1280);assert.equal(canvas.height,720);
for(let i=0;i<100;i++)update();assert.equal(draws,1);assert.equal(frames.size,1);
tick(0);tick(16);assert.equal(draws,1);tick(40);assert.equal(draws,2);
update({animate:false});assert.equal(frames.size,0);const stopped=draws;tick(500);assert.equal(draws,stopped);
rect={width:1000,height:3000};observer();assert(canvas.height<=1280);assert.equal(textures,2);
update({colors:['#123456','#654321','#ABCDEF']});assert.equal(textures,4);
env.document.hidden=true;events.visibilitychange();assert.equal(frames.size,0);const hidden=draws;tick(1000);assert.equal(draws,hidden);
env.document.hidden=false;events.visibilitychange();assert.equal(frames.size,1);
update({active:false});assert.equal(frames.size,0);assert.equal(canvas.style.visibility,'hidden');
update({intensity:0});assert.equal(frames.size,0);update();assert.equal(frames.size,1);
windowEvents.pagehide();assert.equal(frames.size,0);assert.equal(observer,null);assert(!events.visibilitychange);update();assert.equal(frames.size,0);
console.log('PASS: lifecycle -- polling, static, resize, theme cache, hidden, inactive, zero intensity, disposal; bounded canvas and draw cadence.');
const pose=env.quietGradientPose;
for(const [direction,angle] of Object.entries({left_to_right:0,right_to_left:Math.PI,up_to_down:Math.PI/2,down_to_up:-Math.PI/2})) assert.equal(pose(0,0,'scroll',direction,0,false).rotation,angle);
const a=pose(.1,0,'scroll','left_to_right',0,false),b=pose(.2,0,'scroll','left_to_right',0,false),c=pose(.1,1,'scroll','left_to_right',0,false),d=pose(.2,1,'scroll','left_to_right',0,false);
assert(Math.abs((d.x-c.x)/(b.x-a.x)-.63)<1e-12);
for(const layer of [0,1]){const cycle=1/(layer?.63:1);const first=pose(.2,layer,'scroll','left_to_right',0,false),next=pose(.2+cycle,layer,'scroll','left_to_right',0,false);assert(Math.abs(first.x-next.x)<1e-12);assert(Math.abs(first.y-next.y)<1e-12)}
assert.equal(pose(.2,0,'scroll','left_to_right',45,false).rotation,Math.PI/4);
assert(Math.abs(pose(.2,0,'scroll','left_to_right',0,true).y) < Math.abs(pose(.2,0,'scroll','left_to_right',0,false).y));
assert(pose(.2,0,'orbital','clockwise',0,false).rotation>0);assert(pose(.2,0,'orbital','counterclockwise',0,false).rotation<0);
console.log('PASS: motion -- four headings, angle, two speeds, seamless wrapping, gentle curve and both orbital directions.');
// Parse the complete production inline script, not only the extracted controller.
for(const m of source.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g))new vm.Script(m[1]);
console.log('PASS: complete renderer JavaScript syntax.');
