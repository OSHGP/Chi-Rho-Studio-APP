const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const start = source.indexOf('function singleColorBackground(state) {');
const end = source.indexOf('\nconst loadedComponents', start);
assert(start >= 0 && end > start);
const context = {presentation: false};
vm.createContext(context);
vm.runInContext('function presentationVisualRole() { return presentation; }\n' + source.slice(start, end), context);

assert.equal(context.singleColorBackground({}), 'var(--church-background)');
assert.equal(context.singleColorBackground({background_color_mode: 'theme', background_custom_color: '#ABCDEF'}), 'var(--church-background)');
assert.equal(context.singleColorBackground({background_color_mode: 'custom', background_custom_color: '#123456'}), '#123456');
for (const invalid of ['red', 'url(https://invalid/)', '#ABC', '#GG1122']) {
  assert.equal(context.singleColorBackground({background_color_mode: 'custom', background_custom_color: invalid}), 'var(--church-background)');
}
const state = {background_id: 'single_color', background_color_mode: 'custom', background_custom_color: '#112233',
  presentation_background_mode: 'fixed', presentation_background_id: 'single_color',
  presentation_background_color_mode: 'custom', presentation_background_custom_color: '#AABBCC'};
// Preview/OBS retain their own Scene values even when Presentation is fixed.
assert.equal(context.effectivePresentationAppearance(state), state);
context.presentation = true;
let effective = context.effectivePresentationAppearance(state);
assert.equal(context.singleColorBackground(effective), '#AABBCC');
assert.equal(state.background_custom_color, '#112233');
effective = context.effectivePresentationAppearance({...state, presentation_background_mode: 'follow'});
assert.equal(context.singleColorBackground(effective), '#112233');
effective = context.effectivePresentationAppearance({...state, presentation_background_color_mode: 'theme'});
assert.equal(context.singleColorBackground(effective), 'var(--church-background)');
console.log('Single Color renderer: theme/custom, invalid values, Preview/OBS and fixed/follow Presentation checks passed.');
