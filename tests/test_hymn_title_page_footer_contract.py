"""Run the renderer's footer logic in Node without launching CEF."""
from pathlib import Path
import shutil
import subprocess
import unittest

SOURCE = (Path(__file__).resolve().parents[1] / 'templates/standard_renderer/index.html').read_text(encoding='utf-8')
FOOTER = SOURCE[SOURCE.index('function hymnFooterText('):SOURCE.index('\nlet outputTransitionLayoutSnapFrameOne')]
FOCUS = SOURCE[SOURCE.index('function applyContinuousFocusState('):]
# Execute the real focus-update prefix before typography/layout work.
FOCUS = FOCUS[:FOCUS.index('\n  clearContinuousFocusStyles();')] + '\n}\n'


@unittest.skipUnless(shutil.which('node'), 'Node is required for renderer checks')
class HymnTitlePageFooterContract(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(['node', '-e', FOOTER + '\n' + FOCUS + '''
const assert = require('node:assert/strict');
const referenceNode = {textContent: 'old footer'};
function activeContinuousBibleFooterReference() { return null; }
const titlePage = {hymn_title_page: true};
const lyrics = {verse_label: 'Verse 1', text: 'Lyrics'};
const state = {content_type: 'hymn', hymn_title: 'At the Cross',
  hymn_number_label: 'Hymn 139', verses: [titlePage, lyrics], active_verse_index: 0};
''' + checks], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_title_page_hidden_for_all_title_modes_and_scroll_modes(self):
        self.run_js('''
for (const mode of ['title', 'number', 'title_and_number']) {
  state.hymn_title_page_mode = mode;
  for (const scroll of ['continuous', 'verse_by_verse']) {
    state.scroll_mode = scroll;
    assert.equal(hymnFooterText(state, scroll === 'continuous' ? null : titlePage), '');
  }
}
''')

    def test_lyrics_retain_mode_specific_footer(self):
        self.run_js('''
state.active_verse_index = 1;
assert.equal(hymnFooterText(state, null), 'At the Cross · Hymn 139');
assert.equal(hymnFooterText(state, lyrics), 'At the Cross · Verse 1 · Hymn 139');
state.verses = [];
assert.equal(hymnFooterText(state, null), 'At the Cross · Hymn 139');
''')

    def test_continuous_navigation_hides_restores_and_hides_footer(self):
        self.run_js('''
state.scroll_mode = 'continuous';
applyContinuousFocusState(state);
assert.equal(referenceNode.textContent, '');
state.active_verse_index = 1;
applyContinuousFocusState(state);
assert.equal(referenceNode.textContent, 'At the Cross · Hymn 139');
state.active_verse_index = 0;
applyContinuousFocusState(state);
assert.equal(referenceNode.textContent, '');
''')


if __name__ == '__main__':
    unittest.main()
