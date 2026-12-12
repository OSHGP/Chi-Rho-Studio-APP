"""Exercise the actual passage-editor methods with offscreen Qt widgets."""
import ast
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit
from chi_rho_studio.bible_selection import selector_notation, verse_choice
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.reference_parser import parse_reference_progress

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
names = {'_chapter_changed', '_end_chapter_changed', '_start_changed', '_end_changed',
         '_sync_reference_from_selectors', '_quick_reference_text_changed', '_sync_detailed_selector', '_sync_passage_item_selectors'}
methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
namespace = {'parse_reference_progress': parse_reference_progress,
             'selector_notation': selector_notation, 'verse_choice': verse_choice}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='Editor', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])),
    '<CRS passage editor>', 'exec'), namespace)
Editor = namespace['Editor']


class SelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        db = BibleDatabase(Path(self.temp.name) / 'bible.sqlite')
        tid = db.replace_translation({'abbreviation': 'TEST', 'name': 'Test', 'language': 'English'},
            [('HEB', 'Hebrews', 58, chapter, verse, str(verse), 'Fixture', 0)
             for chapter, count in [(7, 28), (8, 13), (9, 28)] for verse in range(1, count + 1)])
        e = self.editor = Editor()
        e._updating_selectors = e._syncing_passage_controls = False
        e.book_combo, e.chapter_combo, e.start_combo, e.end_chapter_combo, e.end_combo = [QComboBox() for _ in range(5)]
        e.book_combo.addItem('Hebrews', 'HEB')
        for c in (7, 8, 9): e.chapter_combo.addItem(str(c), c)
        e.reference_search = QLineEdit()
        e._current_bible_selection = lambda: ('host', db, tid, 'TEST')
        e._available_books = lambda: ['Hebrews']
        e._select_book_name = lambda name: name == 'Hebrews'
        def select(combo, data):
            index = combo.findData(data)
            if index < 0: return False
            combo.setCurrentIndex(index)
            return True
        e._set_combo_data = select
        e.chapter_combo.currentIndexChanged.connect(e._chapter_changed)
        e.start_combo.currentIndexChanged.connect(e._start_changed)
        e.end_chapter_combo.currentIndexChanged.connect(e._end_chapter_changed)
        e.end_combo.currentIndexChanged.connect(e._end_changed)
        e.reference_search.textChanged.connect(e._quick_reference_text_changed)
        e._chapter_changed()

    def tearDown(self):
        self.temp.cleanup()

    def test_typed_cross_chapter_and_back_to_single_chapter(self):
        e = self.editor
        e.reference_search.setText('Hebrews 7:26-8:8')
        self.assertEqual((e.chapter_combo.currentData(), e.start_combo.currentData(),
                          e.end_chapter_combo.currentData(), e.end_combo.currentData()), (7, 26, 8, 8))
        self.assertEqual(e.reference_search.text(), 'Hebrews 7:26-8:8')
        e.reference_search.setText('Hebrews 7:26-8:')
        self.assertEqual(e.end_chapter_combo.currentData(), 8)
        e.reference_search.setText('Hebrews 7:26-28')
        self.assertEqual((e.end_chapter_combo.currentData(), e.end_combo.currentData()), (7, 28))

    def test_native_editing_and_queue_restore(self):
        e = self.editor
        e._sync_detailed_selector(7, 26, 8, 8)
        e._sync_reference_from_selectors()
        self.assertEqual(e.reference_search.text(), 'Hebrews 7:26-8:8')
        e.end_combo.setCurrentIndex(e.end_combo.findData(9))
        self.assertEqual(e.reference_search.text(), 'Hebrews 7:26-8:9')
        e.chapter_combo.setCurrentIndex(e.chapter_combo.findData(8))
        self.assertEqual(e.end_chapter_combo.currentData(), 8)
        self.assertEqual(e.start_combo.currentData(), 1)
        self.assertEqual(e.reference_search.text(), 'Hebrews 8:1')


if __name__ == '__main__': unittest.main()
