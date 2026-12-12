const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
const block=source.slice(source.indexOf('const loadedComponents ='),source.indexOf('function sceneImageObjectFit'));
function fixture() {
  const listeners=new Map(),requests=[],nodes=[];
  class Node {
    constructor(tag='div'){this.tag=tag;this.dataset={};this.children=[];this.removed=false;this.contentWindow={postMessage:(message,origin)=>{this.message=message;this.messageOrigin=origin;}};}
    remove(){this.removed=true;}
    appendChild(node){this.children.push(node);nodes.push(node);}
    replaceChildren(){for(const child of this.children)child.remove();this.children=[];}
    addEventListener(){} removeAttribute(){} setAttribute(){}
  }
  const parent=new Node(),host=new Node();host.parentElement=parent;
  const classes=new Set();
  const context={console,URL,Uint8Array,queueMicrotask,role:'preview',crypto:require('node:crypto').webcrypto,
    stage:{classList:{contains:value=>classes.has(value)},dataset:{workerMotionSpeed:'25'}},
    backgroundHost:host,cardDecorationHost:new Node(),backgroundStylesheet:new Node(),cardStylesheet:new Node(),
    embeddedOutput:false,embeddedRendererActive:true,currentState:{text:'PRIVATE TEXT',media_url:'/private-media'},
    location:{origin:'http://127.0.0.1:8765'},
    getComputedStyle:()=>({display:'block',opacity:'1',getPropertyValue:key=>key.endsWith('-rgb')?'5,8,12':'0.65'}),
    setInterval:()=>0,setTimeout:()=>0,
    fetch:(url,options)=>{
      if(options?.method==='POST'){requests.push({url,options});return Promise.resolve({ok:true});}
      return new Promise(resolve=>requests.push({url,resolve}));
    },
    document:{hidden:false,body:new Node(),createElement:tag=>new Node(tag),getElementById:()=>null,addEventListener(){}},
    window:{dispatchEvent(){},addEventListener:(name,callback)=>{if(!listeners.has(name))listeners.set(name,[]);listeners.get(name).push(callback);}},
    CustomEvent:class {constructor(type,options){this.type=type;this.detail=options?.detail;}}
  };
  vm.createContext(context);vm.runInContext(block,context);
  return {context,host,requests,classes,get:name=>vm.runInContext(name,context),
    respond:async()=>{const request=requests.findLast(r=>r.resolve);request.resolve({ok:true,json:async()=>({url:'http://127.0.0.1:43210/',origin:'http://127.0.0.1:43210',timeline:{phase:.3,spin:.5,phase_rate:.01,spin_rate:0,timestamp_ms:5000}})});await new Promise(resolve=>setImmediate(resolve));},
    emit:data=>{for(const callback of listeners.get('message')||[])callback(data);}};
}
const workerUrl=process.env.CRS_HTML_TEST ? '/component-html/installed/backgrounds/example.css' : '/component-worker/installed/backgrounds/example.clouds/worker.js';
(async()=>{
  const f=fixture();await f.context.loadComponentAssets('background','','',workerUrl);await f.respond();
  const frame=f.get('workerBackground.frame');assert.equal(frame.tag,'iframe');
  f.emit({source:frame.contentWindow,origin:'http://127.0.0.1:43210',data:{type:'crs-worker-ready'}});
  assert.equal(frame.message.type,'crs-worker-state');assert.equal(frame.message.state.speed,25);
  assert.equal('text' in frame.message.state,false);assert.equal('media_url' in frame.message.state,false);
  assert.equal(frame.message.state.timeline.phase,.3);
  assert.ok(f.requests.find(r=>r.resolve).url.includes('channel=output'));
  await f.context.loadComponentAssets('background','','',workerUrl);assert.equal(f.get('workerBackground.frame'),frame);
  await f.context.loadComponentAssets('background','/style.css','','/original.js');
  assert.equal(frame.removed,true);assert.equal(f.get('workerBackground.frame'),null);
  assert.equal(f.context.document.body.children.length,0);
  assert.equal(f.context.backgroundStylesheet.href,undefined);
  assert.equal(f.requests.filter(r=>r.resolve).length,1);
  await f.context.loadComponentAssets('card','/stale.css','/stale.html','/stale.js');
  assert.equal(f.context.document.body.children.length,0);
  assert.equal(f.requests.filter(r=>r.resolve).length,1);
  console.log('PASS: worker reuse, appearance-only messages, stale host assets blocked and cleanup');

  const stale=fixture();await stale.context.loadComponentAssets('background','','',workerUrl);
  await stale.context.loadComponentAssets('background','','','');await stale.respond();
  assert.equal(stale.get('workerBackground.frame'),null);
  console.log('PASS: delayed worker acquisition discarded after removal');

  const race=fixture();race.context.startWorkerBackground(workerUrl);const first=race.get('workerBackground.client');
  race.context.startWorkerBackground(workerUrl);const second=race.get('workerBackground.client');
  assert.notEqual(first,second);
  const releases=race.requests.filter(r=>r.options);assert.equal(JSON.parse(releases.at(-1).options.body).client,first);
  console.log('PASS: previous occurrence release cannot remove the new lease');

  const audioMessages=[];
  const audio={
    externalOutputHtml:true, embeddedOutput:true, embeddedRendererActive:true, role:'output',
    params:new URLSearchParams(), currentState:null,
    resolvedMediaKind:state=>state.media_kind,
    window:{addEventListener(){}},
    setInterval:()=>0,
    mediaHtml:{
      dataset:{}, src:null,
      getAttribute(name) { return name==='src' ? this.src : null; },
      addEventListener(){},
      contentWindow:{postMessage:message=>audioMessages.push(message)}
    }
  };
  vm.createContext(audio);
  const start=source.indexOf('function effectiveAnnouncementVideoVolumePercent(state)');
  const end=source.indexOf('function renderAnnouncementVideo(state)',start);
  vm.runInContext(source.slice(start,end),audio);
  const media={content_type:'announcement',media_kind:'html',html_audio_allowed:true,
    html_url:'/user-assets/audio/index.html',content_revision:7,video_output_volume:32};
  audio.syncOutputHtmlAudio(media);
  assert.equal(audio.mediaHtml.src,'/obs-html-audio/audio/index.html?r=7');
  assert.equal(audio.mediaHtml.dataset.source,media.html_url);
  assert.equal(audioMessages.at(-1).type,'chi-rho-output-audio-policy');
  assert.equal(audioMessages.at(-1).source,media.html_url);
  assert.equal(audioMessages.at(-1).volume,0.32);
  assert.equal(audioMessages.at(-1).muted,false);

  audio.embeddedRendererActive=false;
  audio.syncOutputHtmlAudio(media);
  assert.equal(audio.mediaHtml.src,'about:blank');
  assert.equal(audio.mediaHtml.dataset.source,'');

  audio.embeddedRendererActive=true;
  const next={...media,content_revision:8,video_muted:true};
  audio.syncOutputHtmlAudio(next);
  assert.equal(audio.mediaHtml.src,'/obs-html-audio/audio/index.html?r=8');
  assert.equal(audio.mediaHtml.dataset.source,media.html_url);
  assert.equal(audioMessages.at(-1).muted,true);
  audio.syncOutputHtmlAudio({...next,html_audio_allowed:false});
  assert.equal(audio.mediaHtml.src,'about:blank');
  assert.equal(audio.mediaHtml.dataset.source,'');

  for(const role of ['preview','settings-preview']) {audio.role=role;assert.equal(audio.effectiveAnnouncementVideoMuted({video_muted:false}),true);}
  for(const role of ['presentation','output']) {audio.role=role;assert.equal(audio.effectiveAnnouncementVideoMuted({video_muted:false}),false);}
  audio.role='output';
  assert.equal(audio.effectiveAnnouncementVideoMuted({video_muted:true}),true);
  console.log('PASS: Preview/Settings silence, Presentation/OBS audio policy, inactive and disallowed HTML audio cleanup');
})().catch(error=>{console.error(error);process.exitCode=1;});
