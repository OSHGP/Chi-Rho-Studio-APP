"""Run with QT_QPA_PLATFORM=offscreen python tests/test_queue_bible_repair_contract.py."""
import ast
from contextlib import closing
import copy
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from chi_rho_studio import queue_bible_health as health
from chi_rho_studio.bible_selection import explicit_chapter_reference, selector_notation, verse_choice
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.reference_parser import saved_verse_selection
from chi_rho_studio.service_plans import (
    GUEST_PARALLEL_BIBLE_BINDING, GUEST_PRIMARY_BIBLE_BINDING,
    ORIGINAL_BIBLE_SOURCE, PACKAGED_BIBLE_UNAVAILABLE, PACKAGED_PARALLEL_BIBLE_UNAVAILABLE,
)

ROOT = Path(__file__).resolve().parents[1]

def load_methods(namespace):
    tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
    main = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'MainWindow')
    names = {'_set_bible_repair_field', '_set_bible_repair_combo', '_clear_bible_queue_repair',
             '_populate_bible_repair_passage', '_refresh_bible_repair_fields', '_load_bible_queue_item_into_editor',
             '_bible_queue_repair_message', '_bible_queue_issues', '_refresh_bible_queue_health_cache',
             '_has_guest_bible_context',
             '_set_combo_data', '_translation_changed', '_sync_reference_from_selectors', '_start_changed',
             '_source_selector_value'}
    nodes = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(nodes) == len(names)
    namespace.update(bible_passage_issues=health.bible_passage_issues,
                     ORIGINAL_BIBLE_SOURCE=ORIGINAL_BIBLE_SOURCE,
                     GUEST_PRIMARY_BIBLE_BINDING=GUEST_PRIMARY_BIBLE_BINDING,
                     GUEST_PARALLEL_BIBLE_BINDING=GUEST_PARALLEL_BIBLE_BINDING,
                     PACKAGED_BIBLE_UNAVAILABLE=PACKAGED_BIBLE_UNAVAILABLE,
                     PACKAGED_PARALLEL_BIBLE_UNAVAILABLE=PACKAGED_PARALLEL_BIBLE_UNAVAILABLE,
                     saved_verse_selection=saved_verse_selection,
                     selector_notation=selector_notation, verse_choice=verse_choice,
                     explicit_chapter_reference=explicit_chapter_reference)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / 'chi_rho_studio/main_window.py'), 'exec'), namespace)
    return type('EditorHarness', (), {name: namespace[name] for name in names})


class Fixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = BibleDatabase(Path(self.directory.name) / 'bible.sqlite')
        for abbreviation, name, chapters in (
            ("NEW", "John", ((3, 21), (4, 7))),
            ("RU", "Иоанн", ((3, 21),)),
        ):
            self.database.replace_translation({"abbreviation": abbreviation}, [
                ("JHN", name, 1, chapter, verse, str(verse), "Fixture", 0)
                for chapter, count in chapters for verse in range(1, count + 1)
            ])
        self.item = {'type': 'bible', 'translation': 'OLD', 'book_code': 'JHN', 'book_name': 'John',
                     'chapter': 3, 'chapter_end': 3, 'verse_start': 16, 'verse_end': 18,
                     'reference': 'John 3:16-18', 'verses': [{'chapter': 3, 'verse': n, 'text': f'Saved {n}'} for n in range(16, 19)],
                     'opening_passage': True, 'opening_passage_resume_last_verse': False}


class HealthTests(Fixture):
    def test_valid_passage_does_not_mutate_cached_text(self):
        before = copy.deepcopy(self.item)
        self.assertEqual(health.bible_passage_issues(self.item, self.database, 1), {})
        self.assertEqual(self.item, before)
    def test_removed_translation(self):
        self.assertEqual(health.bible_passage_issues(self.item, None, None), {'translation': 'OLD'})
    def test_missing_book(self):
        self.item['book_code'] = 'EST'
        self.assertEqual(health.bible_passage_issues(self.item, self.database, 2), {'book_code': 'EST'})
    def test_missing_first_chapter(self):
        self.item['chapter'] = 2
        self.assertIn('chapter', health.bible_passage_issues(self.item, self.database, 1))
    def test_missing_end_chapter(self):
        self.item['chapter_end'] = 5
        self.assertIn('chapter_end', health.bible_passage_issues(self.item, self.database, 1))
    def test_missing_end_verse(self):
        self.item['verse_end'] = 30
        self.assertIn('verse_end', health.bible_passage_issues(self.item, self.database, 1))
    def test_missing_interior_cached_verse(self):
        with closing(self.database.connect()) as connection, connection:
            connection.execute('DELETE FROM verses WHERE translation_id = 1 AND chapter = 3 AND verse = 17')
        self.assertEqual(health.bible_passage_issues(self.item, self.database, 1), {'reference': 'John 3:16-18'})
    def test_cross_chapter_range(self):
        self.item.update(chapter_end=4, verse_end=3)
        self.item['verses'] += [{'chapter': 4, 'verse': n} for n in range(1, 4)]
        self.assertEqual(health.bible_passage_issues(self.item, self.database, 1), {})
        self.assertIn('chapter_end', health.bible_passage_issues(self.item, self.database, 2))
    def test_reinstallation_clears_health_issue(self):
        self.assertTrue(health.bible_passage_issues(self.item, None, None))
        self.assertFalse(health.bible_passage_issues(self.item, self.database, 1))


@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'Qt repair checks require the CRS venv')
class EditorTests(Fixture):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QLabel, QCheckBox
        cls.app = QApplication.instance() or QApplication([])
        cls.Combo, cls.Line, cls.Label, cls.Check = QComboBox, QLineEdit, QLabel, QCheckBox
        cls.Harness = load_methods({'Qt': Qt, 'QComboBox': QComboBox})
    def setUp(self):
        super().setUp()
        e = self.editor = self.Harness()
        self.available = {'NEW': ('host', 1), 'RU': ('host', 2)}
        e.i18n = SimpleNamespace(tr=lambda key, fallback=None, **values: (fallback or key).format(**values))
        e.db, e.guest_bible_db = self.database, None
        e._is_guest_plan = lambda: False
        e._updating_selectors = e._syncing_passage_controls = False
        e._bible_queue_repair_item = None
        for name in ('translation_combo', 'book_combo', 'chapter_combo', 'start_combo', 'end_chapter_combo', 'end_combo',
                     'parallel_translation_combo', 'display_mode_combo', 'parallel_layout_combo'):
            setattr(e, name, self.Combo())
        for combo in (e.translation_combo, e.parallel_translation_combo):
            for abbreviation, key in self.available.items():
                combo.addItem(abbreviation, key)
        for mode in ('single', 'parallel', 'original'):
            e.display_mode_combo.addItem(mode, mode)
        for layout in ('stacked', 'side_by_side'):
            e.parallel_layout_combo.addItem(layout, layout)
        e.display_mode = 'single'
        e.reference_search, e.bible_queue_repair_notice = self.Line(), self.Label()
        e.opening_passage_check, e.opening_passage_resume_check = self.Check(), self.Check()
        e.selection_tabs = SimpleNamespace(setCurrentIndex=lambda value: None)
        e._translation_key_for_item = lambda item: self.available.get(item.get('translation'))
        e._parallel_key_for_item = lambda item, source: self.available.get(source)
        e._bible_database_for_source = lambda source: self.database
        e._original_text_source_for_book = lambda book: 'SOURCE'
        e._current_bible_key = lambda: e.translation_combo.currentData()
        e._current_bible_selection = lambda: None if e._current_bible_key() is None else ('host', self.database, e._current_bible_key()[1], 'NEW')
        e._refresh_book_completer = lambda: None
        e._refresh_front_scene_image_controls = lambda *args, **kwargs: None
        e._refresh_display_mode_controls = lambda: None
        e._save_session = lambda: None
        e.translation_combo.currentIndexChanged.connect(e._translation_changed)
        for combo in (e.translation_combo, e.book_combo, e.chapter_combo, e.start_combo, e.end_chapter_combo, e.end_combo):
            combo.currentIndexChanged.connect(e._refresh_bible_repair_fields)
    def test_missing_translation_keeps_reference_and_marks_fields(self):
        before = copy.deepcopy(self.item)
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.assertIsNone(self.editor.translation_combo.currentData())
        self.assertIn('OLD', self.editor.translation_combo.currentText())
        self.assertEqual(self.editor.reference_search.text(), 'John 3:16-18')
        self.assertTrue(self.editor.translation_combo.property('bible_repair_missing'))
        self.assertTrue(self.editor.book_combo.property('bible_repair_missing'))
        self.assertTrue(self.editor.opening_passage_check.isChecked())
        self.assertFalse(self.editor.bible_queue_repair_notice.isHidden())
        self.assertEqual(self.item, before)
    def test_whole_chapter_recall_without_original_bible_uses_snapshot(self):
        item = self.database.select_passage(1, 'JHN', '3')
        item['translation'] = 'OLD'
        before = copy.deepcopy(item)
        self.editor._load_bible_queue_item_into_editor(item)
        self.assertEqual(self.editor.reference_search.text(), 'John 3:1-21')
        self.assertIsNone(self.editor.translation_combo.currentData())
        self.assertEqual(item, before)

    def test_replacement_bible_restores_range_and_localized_book(self):
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.editor._set_combo_data(self.editor.translation_combo, ('host', 2))
        self.assertEqual(self.editor.book_combo.currentData(), 'JHN')
        self.assertEqual(self.editor.start_combo.currentData(), 16)
        self.assertEqual(self.editor.end_combo.currentData(), 18)
        self.assertEqual(self.editor.reference_search.text(), 'Иоанн 3:16-18')
        self.assertFalse(self.editor.translation_combo.property('bible_repair_missing'))
        self.assertFalse(self.editor.book_combo.property('bible_repair_missing'))
        self.assertFalse(self.editor.bible_queue_repair_notice.isHidden())
        self.assertEqual(self.item['translation'], 'OLD')
    def test_missing_book_in_available_bible_does_not_choose_another(self):
        self.item.update(translation='NEW', book_code='EST', book_name='Esther', reference='Esther 3:16-18')
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.assertEqual(self.editor.translation_combo.currentData(), ('host', 1))
        self.assertIsNone(self.editor.book_combo.currentData())
        self.assertIn('Esther', self.editor.book_combo.currentText())
        self.assertFalse(self.editor.translation_combo.property('bible_repair_missing'))
        self.assertTrue(self.editor.book_combo.property('bible_repair_missing'))
    def test_missing_verse_preserves_available_fields(self):
        self.item.update(translation='NEW', verse_end=30)
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.assertEqual(self.editor.chapter_combo.currentData(), 3)
        self.assertEqual(self.editor.start_combo.currentData(), 16)
        self.assertIsNone(self.editor.end_combo.currentData())
        self.assertIn('30', self.editor.end_combo.currentText())
    def test_start_change_does_not_silently_replace_missing_end(self):
        self.item.update(translation='NEW', verse_end=30)
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.editor._start_changed()
        self.assertIsNone(self.editor.end_combo.currentData())
        self.assertIn('30', self.editor.end_combo.currentText())
    def test_missing_parallel_bible_is_not_silently_substituted(self):
        self.item.update(translation='NEW', display_mode='parallel', parallel_source='ABSENT')
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.assertIsNone(self.editor.parallel_translation_combo.currentData())
        self.assertTrue(self.editor.parallel_translation_combo.property('bible_repair_missing'))
        self.assertIn('parallel_source', self.editor._bible_queue_issues(self.item))
    def test_updated_item_clears_notice_and_restores_styles(self):
        self.editor.translation_combo.setStyleSheet('QComboBox { padding: 3px; }')
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.editor._clear_bible_queue_repair()
        updated = {**self.item, 'translation': 'NEW'}
        self.editor._load_bible_queue_item_into_editor(updated)
        self.assertTrue(self.editor.bible_queue_repair_notice.isHidden())
        self.assertFalse(self.editor.translation_combo.property('bible_repair_missing'))
        self.assertEqual(self.editor.translation_combo.styleSheet(), 'QComboBox { padding: 3px; }')
    def test_interior_gap_is_marked_in_reference_box(self):
        self.item['translation'] = 'NEW'
        with closing(self.database.connect()) as connection, connection:
            connection.execute('DELETE FROM verses WHERE translation_id=1 AND chapter=3 AND verse=17')
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.assertTrue(self.editor.reference_search.property('bible_repair_missing'))
    def test_guest_bible_resolution_keeps_source_key(self):
        self.available['GUEST'] = ('guest', 1)
        self.editor.translation_combo.addItem('GUEST', ('guest', 1))
        self.item.update(translation='GUEST', _bible_source='guest')
        self.editor._load_bible_queue_item_into_editor(self.item)
        self.assertEqual(self.editor.translation_combo.currentData(), ('guest', 1))
        self.assertTrue(self.editor.bible_queue_repair_notice.isHidden())


if __name__ == '__main__':
    unittest.main()
