"use strict";
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const html=fs.readFileSync(__dirname+"/../templates/standard_renderer/index.html","utf8");
// Execute the actual component-selection/loading portion. Later typography and
// motion work is unrelated to whether package assets reach the host document.
const start=html.indexOf("function applySceneComponents(state) {");
const end=html.indexOf('  stage.style.setProperty("--crs-card-blur"',start);
assert(start>=0 && end>start);
const selection=html.slice(start,end)+"\n}";
function take(state) {
  const calls=[],classes={},stage={dataset:{},classList:{toggle:(k,v)=>{classes[k]=v}}};
  const context={stage,sceneBackgroundImage:null,sceneCardImage:null,Boolean,String,
    buildGentleRainDrops(){},loadComponentAssets:(...args)=>calls.push(args)};
  vm.createContext(context);vm.runInContext(selection,context);
  context.applySceneComponents(state);
  return {call:calls.find(x=>x[0]==="card"),classes,stage};
}
const stale={card_stylesheet_url:"/component-assets/guest/cards/frosted_glass/style.css",
  card_fragment_url:"/component-assets/guest/cards/frosted_glass/fragment.html",
  card_script_url:"/component-assets/guest/cards/frosted_glass/script.js"};
for(const id of ["none","plain_panel","simple_frame","rounded_corner","soft_glass","frosted_glass","linen_card"]) {
  const result=take({...stale,card_id:id});
  assert.deepEqual(result.call,["card","","",""]);
  assert.equal(result.classes["card-"+id],true);
  assert.equal(result.classes["card-custom"],false);
}
const legacy=take({...stale,card_id:"test.legacy"});
assert.deepEqual(legacy.call,["card",stale.card_stylesheet_url,stale.card_fragment_url,stale.card_script_url]);
assert.equal(legacy.classes["card-custom"],true);
const image=take({...stale,card_id:"frosted_glass",card_source:"image",card_image_url:"/image.png"});
assert.deepEqual(image.call,["card","","",""]);
assert.equal(image.stage.dataset.cardId,"none");
const nativeAgain=take({card_id:"frosted_glass"});
assert.deepEqual(nativeAgain.call,["card","","",""]);
console.log("PASS: stock Cards ignore stale package assets; legacy and image Card selection remain compatible.");
