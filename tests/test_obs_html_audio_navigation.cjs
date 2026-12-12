/* Exercise the production OBS audio handoff with asynchronous iframe loads. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'templates/standard_renderer/index.html'), 'utf8');
const start = html.indexOf('function syncOutputHtmlAudio(state) {');
const end = html.indexOf('\nif (externalOutputHtml && mediaHtml)', start);
assert(start >= 0 && end > start);
const source = html.slice(start, end);
function fixture(initialSrc) {
  let attr = initialSrc;
  const pending = [], navigations = [];
  const frame = {dataset: {source: ''}, getAttribute: () => attr};
  Object.defineProperty(frame, 'src', {
    get: () => attr,
    set: value => {attr = value; navigations.push(value); pending.push(value);}
  });
  const box = {externalOutputHtml: true, mediaHtml: frame,
    embeddedRendererActive: true, outputHtmlAudioDebug: false,
    outputHtmlAudioReport: null, currentState: null,
    resolvedMediaKind: s => s.media_kind,
    applyOutputHtmlAudioPolicy: () => {}};
  vm.createContext(box);
  vm.runInContext(source, box);
  const sync = () => box.syncOutputHtmlAudio(box.currentState);
  const drain = () => {
    let count = 0;
    while (pending.length) {
      pending.shift();
      assert(++count < 12, 'iframe load handler repeatedly navigates to about:blank');
      sync();
    }
  };
  return {box, frame, navigations, drain,
    take: state => {box.currentState = state; sync();}};
}
const blank = {transparent_blank: true};
const video = {content_type: 'announcement', media_kind: 'video'};
const item = rev => ({content_type: 'announcement', media_kind: 'html',
  html_audio_allowed: true, html_url: '/user-assets/item/index.html', content_revision: rev});
for (const initial of [null, 'about:blank']) {
  const f = fixture(initial);
  f.take(blank); f.drain();
  assert.equal(f.navigations.length, 0, 'already empty iframe should stay empty');
  f.take(item(1)); f.drain();
  assert.equal(f.navigations.length, 1);
  f.take(blank); f.drain();
  assert.equal(f.navigations.length, 2, 'one retirement, no blank reload loop');
  f.take(blank); f.drain();
  assert.equal(f.navigations.length, 2);
  f.take(item(2)); f.drain();
  assert.equal(f.navigations.length, 3);
}
for (const away of [blank, video]) {
  const f = fixture('about:blank');
  f.take(item(1)); f.drain();
  // Return before the pending blank load notification is delivered.
  f.take(away); f.take(item(2)); f.drain();
  assert.equal(f.navigations.length, 3);
  assert.equal(f.frame.dataset.source, '/user-assets/item/index.html');
  assert.equal(f.frame.src, '/obs-html-audio/item/index.html?r=2');
  f.box.embeddedRendererActive = false;
  f.take(item(2)); f.drain();
  assert.equal(f.frame.src, 'about:blank');
  assert.equal(f.navigations.length, 4);
  f.box.embeddedRendererActive = true;
  f.take(item(2)); f.drain();
  assert.equal(f.navigations.length, 5);
}
console.log('PASS: no blank reload loop, one retirement, rapid Blank/Video returns and active-layer handoff.');
