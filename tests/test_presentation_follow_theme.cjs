// Exercise production palettes and independent component following for every output role.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
for (const script of source.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(script[1]);
const style = () => ({setProperty(key, value) {this[key] = value;}});
const context = {
  role: 'output', stage: {style: style()}, designLayer: {style: style()},
  document: {documentElement: {style: style()}, body: {style: style()}},
  presentationVisualRole(state) {return context.role === 'presentation' || !!state.settings_preview_as_presentation;},
  normalizedThemeValues: theme => theme,
  applyThemeVariables(target, theme) {target.palette = theme;},
};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function usesIdleTheme('), source.indexOf('function applyAspectRatio(')), context);
vm.runInContext(source.slice(source.indexOf('function effectivePresentationAppearance('), source.indexOf('const loadedComponents =')), context);
const fixed = {background: '#abcdef', text_primary: '#101010'};
const idle = {background: '#333333'};
for (const role of ['output', 'preview', 'presentation', 'settings-preview']) {
  context.role = role;
  const audience = ['presentation', 'settings-preview'].includes(role);
  for (const kind of ['bible', 'hymn', 'announcement']) {
    const scene = {id: 'custom_'+kind, background: '#123456', text_primary: '#eeeeee'};
    for (const themeMode of ['follow', 'fixed', undefined]) {
      for (const cardMode of ['follow', 'fixed']) {
        for (const backgroundMode of ['follow', 'fixed']) {
          const state = {content_type: kind, settings_preview_as_presentation: role === 'settings-preview',
            church_theme: scene, presentation_theme: fixed, idle_theme: idle,
            presentation_theme_mode: themeMode, presentation_card_mode: cardMode,
            presentation_background_mode: backgroundMode,
            card_id: 'scene_card', background_id: 'two_color_gradient',
            background_gradient_style: 'radial', background_gradient_center_x: 27,
            presentation_card_id: 'plain_panel', presentation_background_id: 'gradient'};
          const effective = context.effectivePresentationAppearance(state);
          const expected = audience && themeMode !== 'follow' ? fixed : scene;
          assert.equal(context.visualThemeForState(effective), expected);
          context.applyChurchTheme(effective); context.applyPresentationTheme(effective);
          assert.equal(context.stage.palette, expected);
          assert.equal(context.designLayer.palette, expected);
          assert.equal(context.stage.style.background, audience ? expected.background : 'transparent');
          assert.equal(effective.card_id, audience && cardMode === 'fixed' ? 'plain_panel' : 'scene_card');
          assert.equal(effective.background_id, audience && backgroundMode === 'fixed' ? 'gradient' : 'two_color_gradient');
          if (!audience || backgroundMode === 'follow') {
            assert.equal(effective.background_gradient_style, 'radial');
            assert.equal(effective.background_gradient_center_x, 27);
          }
          assert.equal(context.visualThemeForState({...effective, idle: true}), idle);
          if (audience) assert.equal(context.visualThemeForState({...effective, transparent_blank: true, presentation_transparent_blank_mode: 'idle'}), idle);
          assert.equal(state.card_id, 'scene_card');
        }
      }
    }
  }
}
console.log('PASS: Theme/Card/Background independent combinations, custom Scene palettes, legacy fixed default, Idle, Settings Preview, Preview/OBS isolation and renderer syntax.');
