'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/../templates/component_html/bootstrap.js','utf8')
  .replace('__CRS_HOST_ORIGIN__',JSON.stringify('http://127.0.0.1:8765'));
function layer(now) {
  const animations=[{animationName:'slow',currentTime:null,playbackRate:1},
    {animationName:'fast',currentTime:null,playbackRate:1},{transitionProperty:'color',currentTime:7}];
  const properties={};let receive;
  const parent={postMessage(){}};
  const context={parent,Number,Math,Object,parseInt,Date:{now:()=>now},
    window:{addEventListener:(_name,fn)=>{receive=fn;}},
    document:{getAnimations:()=>animations,getElementById:()=>({style:{setProperty:(k,v)=>{properties[k]=v;}},
      classList:{toggle(){}}})},requestAnimationFrame:fn=>fn()};
  vm.createContext(context);vm.runInContext(source,context);
  return {animations,properties,send:(timeline,overrides={})=>receive({source:parent,
    origin:'http://127.0.0.1:8765',data:{type:'crs-worker-state',state:{animate:true,visible:true,timeline,...overrides}}})};
}
const clock={css_time_ms:12000,css_rate:2,timestamp_ms:1000};
const original=layer(3000);original.send(clock);
const nextVerse=layer(3000);nextVerse.send(clock);
for(const item of [original,nextVerse]) {
  assert.equal(item.animations[0].currentTime,16000);
  assert.equal(item.animations[1].currentTime,16000);
  assert.equal(item.animations[0].playbackRate,2);
  assert.equal(item.animations[2].currentTime,7);
  assert.equal(item.properties['--crs-motion-duration'],'48s');
}
const delayed=layer(5000);delayed.send(clock);
assert.equal(delayed.animations[0].currentTime,20000);
const paused=layer(50000);paused.send({css_time_ms:20000,css_rate:0,timestamp_ms:5000},{animate:false});
assert.equal(paused.animations[0].currentTime,20000);
assert.equal(paused.properties['--crs-animation-play-state'],'paused');
assert.equal(paused.animations[0].playbackRate,0);
// Another renderer can keep the shared clock moving. Heartbeats must not
// seek a locally paused animation, including repeated Animate-off messages.
paused.send({css_time_ms:35000,css_rate:2,timestamp_ms:45000},{animate:false});
assert.equal(paused.animations[0].currentTime,20000);
assert.equal(paused.animations[1].currentTime,20000);
assert.equal(paused.animations[0].playbackRate,0);
paused.send({css_time_ms:40000,css_rate:0,timestamp_ms:50000},{animate:false});
assert.equal(paused.animations[0].currentTime,20000);
paused.send({css_time_ms:40000,css_rate:2,timestamp_ms:50000},{animate:false,visible:false});
assert.equal(paused.animations[0].currentTime,20000);
assert.equal(paused.animations[2].currentTime,7);
paused.send({css_time_ms:20000,css_rate:.5,timestamp_ms:50000});
assert.equal(paused.animations[0].currentTime,20000);
assert.equal(paused.animations[0].playbackRate,.5);
paused.send({css_time_ms:23000,css_rate:0,timestamp_ms:50000},{animate:false});
assert.equal(paused.animations[0].currentTime,23000);
paused.send({css_time_ms:29000,css_rate:0,timestamp_ms:50000},{animate:false});
assert.equal(paused.animations[0].currentTime,23000);
paused.send({css_time_ms:NaN,css_rate:1,timestamp_ms:50000});
assert.equal(paused.animations[0].currentTime,23000);
console.log('PASS: new verse layers resume shared CSS time, delayed loads catch up, pause holds, speed changes preserve position, transitions remain independent.');
