const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
function production(name) {
  const match = source.match(new RegExp(`function ${name}\\([^]*?\\n\\}`));
  assert.ok(match, name);
  return match[0];
}
let height = 70;
let referenceHeight = 200;
let displayedHeight = 100;
let probes = 0;
let contentPadding = 0;
const reports = [];
const context = {
  role: 'settings-preview', settingsPreviewToken: 'private-preview', settingsCardSizeFeedbackKey: '', autoCardHeightCache: new Map(),
  getComputedStyle() {return {paddingTop: '0px', paddingBottom: `${contentPadding}px`};},
  fetch(url, options) {reports.push({url, ...JSON.parse(options.body)}); return Promise.resolve({ok: true});},
  stage: {offsetWidth: 1280, offsetHeight: 720, dataset: {}, classList: {toggle() {}}, style: {setProperty(name, value) {if (name === '--card-height') height = parseFloat(value);}}},
  document: {
    createTextNode(text) {return {text};},
    createElement() {
      return {style: {}, appendChild() {}, get offsetHeight() {return referenceHeight;}, remove() {probes--;}};
    },
  },
  content: {style: {}, dataset: {}, appendChild() {probes++;},
    get scrollHeight() {return Math.max(active.offsetHeight + contentPadding, context.viewport.clientHeight);}},
  viewport: {get clientHeight() {return height / 100 * 720 * 0.84 - 72;}},
};
const active = {style: {}, classList: {add() {}, remove() {}},
  get offsetHeight() {return displayedHeight * (parseFloat(context.content.style.fontSize || '50') / 50);}};
context.resetVerseModeTypography = () => {delete context.content.style.fontSize;};
context.logicalScrollItems = () => [active];
vm.createContext(context);
for (const name of ['presentationVisualRole', 'resolvedVisualRole', 'resolvedCardGeometry',
  'publishSettingsCardSizeFeedback', 'automaticCardHeightKey', 'applyCardGeometry', 'configuredTextFitValues', 'measureLibraryCardReference', 'fitAutomaticCardHeight', 'fitSingleSectionToViewport']) {
  vm.runInContext(production(name), context);
}
const state = {revision: 10, card_size: 'auto_height', card_position: 'center', card_width: 65,
  content_type: 'hymn', card_auto_height_sample: {text: 'Longest installed section'}, settings_preview_size_warning: 'Library too tall'};
context.fitAutomaticCardHeight(state);
assert.equal(height, 45);
assert.equal(reports.at(-1).overflow, false);
// Changing active/sample content never changes the stable sizing reference.
for (displayedHeight of [50, 100, 200]) {
  context.fitSingleSectionToViewport({...state, font_size: 50}, active);
  context.applyCardGeometry({...state, font_size: 50, verses: [{text: 'different preview'}]});
  assert.equal(height, 45); // no intermediate reset to the stored preset height
  assert.equal(context.content.dataset.fittedFontSize, '50');
}
assert.equal(probes, 0); // no leftover measurement nodes affecting scrolling
referenceHeight = 100;
context.fitAutomaticCardHeight({...state, card_position: 'top'});
assert.equal(height, 35);
context.fitAutomaticCardHeight({...state, card_position: 'left', card_fill_edge: true});
assert.equal(height, 100);
referenceHeight = 900;
displayedHeight = 100;
context.fitSingleSectionToViewport({...state, font_size: 50}, active);
assert.equal(height, 100);
assert.equal(context.content.dataset.fittedFontSize, '50'); // short displayed content keeps its font
assert.equal(reports.at(-1).overflow, true); // report the library reference, not the short sample
assert.equal(reports.at(-1).token, 'private-preview');
displayedHeight = 900;
assert.equal(context.fitSingleSectionToViewport({...state, font_size: 50}, active), 28);
assert.equal(height, 100);
context.role = 'output';
const beforeOutput = reports.length;
context.fitAutomaticCardHeight(state);
assert.equal(reports.length, beforeOutput); // feedback belongs only to isolated Settings previews
context.role = 'presentation';
height = 78;
context.fitAutomaticCardHeight(state);
assert.equal(height, 78);
context.role = 'settings-preview';
height = 55;
context.fitAutomaticCardHeight({...state, card_size: 'medium'});
assert.equal(height, 55);
referenceHeight = 100;
for (const layout of ['stacked', 'side_by_side']) {
  const parallel = {...state, content_type: 'bible', parallel_enabled: true, parallel_layout: layout};
  const geometry = context.resolvedCardGeometry(parallel, 'settings-preview');
  assert.equal(geometry.size, 'large');
  assert.equal(geometry.height, 78);
  context.applyCardGeometry(parallel);
  context.fitAutomaticCardHeight(parallel);
  assert.equal(height, 78);
  assert.equal(context.resolvedCardGeometry({...parallel, card_size: 'custom', card_height: 60}, 'settings-preview').height, 60);
}
context.applyCardGeometry({...state, content_type: 'bible', card_height: 56});
assert.equal(context.resolvedCardGeometry({...state, content_type: 'bible'}, 'settings-preview').size, 'auto_height');
assert.equal(probes, 0);
// An initial asynchronous scan holds one full-height geometry across verses.
const pending = {...state, revision: 11, content_type: 'bible', card_auto_height_sample: {pending: true}};
context.fitAutomaticCardHeight(pending);
assert.equal(height, 100);
assert.equal(reports.at(-1).overflow, false);
for (displayedHeight of [40, 300]) {
  context.fitSingleSectionToViewport(pending, active);
  context.applyCardGeometry(pending);
  assert.equal(height, 100);
}
context.fitAutomaticCardHeight({...pending, revision: 12, card_auto_height_sample: {text: 'Completed library reference'}});
assert.ok(height < 100);
// Manual sizing is fixed through font/width changes until explicitly calculated.
const manual = {...state, revision: 20, content_type: 'bible', card_height: 56,
  card_auto_height_manual: true, card_auto_height_calculate: false,
  card_auto_height_sample: {}};
for (const changed of [manual, {...manual, font_size: 70, line_spacing: 150, card_width: 30}]) {
  context.applyCardGeometry(changed);
  context.fitAutomaticCardHeight(changed);
  assert.equal(height, 56);
  assert.equal(probes, 0);
}
const calculate = {...manual, revision: 21, card_auto_height_calculate: true,
  card_auto_height_sample: {text: 'Longest installed content'}};
context.fitAutomaticCardHeight(calculate);
const calculated = height;
assert.equal(reports.at(-1).height, calculated);
context.applyCardGeometry(calculate);
assert.equal(reports.at(-1).height, calculated); // cached geometry retains feedback
context.document.fonts = {status: 'loading'};
context.fitAutomaticCardHeight({...calculate, revision: 22});
assert.equal(reports.at(-1).height, null); // wait for final font metrics
context.document.fonts.status = 'loaded';
context.fitAutomaticCardHeight({...calculate, revision: 22});
assert.equal(reports.at(-1).height, height);
// The calculated card must reserve the same bottom padding as playback.
contentPadding = 66; // configured 50 px font at 132% line spacing
referenceHeight = displayedHeight = 200;
const padded = {...state, revision: 30, content_type: 'bible', font_size: 50,
  card_auto_height_manual: true, card_auto_height_calculate: true};
context.fitAutomaticCardHeight(padded);
assert.equal(height, 56); // 45% would fit the verse alone and incorrectly shrink it
const paddedHeight = height;
context.fitSingleSectionToViewport({...padded, card_auto_height_calculate: false, card_height: paddedHeight}, active);
assert.equal(context.content.dataset.fittedFontSize, '50');
assert.equal(height, paddedHeight);
contentPadding = 0;
// The scheduled fit must carry geometry/reference rather than a text-only state.
context.clearVerseModeFitHandles = () => {};
context.verseModeFitGeneration = 0;
context.requestAnimationFrame = () => 1;
context.setTimeout = () => 1;
vm.runInContext(production('scheduleVerseModeTextFit'), context);
context.scheduleVerseModeTextFit(state);
assert.equal(context.verseModeFitSnapshot.state.card_size, 'auto_height');
assert.equal(context.verseModeFitSnapshot.state.card_auto_height_sample.text, state.card_auto_height_sample.text);
assert.ok(!source.includes('id="settingsSizeWarning"')); // warning is rendered by Qt, not scaled into the browser
console.log('Stable Auto Height and isolated sizing feedback checks passed.');
