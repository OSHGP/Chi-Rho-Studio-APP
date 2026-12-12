const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict'), path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
const block=source.slice(source.indexOf('function videoPlaybackDiagnosticSnapshot()'),source.indexOf('function serviceQuickVolumeOffset(state)'));
function fixture(enabled) {
  const panels=[], intervals=[], events={};
  const context={role:'output',params:{get:()=>enabled?'1':null},embeddedRendererActive:true,
    currentState:{announcement_playback_state:'playing',announcement_playback_revision:3,video_url:'/PRIVATE.mp4',text:'PRIVATE'},
    announcementVideo:{currentTime:4,paused:false,ended:false,seeking:false,readyState:4,networkState:1,
      muted:false,volume:.65,error:null,dataset:{playError:'NotAllowedError'},webkitDecodedFrameCount:90,
      webkitAudioDecodedByteCount:12345,addEventListener:(name,fn)=>events[name]=fn},
    isAnnouncementVideoState:()=>true,announcementTargetTime:()=>4.15,
    document:{createElement:()=>({style:{}}),body:{appendChild:node=>panels.push(node)}},
    setInterval:fn=>intervals.push(fn)};
  vm.createContext(context);vm.runInContext(block,context);return {context,panels,intervals,events};
}
const off=fixture(false);assert.equal(off.panels.length,0);assert.equal(off.intervals.length,0);
const on=fixture(true);assert.equal(on.panels.length,1);on.events.playing();on.intervals[0]();
const text=on.panels[0].textContent;
assert.ok(text.includes('NotAllowedError'));assert.ok(text.includes('playing@4.00'));
assert.ok(text.includes('decodedAudioBytes'));assert.ok(!text.includes('PRIVATE'));
const snapshot=on.context.videoPlaybackDiagnosticSnapshot();
assert.equal(snapshot.active,true);assert.equal(snapshot.volume,.65);assert.equal(snapshot.muted,false);
assert.equal(snapshot.target,4.15);assert.equal(snapshot.time,4);assert.equal(snapshot.ready,4);
const shell=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/output_shell.html'),'utf8');
assert.ok(shell.includes('"&video_debug=1"'));
console.log('PASS: diagnostics are opt-in, expose playback/error/counter evidence and exclude media URLs and host text.');
