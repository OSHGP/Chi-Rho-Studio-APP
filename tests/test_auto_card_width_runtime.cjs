const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
function production(name) {
  const match=source.match(new RegExp(`function ${name}\\([^]*?\\n\\}`));
  assert.ok(match,name);return match[0];
}
let width=82,height=60,scale=10000,probes=0;
const reports=[];
const context={role:'settings-preview',settingsPreviewToken:'width-preview',settingsCardSizeFeedbackKey:'',autoCardHeightCache:new Map(),
 fetch(url,options){reports.push(JSON.parse(options.body));return Promise.resolve({ok:true});},
 stage:{offsetWidth:1920,offsetHeight:1080,dataset:{},classList:{toggle(){}},style:{setProperty(name,value){if(name==='--card-width')width=parseFloat(value);if(name==='--card-height')height=parseFloat(value);}}},
 viewport:{get clientHeight(){return height/100*1080*0.84-72;}},
 getComputedStyle(){return {paddingTop:'0',paddingBottom:'40'};},
 document:{fonts:{status:'loaded'},createTextNode(text){return {text};},createElement(){return {style:{},appendChild(){},get offsetHeight(){return Math.ceil(scale/width);},remove(){probes--;}};}},
 content:{appendChild(){probes++;}}
};
vm.createContext(context);
for(const name of ['presentationVisualRole','resolvedVisualRole','resolvedCardGeometry','publishSettingsCardSizeFeedback','automaticCardHeightKey','applyCardGeometry','configuredTextFitValues','measureLibraryCardReference','fitAutomaticCardWidth','fitAutomaticCardHeight'])vm.runInContext(production(name),context);
const state={revision:1,content_type:'hymn',card_size:'auto_width',card_position:'center',card_width:82,card_height:60,card_auto_height_manual:true,card_auto_height_calculate:true,card_auto_height_sample:{text:'Longest reference'}};
context.applyCardGeometry(state);context.fitAutomaticCardHeight(state);
const measured=width;
assert.ok(measured>=20&&measured<82);
assert.equal(height,60);assert.equal(reports.at(-1).width,measured);assert.equal(reports.at(-1).height,null);assert.equal(reports.at(-1).overflow,false);
// Cached geometry stays at the result, even if preview text changes.
context.applyCardGeometry({...state,verses:[{text:'short'}]});assert.equal(width,measured);assert.equal(height,60);
assert.equal(probes,0);
const manual={...state,revision:2,card_width:measured,card_auto_height_calculate:false};
scale=90000;context.applyCardGeometry(manual);context.fitAutomaticCardHeight(manual);assert.equal(width,measured);assert.equal(probes,0);
context.applyCardGeometry({...state,revision:3});context.fitAutomaticCardHeight({...state,revision:3});assert.equal(width,100);assert.equal(height,60);assert.equal(reports.at(-1).overflow,true);
// Fonts loading cannot publish a premature accepted width.
context.document.fonts.status='loading';context.fitAutomaticCardHeight({...state,revision:4});assert.equal(reports.at(-1).width,null);
context.document.fonts.status='loaded';
for(const layout of ['stacked','side_by_side']) {
 const g=context.resolvedCardGeometry({...state,content_type:'bible',parallel_enabled:true,parallel_layout:layout});assert.equal(g.size,'large');assert.equal(g.width,82);assert.equal(g.height,78);
}
const p=context.resolvedCardGeometry({...state},'presentation');assert.equal(p.size,'large');
context.role='output';const count=reports.length;context.fitAutomaticCardHeight(manual);assert.equal(reports.length,count);
console.log('Auto Width wrapping, saved width, overflow, font readiness, and role isolation passed.');
