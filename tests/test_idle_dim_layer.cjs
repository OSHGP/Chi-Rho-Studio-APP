// Exercise the production component-state logic without starting Qt or CEF.
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const assert = require('node:assert/strict');
const root = process.argv[2] || process.cwd();
const html = fs.readFileSync(path.join(root, 'templates/standard_renderer/index.html'), 'utf8');
for (const match of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
  if (match[1].trim()) new vm.Script(match[1]);
}
function production(name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `Missing production function ${name}`);
  const end = html.indexOf('\n}', start);
  assert.ok(end >= 0);
  return html.slice(start, end + 2);
}
const classes = new Set();
const properties = new Map();
const context = vm.createContext({
  stage: {
    classList: {toggle(name, enabled) { enabled ? classes.add(name) : classes.delete(name); }},
    style: {setProperty(name, value) {properties.set(name, value);}},
    dataset: {}, offsetWidth: 1920, offsetHeight: 1080,
  },
  sceneBackgroundImage: null, sceneCardImage: null,
  loadComponentAssets() {}, embeddedOutput: false, role: 'preview', queueThumbnailMode: false,
  quietGradient: {syncTimeline() {}, update() {}},
  themeColors: {primary:'#224466', secondary:'#335577', accent:'#99bbdd'},
});
for (const name of ['singleColorBackground', 'twoColorGradientBackground', 'applySceneComponents']) {
  vm.runInContext(production(name), context);
}
const apply = vm.runInContext('applySceneComponents', context);
const live = {
  idle: false, card_id:'none', background_id:'gradient', background_auto_dim:true,
  background_dim_strength:80, background_capabilities:{automatic_dimming:true},
};
let cases = 0;
for (const role of ['preview','output','presentation','settings-preview']) {
  context.role = role;
  // A live scene with dimming enabled must resume unchanged after leaving Idle.
  apply(live);
  assert.ok(classes.has('background-auto-dim'), `${role}: live scene should dim`);
  for (const layout of ['chi_rho_studio','logo_with_text','centered_logo','fullscreen_logo']) {
    apply({...live, idle:true, idle_layout:layout});
    assert.ok(!classes.has('background-auto-dim'), `${role}/${layout}: Idle must not inherit dimming`);
    apply(live);
    assert.ok(classes.has('background-auto-dim'), `${role}/${layout}: live dimming must return`);
    cases++;
  }
  for (const state of [
    {...live, background_auto_dim:false},
    {...live, background_capabilities:{automatic_dimming:false}},
    {...live, card_id:'plain_panel'},
  ]) {
    apply(state);
    assert.ok(!classes.has('background-auto-dim'), `${role}: existing dimming exclusions remain`);
    cases++;
  }
}
// Idle must also hide an already-visible dim layer immediately, without its
// ordinary 180 ms opacity transition leaving a dark flash on entry.
const style = html.match(/<style>([\s\S]*?)<\/style>/i)[1];
const rules = [...style.matchAll(/([^{}]+)\{([^{}]*)\}/g)];
const hidden = rules.some(([, selectors, declarations]) =>
  selectors.split(',').some(s => s.trim() === '#stage.idle .background-dim-layer')
  && /display\s*:\s*none\s*!important\s*;/.test(declarations));
assert.ok(hidden, 'Idle must immediately hide the background dim layer for every role');
console.log(`PASS: ${cases} Idle/live dimming cases across four roles; renderer syntax; immediate Idle layer hiding.`);
