const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = process.argv[2] || path.join(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'templates/standard_renderer/index.html'), 'utf8');
// Parse the complete renderer as well as exercising the production helpers.
for (const script of source.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(script[1]);
const start = source.indexOf('function usesIdleTheme(');
const end = source.indexOf('function applyAspectRatio(', start);
assert(start > 0 && end > start);
const makeStyle = () => ({setProperty(key, value) {this[key] = value;}});
const context = {
  role: 'output', stage: {style: makeStyle()}, designLayer: {style: makeStyle()},
  document: {documentElement: {style: makeStyle()}, body: {style: makeStyle()}},
  presentationVisualRole(state) {return context.role === 'presentation' || Boolean(state.settings_preview_as_presentation);},
  normalizedThemeValues: theme => theme,
  applyThemeVariables(target, theme) {target.palette = theme;},
  mostContrastingColor: values => values[0], hexToRgb: value => value,
};
vm.createContext(context);
vm.runInContext(source.slice(start, end), context);
const state = {content_type: 'hymn', scroll_mode: 'verse_by_verse', context_opacity: 70,
  active_verse_index: 3, presentation_scroll_mode: 'continuous', presentation_context_opacity: 35,
  church_theme: {background: '#111111'}, presentation_theme: {background: '#EEEEEE'},
  idle_theme: {background: '#331155'}};
for (const role of ['output', 'preview']) {
  context.role = role;
  assert.equal(context.effectiveReadingState(state), state);
  assert.equal(context.visualThemeForState(state), state.church_theme);
  context.applyPresentationTheme({...state, idle: true});
  assert.equal(context.stage.style.background, '#331155');
  context.applyChurchTheme({...state, idle: true});
  assert.equal(context.stage.palette, state.idle_theme);
  assert.equal(context.designLayer.palette, state.idle_theme);
  context.applyPresentationTheme(state);
  assert.equal(context.stage.style.background, 'transparent');
}
for (const role of ['presentation', 'settings-preview']) {
  context.role = role;
  const input = {...state, settings_preview_as_presentation: role === 'settings-preview'};
  const result = context.effectiveReadingState(input);
  assert.equal(result.scroll_mode, 'continuous');
  assert.equal(result.context_opacity, 35);
  assert.equal(result.active_verse_index, 3);
  assert.equal(input.scroll_mode, 'verse_by_verse');
  assert.equal(context.effectiveReadingState({...input, scroll_mode: 'continuous', presentation_scroll_mode: 'verse_by_verse'}).scroll_mode, 'verse_by_verse');
  assert.equal(context.effectiveReadingState({...input, content_type: 'bible', parallel_enabled: true, parallel_layout: 'stacked'}).scroll_mode, 'verse_by_verse');
  context.applyPresentationTheme(input);
  assert.equal(context.stage.style.background, '#EEEEEE');
  context.applyPresentationTheme({...input, idle: true});
  assert.equal(context.stage.style.background, '#331155');
  context.applyPresentationTheme({...input, transparent_blank: true, presentation_transparent_blank_mode: 'idle'});
  assert.equal(context.stage.style.background, '#331155');
  const media = {...input, content_type: 'announcement'};
  assert.equal(context.effectiveReadingState(media), media);
}
context.role = 'settings-preview';
context.applyPresentationTheme({...state, idle: true});
assert.equal(context.stage.style.background, '#331155');
assert.match(source, /#stage\.idle \.design-layer\s*,\s*#stage\.idle \.background-dim-layer\s*\{\s*display: none !important;/);
assert.match(source, /const state = effectiveReadingState\(await response\.json\(\)\)/);
for (const name of ['applyEmbeddedRevision', 'renderEmbeddedState']) {
  assert.match(source, new RegExp('function '+name+'\\([^)]*\\) \\{\\s*state = effectiveReadingState\\(state\\);'));
}
assert.match(source, /if \(role !== "settings-preview" \|\| !state\) return;\s*state = effectiveReadingState\(state\);/);
console.log('PASS: Idle palettes/backgrounds across roles, independent Presentation reading and opacity, focus preservation, stacked Parallel, Media isolation and renderer syntax.');
