"""No Hymnal covers missing/blank names, but excludes secondary memberships."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QMenu, QToolButton
from chi_rho_studio.hymn_database import HymnDatabase
from test_settings_filter_count_contract import ns as count_ns

source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
names = {'_settings_hymn_available_hymnals', '_refresh_settings_hymn_filter_menu',
         '_settings_hymnal_filter_label'}
nodes = [n for n in ast.walk(ast.parse(source.read_text(encoding='utf-8')))
         if isinstance(n, ast.FunctionDef) and n.name in names]
# Execute the static helper as a plain function for the lightweight Settings host.
for node in nodes:
    node.decorator_list = []
ns = {'_set_checked_filter_count': count_ns['_set_checked_filter_count']}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)
app = QApplication.instance() or QApplication([])

class NoHymnalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = HymnDatabase(Path(self.temp.name) / 'hymns.sqlite')
        self.missing = self.save({'title': 'Missing'})
        self.blank = self.save({'title': 'Blank', 'hymnal': '   ', 'number': '12'})
        self.named = self.save({'title': 'Named', 'hymnal': 'Collection', 'number': '3'})
        self.secondary = self.save({'title': 'Secondary', 'number': '4'})
        with self.db.connect() as connection:
            connection.execute('INSERT INTO hymn_numbers(hymn_id,hymnal,number) VALUES (?,?,?)',
                               (self.secondary, 'Secondary Collection', '9'))
            connection.commit()
        connection.close()

    def save(self, hymn):
        return self.db.save(dict(hymn, sections=[{"label": "Verse 1", "text": "Test lyrics"}]))

    def tearDown(self):
        self.temp.cleanup()

    def test_unnamed_and_combined_membership(self):
        self.assertEqual(self.db.hymn_ids_without_hymnal(), {self.missing, self.blank})
        self.assertEqual(self.db.hymn_ids_for_hymnals(['']), {self.missing, self.blank})
        self.assertEqual(self.db.hymn_ids_for_hymnals(['Collection']), {self.named})
        self.assertEqual(self.db.hymn_ids_for_hymnals(['', 'Collection']),
                         {self.missing, self.blank, self.named})
        self.assertEqual(self.db.hymn_ids_for_hymnals([]), set())
        self.assertEqual(self.db.list_hymnals(), ['Collection', 'Secondary Collection'])

    def test_menu_localization_check_state_and_count(self):
        menu = QMenu()
        select_all = menu.addAction('All')
        select_all.setCheckable(True)
        button = QToolButton()
        host = SimpleNamespace(host_hymn_database=self.db, guest_hymn_database=None,
            settings_hymn_filter_menu=menu, settings_hymn_hymnal_filter_actions={},
            settings_hymn_select_all_filter_action=select_all,
            settings_hymn_filter_button=button, _settings_hymn_filter_is_all=True,
            translator=SimpleNamespace(tr=lambda key, fallback: 'Без сборника'),
            _settings_hymnal_filter_label=ns['_settings_hymnal_filter_label'],
            _settings_hymn_hymnal_filters_changed=lambda *_: None)
        host._settings_hymn_available_hymnals = lambda: ns['_settings_hymn_available_hymnals'](host)
        refresh = ns['_refresh_settings_hymn_filter_menu']
        refresh(host)
        values = host.settings_hymn_hymnal_filter_actions
        self.assertEqual(values[''].text(), 'Без сборника')
        self.assertEqual(button.text(), '☰')
        for name, action in values.items():
            action.setChecked(name == '')
        host._settings_hymn_filter_is_all = False
        refresh(host)
        self.assertEqual(button.text(), '☰ 1')
        self.assertFalse(select_all.isChecked())
        # A new collection does not lose the remembered No Hymnal selection.
        self.save({'title': 'New', 'hymnal': 'New collection'})
        refresh(host)
        self.assertTrue(values[''].isChecked())
        self.assertFalse(values['New collection'].isChecked())

if __name__ == '__main__':
    unittest.main()
