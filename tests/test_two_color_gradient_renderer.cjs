const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const start = source.indexOf('function twoColorGradientBackground(state) {');
const end = source.indexOf('\nconst loadedComponents', start);
assert(start >= 0 && end > start);
const context = {presentation: false};
vm.createContext(context);
vm.runInContext('function presentationVisualRole() { return presentation; }\n' + source.slice(start, end), context);
const render = state => context.twoColorGradientBackground(context.effectivePresentationAppearance(state));
const colors = 'var(--crs-background), var(--crs-background-alt)';
assert.equal(render({}), `linear-gradient(135deg, ${colors})`);
assert.equal(render({background_gradient_angle: 90}), `linear-gradient(90deg, ${colors})`);
assert.equal(render({background_gradient_style:'radial', background_gradient_center_x:0, background_gradient_center_y:100}),
  `radial-gradient(ellipse at 0% 100%, ${colors})`);
assert.equal(render({background_gradient_style:'radial', background_gradient_center_x:'url(x)', background_gradient_center_y:-5}),
  `radial-gradient(ellipse at 50% 0%, ${colors})`);
assert.equal(render({background_gradient_angle:Infinity}), `linear-gradient(135deg, ${colors})`);
const state = {background_gradient_angle:30, presentation_background_mode:'fixed',
  presentation_background_gradient_style:'radial', presentation_background_gradient_center_x:25,
  presentation_background_gradient_center_y:75};
assert.equal(render(state), `linear-gradient(30deg, ${colors})`);
context.presentation = true;
assert.equal(render(state), `radial-gradient(ellipse at 25% 75%, ${colors})`);
state.presentation_background_mode = 'follow';
assert.equal(render(state), `linear-gradient(30deg, ${colors})`);
// Native class switching removes the gradient on source changes, including images/Idle.
assert.match(source, /\.background-two_color_gradient \.design-layer \{ background: var\(--crs-two-color-gradient\); \}/);
assert.match(source, /"--crs-two-color-gradient", twoColorGradientBackground\(state\)/);
assert.match(source, /"--crs-background-alt": values.background_alt/);
const list = source.match(/const builtinBackgroundIds = (\[[^;]+\]);/);
assert(JSON.parse(list[1]).includes('two_color_gradient'));
for (const block of source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(block[1]);
console.log('PASS: linear/radial, bounds, Theme palette variables, Preview/OBS and fixed/follow Presentation; renderer syntax.');
