const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const renderer = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
function productionFunction(name) {
  const source = renderer.match(new RegExp(`function ${name}\\([^]*?\\n\\}`));
  assert.ok(source, `Missing renderer function ${name}`);
  return source[0];
}
function imageElement() {
  return {style: {}, src: '', getAttribute(name) {return this[name];},
    removeAttribute(name) {delete this[name];}};
}
const context = {
  role: 'preview',
  sceneBackgroundImage: imageElement(), sceneCardImage: imageElement(),
  stage: {dataset: {}, offsetWidth: 1280, offsetHeight: 720,
    style: {setProperty() {}}, classList: {toggle() {}}},
  gentleRainDrops: null, buildGentleRainDrops() {}, loadComponentAssets() {},
};
vm.createContext(context);
for (const name of ['presentationVisualRole', 'effectivePresentationAppearance', 'sceneImageObjectFit', 'applySceneComponents']) {
  vm.runInContext(productionFunction(name), context);
}
const state = {
  background_source: 'image', background_image_url: '/background.png',
  card_source: 'image', card_image_url: '/card.png',
  background_image_fit: 'contain', card_image_fit: 'stretch',
};
for (const [fit, css] of [['cover', 'cover'], ['contain', 'contain'], ['stretch', 'fill'], ['invalid', 'cover'], [undefined, 'cover']]) {
  context.applySceneComponents({...state, background_image_fit: fit, card_image_fit: fit});
  assert.equal(context.sceneBackgroundImage.style.objectFit, css);
  assert.equal(context.sceneCardImage.style.objectFit, fit === 'stretch' ? 'fill' : 'cover');
}
context.applySceneComponents(state);
assert.equal(context.sceneBackgroundImage.style.objectFit, 'contain');
assert.equal(context.sceneCardImage.style.objectFit, 'fill');
// Changing fitting must keep the same image source, and clearing images must
// remove their source independently of the next fit choice.
assert.equal(context.sceneBackgroundImage.src, '/background.png');
context.applySceneComponents({...state, background_source: 'component', card_source: 'component'});
assert.equal(context.sceneBackgroundImage.src, undefined);
assert.equal(context.sceneCardImage.src, undefined);

const overrides = {...state, presentation_background_mode: 'fixed',
  presentation_background_source: 'image', presentation_background_image_url: '/presentation-bg.png',
  presentation_background_image_fit: 'stretch', presentation_card_mode: 'fixed',
  presentation_card_source: 'image', presentation_card_image_url: '/presentation-card.png',
  presentation_card_image_fit: 'cover'};
// OBS and normal Preview retain scene fitting even when Presentation is fixed.
for (const role of ['output', 'preview']) {
  context.role = role;
  context.applySceneComponents(context.effectivePresentationAppearance(overrides));
  assert.equal(context.sceneBackgroundImage.style.objectFit, 'contain');
  assert.equal(context.sceneCardImage.style.objectFit, 'fill');
}
for (const role of ['presentation', 'settings-preview']) {
  context.role = role;
  const effective = context.effectivePresentationAppearance({...overrides, settings_preview_as_presentation: true});
  context.applySceneComponents(effective);
  assert.equal(context.sceneBackgroundImage.style.objectFit, 'fill');
  assert.equal(context.sceneCardImage.style.objectFit, 'cover');
  context.applySceneComponents(context.effectivePresentationAppearance({
    ...overrides, settings_preview_as_presentation: true,
    presentation_background_mode: 'follow', presentation_card_mode: 'follow'}));
  assert.equal(context.sceneBackgroundImage.style.objectFit, 'contain');
  assert.equal(context.sceneCardImage.style.objectFit, 'fill');
}
console.log('Renderer image fitting, independent roles, fixed/follow Presentation and source changes passed.');
