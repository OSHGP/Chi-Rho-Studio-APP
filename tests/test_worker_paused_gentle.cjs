const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const appearance = html.slice(html.indexOf('function workerDrawingAppearance()'), html.indexOf('function syncWorkerBackground('));
const start = html.indexOf('  const capabilities = state.background_capabilities || {};', html.indexOf('frozenPhase: state.background_gradient_phase'));
const end = html.indexOf('  stage.classList.toggle(\n', start);
assert(start > 0 && end > start);
// Exercise production state application and the outgoing worker drawing inputs.
const setup = html.slice(start, end);
const classes = new Set();
const properties = new Map();
const stage = {dataset: {}, style: {setProperty: (k,v) => properties.set(k,v)},
  classList: {toggle(k,v) {v ? classes.add(k) : classes.delete(k);}, contains: k => classes.has(k)}};
const context = vm.createContext({stage, document:{hidden:false}, embeddedOutput:false,
  cardImageSource:null, cardId:"none", singleColorBackground:()=>"#000000", backgroundHost:{parentElement:{}}, getComputedStyle: () => ({display:'block',opacity:'1',
    getPropertyValue:k => properties.get(k) || ''})});
vm.runInContext(appearance, context);
function sample(animate, gentle, intensity, supported=true) {
  context.state = {background_animate:animate, background_reduced_motion:gentle,
    background_intensity:intensity, background_capabilities:{reduced_motion:supported}};
  vm.runInContext('{'+setup+'}', context);
  return vm.runInContext('workerDrawingAppearance()', context);
}
for (const gentle of [false,true]) {
  for (const intensity of [0,45,100]) {
    const running=sample(true,gentle,intensity);
    const paused=sample(false,gentle,intensity);
    assert.equal(running.animate,true);
    assert.equal(paused.animate,false);
    assert.equal(paused.gentle,gentle);
    assert.equal(paused.intensity,running.intensity);
    assert.equal(paused.intensity,intensity/100);
    assert.equal(sample(true,gentle,intensity).gentle,gentle);
  }
}
assert.equal(sample(false,true,45,false).gentle,false);
console.log('PASS: pause/resume preserves Gentle Motion; Intensity 0/45/100 and unsupported capability.');
