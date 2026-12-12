const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync(require('path').join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const start = source.indexOf('function applyContinuousFocusState(state) {');
const end = source.indexOf('\nfunction ', start + 1);
let resets = 0, clears = 0;
const typography = {fontSize: '28px', lineHeight: '35px'};
const context = {
  clearContinuousFocusStyles() { clears++; },
  resetContinuousTypography() { resets++; typography.fontSize = ''; typography.lineHeight = ''; },
};
vm.createContext(context);
vm.runInContext(source.slice(start, end), context);
for (const mode of ['cue', 'automatic', 'all']) {
  for (const scroll_mode of ['verse_by_verse', 'continuous']) {
    for (const step of [0, 1, 2, 3, 2, 0]) {
      assert.equal(context.applyContinuousFocusState({
        content_type: 'text', text_reveal_mode: mode, text_visible_steps: step, scroll_mode
      }), 0);
      assert.deepEqual(typography, {fontSize:'28px', lineHeight:'35px'});
    }
  }
}
assert.equal(resets, 0);
assert.equal(clears, 36);
context.applyContinuousFocusState({content_type:'bible', scroll_mode:'verse_by_verse'});
assert.equal(resets, 1);
assert.equal(typography.fontSize, '');
console.log('Text reveal keeps fitted typography; non-Text cleanup remains active.');
