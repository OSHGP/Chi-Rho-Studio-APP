// Execute the production sample-selection block; no browser/output services.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const start = source.indexOf('  stage.classList.toggle("visual-preview-card-reference"');
const end = source.indexOf('  stage.classList.toggle("no-hidden-frame"', start);
assert(start >= 0 && end > start);
const code = source.slice(start, end);
const label = {textContent: ''};
const attrs = {};
const classes = new Set();
const stage = {
  classList: {toggle(name, on) {on ? classes.add(name) : classes.delete(name);}},
  querySelector(selector) {
    return selector === '.visual-thumbnail-label' ? label
      : {setAttribute(name, value) {attrs[name] = value;}};
  }
};
function render(state, role = 'settings-preview', queueThumbnailMode = false) {
  vm.runInNewContext(code, {state, stage, role, queueThumbnailMode});
}
const details = {visual_preview_card_only: true, visual_preview_card_reference: true,
  visual_thumbnail_label: 'Card', visual_thumbnail_background_label: 'Background'};
render(details);
assert(classes.has('visual-thumbnail-card'));
assert.equal(label.textContent, 'Card');
assert.equal(attrs['data-visual-thumbnail-background-label'], 'Background');
render({...details, visual_thumbnail_label: 'Карточка', visual_thumbnail_background_label: 'Фон'});
assert.equal(label.textContent, 'Карточка');
assert.equal(attrs['data-visual-thumbnail-background-label'], 'Фон');
render({...details, visual_thumbnail_label: '<img src=x onerror=bad()>'});
assert.equal(label.textContent, '<img src=x onerror=bad()>');
for (const role of ['preview', 'presentation', 'output']) {
  render(details, role);
  assert(!classes.has('visual-thumbnail-card'));
  assert.equal(label.textContent, '');
  assert.equal(attrs['data-visual-thumbnail-background-label'], '');
}
render({...details, visual_preview_card_reference: false, visual_preview_card_only: false,
        visual_thumbnail_card: true}, 'settings-preview', true);
assert(classes.has('visual-thumbnail-card'));
assert.equal(label.textContent, 'Card');
render({visual_preview_background_only: true});
assert(!classes.has('visual-thumbnail-card'));
assert.equal(label.textContent, '');
assert.equal(attrs['data-visual-thumbnail-background-label'], '');
const css = source.slice(source.indexOf('<style>'), source.indexOf('</style>'));
assert(!css.includes('content: "Chi Rho Studio"'));
assert(css.includes('content: attr(data-visual-thumbnail-background-label)'));
assert(css.includes('#stage.visual-thumbnail-card .visual-thumbnail-label {\n  display: grid;'));
assert(source.includes('id="visualThumbnailCardLabel" class="visual-thumbnail-label"'));
for (const match of source.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)) {
  new vm.Script(match[1]);
}
console.log('PASS: Details/thumbnail sample labels, translations, literal text, live-output exclusion, clearing, CSS contract and full renderer syntax.');
