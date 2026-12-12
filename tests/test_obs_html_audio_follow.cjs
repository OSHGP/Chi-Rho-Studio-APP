/* Run the actual trusted receiver with a deterministic media/clock boundary. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const code = fs.readFileSync(path.join(__dirname, '../templates/obs_html_audio/bridge.js'), 'utf8');
const helper = fs.readFileSync(path.join(__dirname, '../cef_custom_html_runtime/src/crs_cef_osr_helper.cpp'), 'utf8');
const query = helper.match(/R"JS\(([\s\S]*?)\)JS"/)[1];
const raw = {tagName:'AUDIO', id:'music', currentTime:45, duration:80, paused:true,
  ended:false, volume:0, muted:false, playbackRate:1, loop:false, readyState:4};
const telemetry = vm.runInNewContext(query, {document:{querySelectorAll:()=>[raw]}});
assert.equal(telemetry[0].time,45); assert.equal(telemetry[0].paused,true);
assert.deepEqual(Object.keys(raw).sort(), ['tagName','id','currentTime','duration','paused','ended','volume','muted','playbackRate','loop','readyState'].sort());
const renderer = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
for (const match of renderer.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(match[1]);
function fixture() {
  let now = 0;
  const events = {}, timers = [], sent = [];
  class Media {
    constructor() { this.tagName='AUDIO'; this.id='music'; this._time=0; this.volume=1;
      this.muted=false; this.paused=true; this.ended=false; this.readyState=4;
      this.duration=90; this.seeks=[]; this.plays=0; this.loop=false; this.playbackRate=1; }
    play() { this.paused=false; this.plays++; return Promise.resolve(); }
    pause() { this.paused=true; }
    get currentTime() { return this._time; }
    set currentTime(value) { this._time=value; this.seeks.push(value); }
  }
  const audio = new Media();
  const parent = {postMessage: value => sent.push(value)};
  const document = {currentScript:{src:'http://localhost:8765/api/obs-html-audio-bridge.js'},
    querySelectorAll: () => [audio], addEventListener:()=>{}};
  const window = {parent, addEventListener:(name, fn) => {events[name]=fn;}};
  const box = {document, window, HTMLMediaElement:Media, URL, URLSearchParams,
    location:{href:'http://localhost:8765/obs-html-audio/items/a/index.html',
      pathname:'/obs-html-audio/items/a/index.html', search:''},
    performance:{now:()=>now}, setInterval: fn => timers.push(fn),
    MutationObserver: class {observe() {}}, Promise};
  vm.runInNewContext(code, box);
  const state = (overrides={}) => ({index:0,kind:'AUDIO',id:'music',time:20,duration:90,
    paused:false,ended:false,volume:.6,muted:false,rate:1,loop:false,ready:4,...overrides});
  function policy(sample, overrides={}) {
    events.message({source:parent,origin:'http://localhost:8765',data:{
      type:'chi-rho-output-audio-policy',source:'/user-assets/items/a/index.html',
      volume:.5,muted:false,mediaState:sample && {media:[sample],age:.1},...overrides}});
  }
  return {audio, state, policy, parent, events, timers, tick: ms=>{
    now += ms; for(const timer of timers) timer(); }};
}
(async () => {
  // A late OBS join seeks before play, preserving the actual fade gain.
  const f=fixture();
  await f.audio.play(); assert.equal(f.audio.plays,0, 'authored autoplay must wait for canonical state');
  f.policy(f.state()); await Promise.resolve();
  assert.equal(f.audio.plays,1); assert.equal(f.audio.currentTime,20.1);
  assert.equal(f.audio.volume,.3); assert.equal(f.audio.muted,false);
  f.audio.currentTime=0; f.audio.pause();
  assert.equal(f.audio.currentTime,20.1); assert.equal(f.audio.paused,false);
  // Refresh while the last slide is held must not replay the completed music.
  for (const ended of [false,true]) {
    const late=fixture(); late.policy(late.state({time:42,paused:true,ended,volume:0}));
    await late.audio.play();
    assert.equal(late.audio.plays,0); assert.equal(late.audio.paused,true);
    assert.equal(late.audio.currentTime,42);
  }
  f.policy(f.state({time:40,volume:.2}));
  assert.equal(f.audio.volume,.1, 'canonical ending fade survives local package fade timers');
  f.policy(f.state({time:40.5,paused:true,volume:0}));
  assert.equal(f.audio.paused,true);
  f.policy(f.state({time:0,paused:true})); assert.equal(f.audio.paused,true, 'start delay');
  f.policy(f.state({time:15,loop:true,duration:20}));
  f.policy(f.state({time:.1,loop:true,duration:20}));
  assert(Math.abs(f.audio.currentTime-.2)<1e-8, 'canonical loop returns near start');
  f.policy(f.state({time:33,volume:.5}),{muted:true});
  assert.equal(f.audio.muted,true);
  f.tick(1100); assert.equal(f.audio.paused,true, 'stale telemetry stops audio');
  f.policy(f.state({time:51})); await Promise.resolve();
  assert.equal(f.audio.currentTime,51.1); assert.equal(f.audio.paused,false);
  f.policy(null); assert.equal(f.audio.paused,true);
  // Reject another parent/origin, another package source, and malformed data.
  const g=fixture();
  g.policy(g.state(),{source:'/user-assets/items/other/index.html'});
  assert.equal(g.audio.plays,0);
  g.policy(g.state({volume:NaN})); assert.equal(g.audio.plays,0);
  g.events.message({source:{},origin:'http://localhost:8765',data:{type:'chi-rho-output-audio-policy'}});
  assert.equal(g.audio.plays,0);
  console.log('PASS: late join, refresh after end, fades, delay, loop, gain/mute, stale state, source and origin guards.');
})().catch(error=>{console.error(error);process.exitCode=1;});
