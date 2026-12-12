'use strict';
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const html = fs.readFileSync(require('path').join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const source = html.slice(html.indexOf('let settingsCaptureRequest = null;'), html.indexOf('let settingsDurationRequest = null;'));
assert(source.includes('function requestSettingsCapture'));
function renderer(role = 'settings-preview', thumbnail = false) {
  const messages = [], posts = [], listeners = {}, loads = [];
  const frame = {postMessage: message => messages.push(message)};
  const ctx = {role, queueThumbnailMode: thumbnail, settingsPreviewToken: 'private-token',
    currentState: {revision: 3}, mediaHtml: {src: '/map/index.html', contentWindow: frame,
      addEventListener: (name, callback) => {if (name === 'load') loads.push(callback);}},
    window: {addEventListener: (name, callback) => {listeners[name] = callback;}},
    resolvedMediaKind: state => state.media_kind, TextEncoder,
    fetch: (url, options) => {posts.push({url, body: JSON.parse(options.body)});return Promise.resolve({ok: true});}};
  vm.createContext(ctx);vm.runInContext(source, ctx);
  const state = {revision: 3, media_kind: 'html', settings_preview_capture: {stops: {}},
    settings_preview_capture_request: {request: 'nonce', revision: 3, control: 'stops', fields: ['view']}};
  const reply = overrides => listeners.message({source: frame, data: {type: 'chi-rho-preview-capture-result',
    request: 'nonce', control: 'stops', values: {view: '640,360,2'}}, ...overrides});
  return {ctx, state, messages, posts, reply, loads};
}
const cases = {
  'one request per nonce, no token sent to package'() {
    const r = renderer();r.ctx.requestSettingsCapture(r.state);r.ctx.requestSettingsCapture(r.state);
    assert.equal(r.messages.length, 1);assert(!JSON.stringify(r.messages).includes('private-token'));
    r.reply();assert.equal(r.posts.length, 1);assert.equal(r.posts[0].body.token, 'private-token');
  },
  'only authoring channel permits capture'() {
    for (const [role, thumb] of [['output', false], ['preview', false], ['settings-preview', true]]) {
      const r = renderer(role, thumb);r.ctx.requestSettingsCapture(r.state);r.reply();assert.equal(r.messages.length, 0);assert.equal(r.posts.length, 0);
    }
  },
  'wrong frame nonce control and non-object results are ignored'() {
    const r = renderer();r.ctx.requestSettingsCapture(r.state);
    r.reply({source: {}});
    for (const data of [{type: 'other'}, {type: 'chi-rho-preview-capture-result', request: 'stale', control: 'stops', values: {}},
      {type: 'chi-rho-preview-capture-result', request: 'nonce', control: 'other', values: {}},
      {type: 'chi-rho-preview-capture-result', request: 'nonce', control: 'stops', values: []}]) r.reply({data});
    assert.equal(r.posts.length, 0);
  },
  'revision source load cancellation and size guard reject stale replies'() {
    for (const action of ['revision', 'source', 'load', 'cancel', 'size']) {
      const r = renderer();r.ctx.requestSettingsCapture(r.state);
      if (action === 'revision') r.ctx.currentState.revision++;
      if (action === 'source') r.ctx.mediaHtml.src = '/other.html';
      if (action === 'load') {r.loads[0]();r.ctx.requestSettingsCapture(r.state);assert.equal(r.messages.length, 1);}
      if (action === 'cancel') r.ctx.requestSettingsCapture({...r.state, settings_preview_capture_request: null});
      r.reply(action === 'size' ? {data: {type: 'chi-rho-preview-capture-result', request: 'nonce', control: 'stops', values: {view: 'x'.repeat(17000)}}} : {});
      assert.equal(r.posts.length, 0, action);
    }
  }
};
for (const [name, test] of Object.entries(cases)) {test();console.log('PASS ' + name);}
