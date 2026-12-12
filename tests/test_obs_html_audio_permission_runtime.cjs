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
// Permission/visibility gates must retire a previously playing HTML document.
for (const denied of [
  {...item(1), html_audio_allowed:false},
  {...item(1), idle:true},
  {...item(1), transparent_blank:true},
]) {
  const f=fixture('about:blank'); f.take(item(1)); f.drain();
  f.take(denied); f.drain();
  assert.equal(f.frame.src,'about:blank');
  assert.equal(f.navigations.length,2);
}
const debug=fixture('about:blank'); debug.box.outputHtmlAudioDebug=true;
debug.take(item(1)); debug.drain();
assert.equal(debug.frame.src,'/obs-html-audio/item/index.html?r=1&html_audio_debug=1');
console.log('PASS: denied permission, Idle and Blank retire HTML audio; optional diagnostics preserves revision URL.');
