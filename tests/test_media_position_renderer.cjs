const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const roleStart = source.indexOf('function presentationVisualRole(');
const roleEnd = source.indexOf('const embeddedOutput', roleStart);
const start = source.indexOf('function applyAspectRatio(');
const end = source.indexOf('function continuousUsesContext(', start);
assert(roleStart >= 0 && roleEnd > roleStart && start >= 0 && end > start);
const properties = new Map();
const context = vm.createContext({
  stage: {dataset: {}},
  document: {documentElement: {style: {setProperty: (key, value) => properties.set(key, value)}}},
  requestAnimationFrame() {},
  fitStage() {},
});
vm.runInContext(source.slice(roleStart, roleEnd) + source.slice(start, end), context);
for (const savedRatio of ['16:9', '4:3']) {
  for (const role of ['preview', 'output', 'presentation', 'settings-preview']) {
    context.role = role;
    for (const position of ['top', 'bottom', 'left', 'right', 'center']) {
      for (const size of ['small', 'medium', 'large', 'custom']) {
        const state = {content_type: 'announcement', video_mode: 'framed', presentation_card_size: 'large',
          card_position: position, card_size: size, card_width: 20, card_fill_edge: true,
          aspect_ratio: savedRatio, presentation_aspect_ratio: savedRatio};
        properties.clear();
        context.stage.dataset = {};
        context.applyAspectRatio(state);
        assert.equal(context.stage.dataset.aspectRatio, '16:9');
        assert.equal(properties.get('--stage-width'), '1920px');
        assert.equal(properties.get('--stage-height'), '1080px');
        const geometry = context.resolvedCardGeometry(state);
        assert.equal(geometry.position, role === 'presentation' ? 'center' : position);
        assert.equal(geometry.fillEdge, false);
        assert.equal(geometry.width, role === 'presentation' ? 82 : {small: 48, medium: 65, large: 82, custom: 20}[size]);
        const stageRatio = parseInt(properties.get('--stage-width'), 10)
          / parseInt(properties.get('--stage-height'), 10);
        assert(Math.abs((geometry.width * stageRatio / geometry.height) - 16/9) < 1e-10);
        state.presentation_card_size = 'fullscreen';
        const full = context.resolvedCardGeometry(state, 'presentation');
        assert.equal(full.position, 'center');
        assert.equal(full.width, 100);
        assert.equal(full.height, 100);
        assert.equal(context.resolvedMediaFullscreen(state, 'preview'), false);
        if (role === 'settings-preview') {
          state.settings_preview_as_presentation = true;
          assert.equal(context.resolvedMediaFullscreen(state), true);
          assert.equal(context.resolvedCardGeometry(state).width, 100);
        }
        state.video_mode = 'fullscreen';
        assert.equal(context.resolvedMediaFullscreen(state, 'preview'), true);
      }
    }
  }
}
console.log('PASS: Media positions, fixed 16:9 sizes, narrow edge frames, and independent Presentation fullscreen');
