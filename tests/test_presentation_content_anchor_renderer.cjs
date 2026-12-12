const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const roles = source.slice(source.indexOf('function presentationVisualRole'), source.indexOf('const embeddedOutput'));
const anchors = source.slice(source.indexOf('  const resolvedContentAnchor ='), source.indexOf('  for (const alignment of'));
function apply(role, state) {
  const selected = new Set();
  const context = {role, state, stage:{classList:{toggle(name,on){if(on)selected.add(name);else selected.delete(name);}}}};
  vm.createContext(context); vm.runInContext(roles + anchors, context);
  return [...selected];
}
for (const content_type of ['bible','hymn']) {
  for (const content_anchor of ['top','center','bottom']) {
    for (const presentation_card_size of ['large','fullscreen']) {
      const state={content_type, content_anchor, presentation_card_size, scroll_mode:'verse_by_verse'};
      assert.deepEqual(apply('presentation',state),['anchor-center']);
      assert.deepEqual(apply('settings-preview',{...state,settings_preview_as_presentation:true}),['anchor-center']);
      for (const role of ['preview','output','settings-preview']) {
        assert.deepEqual(apply(role,state),['anchor-'+content_anchor]);
        assert.deepEqual(apply(role,{...state,scroll_mode:'continuous'}),['anchor-center']);
      }
    }
  }
}
// This change does not impose Bible/Hymn anchor policy on Media or Idle.
for (const content_type of ['announcement','idle']) {
  assert.deepEqual(apply('presentation',{content_type,content_anchor:'bottom'}),['anchor-bottom']);
}
console.log('PASS: Bible/Hymn Presentation centers text; Preview/OBS keep Scene anchors.');
