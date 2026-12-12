const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const renderer = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const classes = new Map(), properties = new Map();
function imageElement() {
  return {style: {}, getAttribute(name) {return this[name];}, removeAttribute(name) {delete this[name];}};
}
const context = {
  role: 'preview', sceneBackgroundImage: imageElement(), sceneCardImage: imageElement(),
  stage: {dataset: {}, offsetWidth: 1280, offsetHeight: 720,
    style: {setProperty(key, value) {properties.set(key, value);}},
    classList: {toggle(key, value) {classes.set(key, value);}}},
  gentleRainDrops: null, buildGentleRainDrops() {}, loadComponentAssets() {},
};
vm.createContext(context);
for (const name of ['presentationVisualRole', 'effectivePresentationAppearance', 'sceneImageObjectFit', 'applySceneComponents']) {
  const source = renderer.match(new RegExp(`function ${name}\\([^]*?\\n\\}`));
  assert.ok(source, name);
  vm.runInContext(source[0], context);
}
const state = {background_id: 'cloud_tunnel', background_capabilities: {automatic_dimming: true},
  background_auto_dim: true, background_dim_strength: 40,
  card_source: 'component', card_id: 'frosted_glass'};
function check(value, expected) {
  const saved = JSON.stringify(value);
  context.applySceneComponents(context.effectivePresentationAppearance(value));
  assert.equal(classes.get('background-auto-dim'), expected);
  if (!expected && value.card_source !== 'image') {
    assert.equal(properties.get('--background-dim-opacity'), '0');
    assert.equal(properties.get('--crs-background-dim'), '0');
  }
  assert.equal(JSON.stringify(value), saved, 'Rendering must not change saved preferences');
}
for (const card_id of ['frosted_glass', 'plain_panel', 'simple_frame', 'third-party.card']) check({...state, card_id}, false);
check({...state, card_source: 'image', card_image_url: '/card.png'}, true);
check({...state, card_source: 'image', card_image_url: ''}, false); // Missing image falls back to HTML.
check({...state, card_id: 'none'}, true);
check({...state, card_source: 'image', card_image_url: '/card.png', background_auto_dim: false}, false);
check({...state, card_source: 'image', card_image_url: '/card.png', background_capabilities: {}}, false);
for (const role of ['presentation', 'settings-preview']) {
  context.role = role;
  const presentation = {...state, settings_preview_as_presentation: true,
    presentation_background_mode: 'follow', presentation_card_mode: 'fixed',
    presentation_card_source: 'component', presentation_card_id: 'frosted_glass'};
  check(presentation, false);
  // A fixed image card can restore dimming even when the Scene uses HTML.
  const image = {...presentation, presentation_card_source: 'image', presentation_card_image_url: '/presentation.png'};
  context.applySceneComponents(context.effectivePresentationAppearance(image));
  assert.equal(classes.get('background-auto-dim'), true);
  check({...image, presentation_card_mode: 'follow'}, false);
}
console.log('HTML card dimming suppression, image restoration, saved settings and Presentation passed.');
