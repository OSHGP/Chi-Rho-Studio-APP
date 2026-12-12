"""Exercise production Settings refresh/count methods with Qt and real libraries."""
import ast
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QSize, QCoreApplication, QEvent
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QTableWidget, QTableWidgetItem, QPushButton
from chi_rho_studio.hymn_database import HymnDatabase
ROOT = Path(__file__).resolve().parents[1]
NAMES = {'_refresh_settings_hymn_counts', '_refresh_settings_hymn_results',
         '_settings_hymn_table_item_changed', '_settings_hymn_visible_keys', '_checked_settings_hymn_keys'}
tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in NAMES]
ns = dict(Qt=Qt, QSize=QSize, QTableWidgetItem=QTableWidgetItem,
          QPushButton=QPushButton, HymnDatabase=HymnDatabase, _operator_icon=lambda _: QIcon())
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='Counts', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])), '<Settings hymns>', 'exec'), ns)

class CountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.f = f = ns['Counts']()
        f.host_hymn_database = HymnDatabase(Path(self.tmp.name) / 'host.sqlite')
        f.guest_hymn_database = None
        f.translator = SimpleNamespace(tr=lambda key, fallback, **values: fallback.format(**values))
        f.hymn_library_table = QTableWidget(0, 7)
        f.hymn_library_search = QLineEdit()
        f.settings_hymn_count_label = QLabel()
        f.hymn_library_status = QLabel()
        f._selected_settings_hymn_key = lambda: None
        f._settings_hymn_key_from_value = lambda value: tuple(value) if value is not None else None
        f._settings_hymn_writable_source = lambda: 'guest' if f.guest_hymn_database else 'host'
        f._settings_hymn_selected_hymnals = lambda: ['Book A']
        f._settings_hymn_is_read_only = lambda key: bool(f.guest_hymn_database and key[0] == 'host')
        f._refresh_settings_hymn_action_states = f._refresh_settings_hymn_counts
        f.hymn_library_table.itemChanged.connect(f._settings_hymn_table_item_changed)
    def tearDown(self):
        for w in (self.f.hymn_library_table, self.f.hymn_library_search,
                  self.f.settings_hymn_count_label, self.f.hymn_library_status): w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.tmp.cleanup()
    def add(self, db, title, hymnal='', references=None):
        hymn = dict(title=title, hymnal=hymnal, sections=[dict(label='Verse 1', text='Lyrics')])
        if references: hymn['number_references'] = references
        return db.save(hymn)
    def test_hidden_checks_filter_delete_and_import(self):
        f = self.f
        a = self.add(f.host_hymn_database, 'Alpha', 'Book A')
        b = self.add(f.host_hymn_database, 'Beta', 'Book B')
        self.add(f.host_hymn_database, 'Loose')
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 3 | Hymnals 2 | Selected 0')
        for row in range(f.hymn_library_table.rowCount()):
            item = f.hymn_library_table.item(row, 0)
            if item.data(Qt.UserRole) == ('host', b): item.setCheckState(Qt.Checked)
        self.assertIn('Selected 1', f.settings_hymn_count_label.text())
        f.hymn_library_search.setText('Alpha')
        f._settings_hymn_filter_is_all = False
        f._refresh_settings_hymn_results()
        self.assertEqual(f.hymn_library_table.rowCount(), 1)
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 3 | Hymnals 2 | Selected 0')
        self.assertIn(('host', b), f._settings_hymn_checked_keys)
        f.hymn_library_search.clear()
        f._settings_hymn_filter_is_all = True
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 3 | Hymnals 2 | Selected 1')
        f.host_hymn_database.delete(b)
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 2 | Hymnals 1 | Selected 0')
        self.assertNotIn(('host', b), f._settings_hymn_checked_keys)
        self.add(f.host_hymn_database, 'New', 'Book C')
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 3 | Hymnals 2 | Selected 0')
    def test_guest_id_collision_named_collections_and_exit(self):
        f = self.f
        a = self.add(f.host_hymn_database, 'Host', 'Book A')
        f.guest_hymn_database = HymnDatabase(Path(self.tmp.name) / 'guest.sqlite')
        b = self.add(f.guest_hymn_database, 'Guest', 'Book A')
        self.assertEqual(a, b)
        f._settings_hymn_checked_keys = {('guest', b), ('host', a)}
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 2 | Hymnals 1 | Selected 1')
        f.guest_hymn_database = None
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 1 | Hymnals 1 | Selected 0')
    def test_empty_and_secondary_hymnal_reference(self):
        f = self.f
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 0 | Hymnals 0 | Selected 0')
        hymn_id = self.add(f.host_hymn_database, 'Shared', 'Book A')
        f.host_hymn_database._add_number_references(hymn_id, {
            'hymnal': 'Book A', 'number_references': [{'hymnal': 'Book B', 'number': '7'}]})
        f._refresh_settings_hymn_results()
        self.assertEqual(f.settings_hymn_count_label.text(), 'Hymns 1 | Hymnals 2 | Selected 0')

    def test_localized_placeholders(self):
        for locale in ('en-US', 'ru-RU'):
            strings = json.loads((ROOT / 'locales' / (locale + '.json')).read_text())['hymns']
            text = strings['library_counts'].format(total=12, selected=3, hymnals=2)
            self.assertTrue(all(str(n) in text for n in (12, 3, 2)))

if __name__ == '__main__': unittest.main()
