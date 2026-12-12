'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const header = fs.readFileSync(path.join(root, 'cef_custom_html_runtime/src/crs_view_state_js.h'), 'utf8');
const operation = header.match(/R"VIEWJS\(([\s\S]*?)\)VIEWJS"/)[1];
const execute = new Function('return (' + operation + ')')();
global.requestAnimationFrame = callback => setImmediate(callback);

(async () => {
  let value = {camera: {x: 10, y: 20}, zoom: 2}, restores = 0;
  const api = {version: 1, schema: 'camera-v1', capture: () => value,
    restore: v => { restores++; value = v; }};
  global.window = {ChiRhoViewState: api};
  let result = await execute({schema: 'camera-v1'}, false);
  assert.deepEqual(result, {ok: true, schema: 'camera-v1', view: value});
  result = await execute({schema: 'camera-v1', view: {zoom: 3}}, true);
  assert.deepEqual(result.view, {zoom: 3});
  assert.equal(restores, 1);
  assert.equal((await execute({schema: 'other', view: {}}, true)).ok, false);
  assert.equal(restores, 1);
  for (const bad of [null, [], {x: NaN}, {x: Infinity}, {x: 'a'.repeat(4097)},
                     {x: '\0'}, {constructor: {}}, {x: Array(600).fill(1)}]) {
    value = bad;
    assert.equal((await execute({schema: 'camera-v1'}, false)).ok, false);
  }
  const cycle = {}; cycle.x = cycle; value = cycle;
  assert.equal((await execute({schema: 'camera-v1'}, false)).ok, false);
  api.restore = () => { throw new Error('author restore failed'); };
  assert.equal((await execute({schema: 'camera-v1', view: {}}, true)).ok, false);
  global.window = {};
  assert.equal((await execute({schema: 'camera-v1'}, false)).ok, false);

  const native = fs.readFileSync(path.join(root, 'cef_custom_html_runtime/src/crs_cef_osr_helper.cpp'), 'utf8');
  const viewMethod = native.slice(native.indexOf('void ViewStateOnUI'), native.indexOf('void MediaStateOnUI'));
  for (const guard of ['!package_only_', 'packet_json.size() > 65536',
    'data->GetString("source") != frame->GetURL()',
    'data->GetInt("document") != operator_document_', 'kCrsViewStateOperation']) assert.ok(viewMethod.includes(guard));
  assert.ok(native.includes('view_generation_ != operator_document_'));
  assert.ok(native.includes('browser_->GetMainFrame()->GetURL() != view_url_'));
  const viewReply = native.slice(native.indexOf('if (message_id == view_message_'),
    native.indexOf('if (message_id == operator_message_'));
  assert.ok(viewReply.includes('const bool repaint = view_restore_ &&'));
  assert.ok(viewReply.includes('reply_value->GetBool("ok")'));
  const fence = viewReply.indexOf('envelope->SetString("after_frame", std::to_string(frame_buffer_.sequence()))');
  const acknowledgement = viewReply.indexOf('"[CEF OSR] VIEW_STATE "');
  const repaint = viewReply.indexOf('if (repaint) browser_->GetHost()->Invalidate(PET_VIEW)');
  assert.ok(fence >= 0 && acknowledgement > fence && repaint > acknowledgement);
  assert.ok(viewMethod.includes('view_restore_ = restore;'));

  if (process.argv[2]) {
    const listeners = {};
    const elements = {};
    const document = {getElementById(id) {
      return elements[id] ||= {disabled: false, attributes: {}, classList: {add(){}, remove(){}},
        addEventListener(){}, setAttribute(k, v) { this.attributes[k] = v; }};
    }};
    const window = {addEventListener(type, callback) { (listeners[type] ||= []).push(callback); }};
    window.parent = window;
    const context = vm.createContext({window, document, console, setTimeout, clearTimeout,
      TextEncoder, requestAnimationFrame: global.requestAnimationFrame});
    vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
    const published = {type: 'chi-rho-scene-state', schema: 'chi-rho-studio.scene-state', version: 1,
      controls: {start_view: '640,360,1', journey_name: 'Saved journey',
        stops: [{name: 'Temple', view: '800,400,3'}]}};
    listeners.message[0]({source: window, data: published});
    const initial = window.ChiRhoViewState.capture().view;
    window.ChiRhoOperatorControls.activate('stop-0');
    const moved = window.ChiRhoViewState.capture().view;
    assert.notEqual(moved, initial);
    window.ChiRhoViewState.restore({view: initial});
    assert.equal(window.ChiRhoViewState.capture().view, initial);
    window.ChiRhoViewState.restore({view: moved});
    assert.equal(window.ChiRhoViewState.capture().view, moved);
    assert.equal(published.controls.start_view, '640,360,1');
    assert.equal(published.controls.stops[0].view, '800,400,3');
    const inPage = vm.runInContext('(' + operation + ')', context);
    const packet = vm.runInContext('(' + JSON.stringify({schema: 'map-camera-v1', view: {view: initial}}) + ')', context);
    const response = await inPage(packet, true);
    assert.equal(response.ok, true);
    assert.equal(response.view.view, initial);
    assert.throws(() => window.ChiRhoViewState.restore({view: 'bad'}));
  }
  console.log('PASS: bounded native view operation and source/document guards' +
    (process.argv[2] ? ', plus supplied map capture/restore.' : '.'));
})().catch(error => { console.error(error); process.exitCode = 1; });
