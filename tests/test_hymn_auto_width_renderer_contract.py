"""Execute renderer width fitting with controlled DOM geometry in Node."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'templates/standard_renderer/index.html').read_text(encoding='utf-8')

def function(name):
    start = SOURCE.index('function ' + name + '(')
    opening = SOURCE.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        if SOURCE[end] == '{': depth += 1
        elif SOURCE[end] == '}': depth -= 1
        end += 1
    return SOURCE[start:end]

class HymnWidthRendererTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is required for renderer execution')
    def test_original_lines_height_constraint_maximum_and_manual_width(self):
        production = '\n'.join(function(name) for name in (
            'configuredTextFitValues', 'measureLibraryHymnLineWidth', 'fitAutomaticCardWidth'))
        script = r'''
const assert = require('node:assert/strict');
let width = 100, feedback;
const role = 'settings-preview';
const stage = {offsetWidth: 1920, style: {setProperty: (key, value) => width = parseFloat(value)}};
const content = {get clientWidth() { return width * 10; }, appendChild: () => {}};
const viewport = {clientHeight: 400};
const document = {createElement: () => ({style: {}, textContent: '',
  get scrollWidth() {return this.textContent.length * 10;}, remove() {}})};
const resolvedCardGeometry = state => ({size: 'auto_width', width: state.card_width || 40,
  fillEdge: Boolean(state.card_fill_edge), position: state.card_position || 'center'});
const automaticCardHeightKey = state => JSON.stringify(state);
const autoCardHeightCache = new Map();
const publishSettingsCardSizeFeedback = (state, overflow, height, value) => feedback = {overflow, value};
const measureLibraryCardReference = state => width >= (state.requiredHeightWidth || 20) ? 300 : 500;
'''
        script += production + r'''
const hymn = {content_type: 'hymn', card_auto_height_sample: {text: 'short', longest_line: 'x'.repeat(60)}};
fitAutomaticCardWidth(hymn);
assert.equal(width, 61); // Two-pixel tolerance prevents boundary wrapping.
assert.equal(feedback.overflow, false);
fitAutomaticCardWidth({...hymn, requiredHeightWidth: 80});
assert.equal(width, 80); // Height still constrains the result independently.
fitAutomaticCardWidth({...hymn, card_auto_height_sample: {text: 'x'.repeat(120), longest_line: 'x'.repeat(120)}});
assert.equal(width, 100); // Oversized lines wrap only at maximum width.
fitAutomaticCardWidth({...hymn, card_auto_height_manual: true, card_width: 33});
assert.equal(width, 33); // Saved results are not silently recalculated.
fitAutomaticCardWidth({...hymn, content_type: 'bible'});
assert.equal(width, 20); // Bible retains narrowest-height-fit behavior.
fitAutomaticCardWidth({...hymn, card_fill_edge: true, card_position: 'top'});
assert.equal(width, 100);
'''
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

if __name__ == '__main__':
    unittest.main()
