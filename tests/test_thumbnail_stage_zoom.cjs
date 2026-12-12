const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const setup = source.slice(source.indexOf('const params = new URLSearchParams'), source.indexOf('function presentationVisualRole'));
const fitStage = source.match(/function fitStage\(\) \{[\s\S]*?\n\}/)[0];

function fit(search, {width = 1280, height = 720, supportsZoom = true} = {}) {
  const attributes = new Map();
  const properties = new Map();
  const style = {
    setProperty: (name, value) => properties.set(name, value),
    removeProperty: name => properties.delete(name),
  };
  const stage = {offsetWidth: 1920, offsetHeight: 1080};
  vm.runInNewContext(setup + fitStage + '\nfitStage();', {
    URLSearchParams, location: {search}, CSS: {supports: () => supportsZoom},
    window: {innerWidth: width, innerHeight: height}, stage,
    scaler: {
      style,
      toggleAttribute: (name, enabled) => enabled ? attributes.set(name, '') : attributes.delete(name),
    },
  });
  assert.deepEqual(stage, {offsetWidth: 1920, offsetHeight: 1080});
  return {style, attributes, properties};
}

const capture = '?role=settings-preview&queue_thumbnail=1&native_video=1';
for (const [width, height] of [[1280, 720], [960, 720], [1920, 1080]]) {
  const {style} = fit(capture, {width, height});
  assert.equal(style.transform, 'none');
  assert.equal(style.zoom, String(Math.min(width / 1920, height / 1080)));
  assert.equal(style.inset, '0');
  assert.equal(style.margin, 'auto');
}

// These jobs share a URL and require no Card ID, capture payload or authored CSS.
const details = fit('?role=settings-preview');
assert.equal(details.style.zoom, undefined);
assert.equal(details.style.transform, `scale(${2 / 3})`);
assert(details.attributes.has('data-crs-card-details-backdrop-scaled'));
assert.equal(details.properties.get('--crs-output-backdrop-scale'), String(2 / 3));

const legacyCapture = fit(capture, {supportsZoom: false});
assert.equal(legacyCapture.style.zoom, undefined);
assert.equal(legacyCapture.style.transform, `scale(${2 / 3})`);
assert(!legacyCapture.attributes.has('data-crs-card-details-backdrop-scaled'));

for (const role of ['preview', 'presentation']) {
  const native = fit(`?role=${role}&native_video=1&native_stage_zoom=1`);
  assert.equal(native.style.zoom, String(2 / 3));
  assert.equal(native.style.transform, 'none');
  const ordinary = fit(`?role=${role}&native_video=1`);
  assert.equal(ordinary.style.zoom, undefined);
  assert.equal(ordinary.style.transform, `translate(-50%, -50%) scale(${2 / 3})`);
}
const embeddedOutput = fit('?role=output&embedded=1&queue_thumbnail=1');
assert.equal(embeddedOutput.style.zoom, undefined);
assert.equal(embeddedOutput.style.transform, `translate(-50%, -50%) scale(${2 / 3})`);

console.log('PASS: shared stage zoom for browser thumbnails; Card Details and live scaling paths preserved');
