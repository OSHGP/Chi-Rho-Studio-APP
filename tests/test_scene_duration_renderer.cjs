const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const path = require('path');
const root = path.resolve(__dirname, '..');
const renderer = fs.readFileSync(path.join(root, 'templates/standard_renderer/index.html'), 'utf8');
const region = renderer.slice(renderer.indexOf('let settingsDurationRequest = null;'), renderer.indexOf('\nfunction postCurrentSettingsPreviewSceneState()'));
let messages=[], posts=[], listener;
const child={postMessage: m=>messages.push(m)};
let nonce=0;
const ctx={role:'settings-preview',queueThumbnailMode:false,settingsPreviewToken:'private',
  crypto:{randomUUID:()=>`nonce-${++nonce}`},mediaHtml:{src:'http://local/pkg/index.html',contentWindow:child},
  currentState:{revision:5,content_type:'announcement',settings_preview_duration_estimate:true,
    crs_scene_state:{type:'chi-rho-scene-state',controls:{}}},
  resolvedMediaKind:()=> 'html',window:{addEventListener:(type,fn)=>listener=fn},
  fetch:(url,options)=>{posts.push({url,payload:JSON.parse(options.body)});return Promise.resolve();}};
vm.createContext(ctx);vm.runInContext(region,ctx);
vm.runInContext('postSettingsPreviewSceneState(currentState)',ctx);
assert.equal(messages[0].type,'chi-rho-scene-state'); // controls delivered before measurement
let request=messages.at(-1).request;
function report(data={},source=child){listener({source,data:{type:'chi-rho-duration-estimate',request,kind:'finite',seconds:20,...data}});}
report();assert.equal(posts.length,1);assert.equal(posts[0].payload.token,'private');
report({},{});report({request:'old'});report({seconds:Infinity});report({seconds:-1});report({seconds:'20'});
assert.equal(posts.length,1);
vm.runInContext('requestSettingsDuration(currentState)',ctx);
report();assert.equal(posts.length,1); // replaced nonce
request=messages.at(-1).request;report();assert.equal(posts.length,2);
assert(posts[1].payload.sequence>posts[0].payload.sequence);
ctx.currentState.revision=6;report();assert.equal(posts.length,2);
ctx.currentState.settings_preview_duration_estimate=false;
vm.runInContext('postSettingsPreviewSceneState(currentState)',ctx);report();assert.equal(posts.length,2);
ctx.currentState.settings_preview_duration_estimate=true;ctx.role='output';
vm.runInContext('postSettingsPreviewSceneState(currentState)',ctx);report();assert.equal(posts.length,2);
// Validate full inline renderer syntax as well as the exercised transport.
for(const m of renderer.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(m[1]);
console.log('PASS: duration feedback source, nonce, revision, bounded data, role isolation and renderer syntax.');
