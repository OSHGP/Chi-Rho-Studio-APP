const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = process.argv[2] || process.cwd();
const renderer = fs.readFileSync(path.join(root, 'templates/standard_renderer/index.html'), 'utf8');
const scripts = [...renderer.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
  .map(match => match[1]).filter(script => script.trim());
assert.ok(scripts.length, 'renderer scripts must still exist');
for (const script of scripts) new vm.Script(script);
assert.match(renderer, /function render\(state, options = \{\}\)/);
assert.doesNotMatch(renderer, /previewBadge|preview-badge|preview_badge|LIVE OUTPUT PREVIEW/);
console.log('Output Preview badge absent; renderer scripts remain valid.');
