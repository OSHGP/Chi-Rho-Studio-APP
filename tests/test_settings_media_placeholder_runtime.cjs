const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const renderer = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const context = {role: 'settings-preview', queueThumbnailMode: false};
vm.createContext(context);
for (const name of ['resolvedMediaKind', 'settingsMediaPlaceholderLabel']) {
  const source = renderer.match(new RegExp(`function ${name}\\([^]*?\\n\\}`));
  assert.ok(source, `Missing function ${name}`);
  vm.runInContext(source[0], context);
}
const sample = {content_type: 'announcement', media_kind: 'image', settings_preview_media_label: 'Media Preview'};
for (const video_mode of ['fullscreen', 'framed']) {
  assert.equal(context.settingsMediaPlaceholderLabel({...sample, video_mode}), 'Media Preview');
}
assert.equal(context.settingsMediaPlaceholderLabel({...sample, settings_preview_media_label: 'Просмотр медиа'}), 'Просмотр медиа');
for (const urlKey of ['image_url', 'media_url']) {
  assert.equal(context.settingsMediaPlaceholderLabel({...sample, [urlKey]: '/real-image.png'}), '');
}
for (const media_kind of ['video', 'html']) {
  assert.equal(context.settingsMediaPlaceholderLabel({...sample, media_kind}), '');
}
for (const content_type of ['bible', 'hymn', 'idle']) {
  assert.equal(context.settingsMediaPlaceholderLabel({...sample, content_type}), '');
}
for (const role of ['preview', 'presentation', 'output']) {
  context.role = role;
  assert.equal(context.settingsMediaPlaceholderLabel(sample), '');
}
context.role = 'settings-preview'; context.queueThumbnailMode = true;
assert.equal(context.settingsMediaPlaceholderLabel(sample), '');
assert.match(renderer, /settingsMediaPreview\.textContent = settingsMediaPlaceholderLabel\(state\)/);
const placeholderCss = renderer.match(/body\.settings-preview:not\(\.queue-thumbnail\)[^{]*\.settings-media-preview:not\(:empty\)\s*\{([^]*?)\}/);
assert.ok(placeholderCss);
assert.match(placeholderCss[1], /display: flex/);
assert.match(placeholderCss[1], /color: #fff/);
new vm.Script(renderer.match(/<script>([^]*?)<\/script>/)[1]);
console.log('Settings Media placeholder passed: fullscreen/framed, translated label, real media and output isolation.');
