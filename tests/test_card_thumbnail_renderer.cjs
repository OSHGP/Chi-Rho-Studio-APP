const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const toggle = source.split('\n').find(line => line.includes('stage.classList.toggle("visual-thumbnail-card",'));
assert(toggle);
for (const thumbnailMode of [false, true]) {
  for (const representativeCard of [false, true]) {
    const classes = new Set();
    const context = {queueThumbnailMode: thumbnailMode, state: {visual_thumbnail_card: representativeCard},
      stage: {classList: {toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name)}}};
    vm.runInNewContext(toggle, context);
    assert.equal(classes.has('visual-thumbnail-card'), thumbnailMode && representativeCard);
    context.state.visual_thumbnail_card = false;
    vm.runInNewContext(toggle, context);
    assert.equal(classes.has('visual-thumbnail-card'), false);
  }
}
// The thumbnail exception exposes sample copy only; footer and Details-only
// reference policies still use the existing Card inspection selectors.
assert(source.includes('#stage.visual-preview-card-only .text-viewport,'));
assert(source.includes('#stage.visual-preview-card-only .reference-bar,'));
assert(!source.includes('#stage.visual-thumbnail-card .design-layer {'));
assert(source.includes('.background-gradient .design-layer {'));
assert(source.includes('#stage.visual-preview-card-reference .design-layer::after,'));
assert(source.includes('#stage.visual-thumbnail-card .design-layer::after,'));
assert(source.includes('.visual-thumbnail-label { display: none; }'));
assert(source.includes('id="visualThumbnailCardLabel"'));
assert(!source.includes('#stage.visual-thumbnail-card .content-window::after'));
assert(source.includes('#stage[data-card-id="frosted_glass"] .content-window::after {'));
assert(!source.includes('#stage.visual-thumbnail-background'));
assert(source.includes('content: attr(data-visual-thumbnail-background-label)'));
assert(source.includes('#stage.visual-thumbnail-card .visual-thumbnail-label {'));
console.log('PASS: representative Card thumbnail backdrop/text scoped to cache jobs; Details/live output unchanged');

const fitting = source.match(/function configuredTextFitValues\(state\) \{[\s\S]*?\n\}/)[0];
for (const queueThumbnailMode of [false, true]) {
  const context = {queueThumbnailMode};
  vm.runInNewContext(fitting + '; result = configuredTextFitValues({font_size:160,visual_thumbnail_card:true})', context);
  assert.equal(context.result.fontSize, 84);
}

const labels = source.split('\n').filter(line => line.includes('const thumbnailLabel =') || line.includes('const thumbnailBackgroundLabel =') || line.includes('?.setAttribute("data-visual-thumbnail-') || line.includes('.textContent = thumbnailLabel')).join('\n');
for (const queueThumbnailMode of [false, true]) {
  for (const visual_thumbnail_card of [false, true]) {
    const attributes = {};
    vm.runInNewContext(labels, {queueThumbnailMode, state: {visual_thumbnail_card, visual_thumbnail_label: 'Card', visual_thumbnail_background_label: 'Background'},
      stage: {querySelector: selector => ({setAttribute: (key, value) => { attributes[selector] = value; }, set textContent(value) { attributes[selector] = value; }})}});
    const active = queueThumbnailMode && visual_thumbnail_card;
    assert.equal(attributes['.visual-thumbnail-label'], active ? 'Card' : '');
    assert.equal(attributes['.design-layer'], active ? 'Background' : '');
  }
}
