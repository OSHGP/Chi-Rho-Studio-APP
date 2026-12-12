const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.join(__dirname,'..');
const receiver=fs.readFileSync(path.join(root,'templates/obs_html_audio/bridge.js'),'utf8');
const renderer=fs.readFileSync(path.join(root,'templates/standard_renderer/index.html'),'utf8');
function extract(name){let start=renderer.indexOf(`function ${name}(`),at=renderer.indexOf('{',start),depth=1,end=at+1;assert(start>=0);for(;depth;end++){if(renderer[end]==='{')depth++;if(renderer[end]==='}')depth--;}return renderer.slice(start,end);}
const parent={messages:[],postMessage(message,origin){this.messages.push({message,origin});}};
const events={},docEvents={},nodes=[{volume:.8,muted:false,tagName:'AUDIO',id:'music',currentTime:0,readyState:4}];let observer;
class Node { constructor(context){this.context=context;this.links=[];}connect(dest){this.links.push(dest);return dest;}disconnect(dest){this.removed=dest;} }
class Destination extends Node {}
const ctx={currentTime:0,state:'running',addEventListener(type,fn){this.stateChanged=fn;},createGain(){const node=new Node(this);node.gain={value:1,writes:[],cancelScheduledValues(){},setValueAtTime(value){this.writes.push(value);},setTargetAtTime(value){this.writes.push(value);}};return node;}};
ctx.destination=new Destination(ctx);
const win={parent,addEventListener(name,fn){events[name]=fn;}};
const doc={currentScript:{src:'http://127.0.0.1:8765/api/obs-html-audio-bridge.js'},querySelectorAll(){return nodes;},addEventListener(name,fn){docEvents[name]=fn;}};
class Media {play(){this.paused=false;return Promise.resolve();}pause(){this.paused=true;}}
class Observer{constructor(fn){observer=fn;}observe(){}}
const child=vm.createContext({window:win,document:doc,location:{href:'http://127.0.0.1:8765/obs-html-audio/items/test/index.html?r=2',pathname:'/obs-html-audio/items/test/index.html'},URL,URLSearchParams,WeakMap,Set,Math,Boolean,Number,MutationObserver:Observer,AudioNode:Node,AudioDestinationNode:Destination,HTMLMediaElement:Media,Promise,performance:{now:()=>0},setInterval:()=>{}});
vm.runInContext(receiver,child);
assert.equal(nodes[0].volume,0);assert.equal(nodes[0].muted,true,'Fail closed before the first parent policy');
assert.equal(parent.messages[0].message.type,'chi-rho-output-audio-ready');
function samples(){return nodes.map((node,index)=>({index,kind:node.tagName,id:node.id,time:0,duration:90,paused:false,ended:false,volume:index?.6:.8,muted:false,loop:false,ready:4,rate:1}));}
function policy(overrides={},source=parent,origin='http://127.0.0.1:8765'){events.message({source,origin,data:{type:'chi-rho-output-audio-policy',source:'/user-assets/items/test/index.html',volume:.5,muted:false,mediaState:{media:samples(),age:0},...overrides}});}
policy({}, {},'null');assert.equal(nodes[0].muted,true,'Sibling/opaque self messages rejected');
policy({},parent,'https://foreign.example');assert.equal(nodes[0].muted,true);
policy({source:'/user-assets/items/other/index.html'});assert.equal(nodes[0].muted,true);
policy({volume:NaN});assert.equal(nodes[0].muted,true);
policy();assert.equal(nodes[0].volume,.4);assert.equal(nodes[0].muted,false);
for(let i=0;i<100;i++)policy();assert.equal(nodes[0].volume,.4);
policy({muted:true});assert.equal(nodes[0].muted,true);policy();assert.equal(nodes[0].muted,false);
const source=new Node(ctx);assert.equal(source.connect(ctx.destination),ctx.destination);
const gain=source.links[0];assert.notEqual(gain,ctx.destination);assert.equal(gain.links[0],ctx.destination);assert.equal(gain.gain.writes.at(-1),.5);
const writes=gain.gain.writes.length;policy();assert.equal(gain.gain.writes.length,writes,'Duplicate policy does not restart WebAudio gain automation');
policy({muted:true});assert.equal(gain.gain.writes.at(-1),0);policy({volume:.3});assert.equal(gain.gain.writes.at(-1),.3);
source.disconnect(ctx.destination);assert.equal(source.removed,gain);
const other=new Node(ctx);source.connect(other);assert.equal(source.links.at(-1),other);
ctx.state='closed';ctx.stateChanged();const closedWrites=gain.gain.writes.length;policy({volume:.8});assert.equal(gain.gain.writes.length,closedWrites);
nodes.push({volume:.6,muted:false,tagName:'AUDIO',id:'second',currentTime:0,readyState:4});observer();assert.equal(nodes[1].muted,true);
policy({volume:.8});assert(Math.abs(nodes[1].volume-.48)<1e-12);
nodes[1].volume=.2;docEvents.volumechange();assert(Math.abs(nodes[1].volume-.48)<1e-12,'Local timers cannot overwrite canonical gain');
// Parent cannot access the opaque frame document; message delivery still works.
const frame={dataset:{source:'/user-assets/items/test/index.html'},src:'',contentWindow:{postMessage(message){policy(message);}},getAttribute(){return this.src;}};
Object.defineProperty(frame,'contentDocument',{get(){throw Error('Sandbox DOM must remain inaccessible');}});
const outer=vm.createContext({role:'output',outputHtmlAudioDebug:false,outputHtmlAudioReport:null,externalOutputHtml:true,embeddedOutput:true,embeddedRendererActive:true,mediaHtml:frame,Math,Boolean,Number,String,resolvedMediaKind:s=>s.media_kind,performance:{now:()=>0},outputHtmlMediaSample:{source:frame.dataset.source,revision:undefined,received:0,server_time:0,sampled_at:0,media:samples()}});
vm.runInContext(['effectiveAnnouncementVideoVolumePercent','effectiveAnnouncementVideoMuted','applyOutputHtmlAudioPolicy','syncOutputHtmlAudio'].map(extract).join('\n'),outer);
outer.syncOutputHtmlAudio({content_type:'announcement',media_kind:'html',html_audio_allowed:true,html_url:frame.dataset.source,video_output_volume:50,video_muted:true});assert.equal(nodes[0].muted,true);
outer.syncOutputHtmlAudio({content_type:'announcement',media_kind:'html',html_audio_allowed:true,html_url:frame.dataset.source,video_output_volume:50,video_muted:false});assert.equal(nodes[0].muted,false);assert.equal(nodes[0].volume,.4);
outer.syncOutputHtmlAudio({html_audio_allowed:false});assert.equal(frame.src,'about:blank');
assert(renderer.includes('sandbox="allow-scripts allow-forms allow-modals allow-pointer-lock"'));
console.log('PASS: opaque-frame message bridge, sender/origin/source checks, media/WebAudio gain and mute, authored levels, startup silence and cleanup');
