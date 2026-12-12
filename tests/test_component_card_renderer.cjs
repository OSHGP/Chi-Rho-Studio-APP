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
    stage:{classList:{contains:value=>classes.has(value),toggle:(value,enabled)=>{if(enabled)classes.add(value);else classes.delete(value);}},dataset:{workerMotionSpeed:'25'}},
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
    respond:async()=>{const request=requests.findLast(r=>r.resolve);request.resolve({ok:true,json:async()=>({url:'http://127.0.0.1:43210/',origin:'http://127.0.0.1:43210',effects:{blur:true},timeline:{phase:.3,spin:.5,phase_rate:.01,spin_rate:0,timestamp_ms:5000}})});await new Promise(resolve=>setImmediate(resolve));},
    emit:data=>{for(const callback of listeners.get('message')||[])callback(data);}};
}

(async()=>{
  const f=fixture(),cardUrl='/component-html/installed/cards/test.confined-card';
  await f.context.loadComponentAssets('card','/FORBIDDEN.css','/FORBIDDEN.html',cardUrl);await f.respond();
  const frame=f.get('workerCard.frame');assert.equal(frame.tag,'iframe');
  assert.equal(f.context.cardStylesheet.href,undefined);
  assert.equal(f.context.document.body.children.length,0);
  assert.ok(f.classes.has('card-confined-blur'));
  f.emit({source:frame.contentWindow,origin:'http://127.0.0.1:43210',data:{type:'crs-worker-ready'}});
  assert.equal(frame.message.type,'crs-worker-state');
  assert.equal(frame.message.state.frost,.65);assert.equal(frame.message.state.speed,15);
  assert.equal('text' in frame.message.state,false);assert.equal('media_url' in frame.message.state,false);
  assert.equal(f.get('workerBackground.url'),'');
  const oldStyle=f.context.getComputedStyle;
  f.context.getComputedStyle=()=>({display:'block',opacity:'1',getPropertyValue:key=>key==='--crs-card-frost'?'0':oldStyle().getPropertyValue(key)});
  f.context.syncWorkerCard(true);assert.equal(frame.message.state.frost,0);

  await f.context.loadComponentAssets('card','','',cardUrl);assert.equal(f.get('workerCard.frame'),frame);
  await f.context.loadComponentAssets('card','','','');assert.equal(frame.removed,true);
  assert.equal(f.get('workerCard.frame'),null);assert.ok(!f.classes.has('card-confined-blur'));
  const stale=fixture();await stale.context.loadComponentAssets('card','','',cardUrl);
  await stale.context.loadComponentAssets('card','','','');await stale.respond();assert.equal(stale.get('workerCard.frame'),null);
  const both=fixture();await both.context.loadComponentAssets('background','','','/component-html/installed/backgrounds/test');await both.respond();
  const bg=both.get('workerBackground.frame');
  await both.context.loadComponentAssets('card','','',cardUrl);await both.respond();
  await both.context.loadComponentAssets('card','','','');assert.equal(both.get('workerBackground.frame'),bg);assert.equal(bg.removed,false);
  console.log('PASS: confined Card loads no host assets, sends appearance only, preserves Background lease, reuses frames and discards stale loads');
})().catch(error=>{console.error(error);process.exitCode=1;});
