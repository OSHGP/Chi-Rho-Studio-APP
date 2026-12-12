"""Rank widest hymn lines independently of the height-limiting section."""
import os
from pathlib import Path
import tempfile
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.card_sizing import library_card_sizing_sample, card_sizing_basis, card_sizing_basis_matches
app = QApplication.instance() or QApplication([])

class HymnWidthLineTests(unittest.TestCase):
    def test_widest_line_is_not_lost_to_a_taller_section(self):
        with tempfile.TemporaryDirectory() as directory:
            db = HymnDatabase(Path(directory) / 'hymns.sqlite')
            db.save({'title': 'Tall', 'sections': [{'label': 'Verse', 'text': 'Short line\n' * 24}]})
            wide = 'Faithful through darkest night; Word of the Father, lead us on.'
            db.save({'title': 'Wide', 'sections': [{'label': 'Chorus', 'text': wide}]})
            style = {'card_size': 'auto_width', 'card_height': 78, 'font_size': 50, 'line_spacing': 132}
            sample = library_card_sizing_sample([db], 'hymn', style, {'font_family': 'Serif'})
            self.assertEqual(sample['longest_line'], wide)
            self.assertIn('Short line', sample['text'])
            height_sample = library_card_sizing_sample([db], 'hymn', dict(style, card_size='auto_height'), {})
            self.assertNotIn('longest_line', height_sample)

    def test_recalculation_version_changes_only_hymn_width(self):
        width = {'card_size': 'auto_width', 'card_height': 78}
        hymn_basis = card_sizing_basis([], 'hymn', width, {})
        self.assertFalse(card_sizing_basis_matches(hymn_basis.replace('content-hymn-width-v2', 'content-width-v1'), hymn_basis))
        self.assertIn('content-width-v1', card_sizing_basis([], 'bible', width, {}))
        self.assertIn('content-layout-v3', card_sizing_basis([], 'hymn', dict(width, card_size='auto_height'), {}))

if __name__ == '__main__':
    unittest.main()
