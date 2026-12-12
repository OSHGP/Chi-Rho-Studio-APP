'use strict';
// Execute the actual fixed native JS operations with a package API stand-in.
// This exercises the public interface, not CEF transport or native rendering.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const native = fs.readFileSync(path.join(root, 'cef_custom_html_runtime/src/crs_cef_osr_helper.cpp'), 'utf8');
const operation = native.match(/R"OPERATORJS\(([\s\S]*?)\)OPERATORJS"/)[1];
const operator = new Function('return (' + operation + ')')();
const header = fs.readFileSync(path.join(root, 'cef_custom_html_runtime/src/crs_view_state_js.h'), 'utf8');
const view = new Function('return (' + header.match(/R"VIEWJS\(([\s\S]*?)\)VIEWJS"/)[1] + ')')();
global.requestAnimationFrame = callback => setImmediate(callback);
let branch = [], selected = null, generation = 1, activations = 0, ready = true;
const camera = '640,360,0';
function getState() {
  const items = [
    {id:'overview', label:'Overview', enabled:true},
    {id:'open', label:branch.length ? 'Galilee' : 'Regions', enabled:branch.length < 2},
    {id:'place', label:'Nazareth', enabled:branch.length === 2}
  ];
  if (branch.length) items.push({id:'back', label:'Back', enabled:true});
  return {version:1, title:'Map / '+(branch.at(-1)||'root'), revision:'menu-'+generation,
    items, current:selected};
}
global.window = {
  ChiRhoOperatorControls: {version:1, getState, async activate(id) {
    activations++;
    if (id === 'open') {branch.push(branch.length ? 'galilee' : 'regions'); selected=null; generation++;}
    else if (id === 'back') {branch.pop(); selected=null; generation++;}
    else if (id === 'overview') {branch=[]; selected='overview'; generation++;}
    else if (id === 'place') selected='place';
  }},
  ChiRhoViewState: {version:1, schema:'remote-v1', capture() {
    if (!ready) throw Error('Waiting for baked controls');
    return {view:camera, menu_path:[...branch], selected_place:selected};
  }, async restore(value) {
    if (!ready || value.view !== camera || !Array.isArray(value.menu_path)) throw Error('Invalid view');
    branch=[...value.menu_path]; selected=value.selected_place; generation++;
  }}
};
async function activate(action, revision=getState().revision) {
  return operator({action, menu_revision:revision}, true);
}
(async () => {
  const initial = await operator({}, false);
  assert.equal(initial.ok, true);
  assert.deepEqual((await operator({}, false)).state, initial.state);
  assert.equal(activations, 0);
  assert.equal((await activate('place')).ok, false); // Not enabled on root.
  assert.equal((await activate('missing')).ok, false);
  assert.equal(activations, 0);
  assert.equal((await activate('open')).state.title, 'Map / regions');
  assert.equal((await activate('open', initial.state.revision)).ok, false); // Same ID, old page.
  assert.deepEqual(branch, ['regions']);
  assert.equal((await activate('open')).state.title, 'Map / galilee');
  assert.equal((await activate('place')).state.current, 'place');
  const captured = await view({schema:'remote-v1'}, false);
  assert.equal(captured.ok, true);
  assert.deepEqual(captured.view, {view:camera, menu_path:['regions','galilee'], selected_place:'place'});
  await activate('back');
  assert.deepEqual(branch, ['regions']);
  await activate('overview');
  assert.deepEqual(branch, []);
  const beforeRestore = getState().revision;
  const restored = await view({schema:'remote-v1', view:captured.view}, true);
  assert.equal(restored.ok, true);
  const menu = (await operator({}, false)).state;
  assert.equal(menu.title, 'Map / galilee');
  assert.equal(menu.current, 'place');
  assert.notEqual(menu.revision, beforeRestore);
  assert.equal(restored.view.view, camera); // Only menu/selection changed.
  ready=false;
  assert.equal((await view({schema:'remote-v1'}, false)).ok, false);
  assert.equal((await view({schema:'remote-v1', view:captured.view}, true)).ok, false);
  console.log('PASS: actual native operator/view JS with changing menu pages, stale/disabled actions, Back/Overview and camera-unchanged branch restore.');
})().catch(error => {console.error(error); process.exitCode=1;});
