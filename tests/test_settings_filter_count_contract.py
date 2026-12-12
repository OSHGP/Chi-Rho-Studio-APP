"""Check Settings indicators through production refresh methods and real Qt."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QToolButton
source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
tree = ast.parse(source.read_text(encoding='utf-8'))
names = {'_set_checked_filter_count', '_refresh_settings_media_results',
         '_refresh_settings_hymn_results', '_refresh_settings_scene_packages'}
nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
ns = {}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)
app = QApplication.instance() or QApplication([])

def actions(*states):
    result = []
    for state in states:
        action = QAction()
        action.setCheckable(True)
        action.setChecked(state)
        result.append(action)
    return result

class FilterCountTests(unittest.TestCase):
    def test_all_narrowed_none_and_no_options(self):
        button = QToolButton()
        values = actions(True, True, True)
        update = ns['_set_checked_filter_count']
        update(button, values)
        self.assertEqual(button.text(), '☰')
        values[0].setChecked(False)
        update(button, values)
        self.assertEqual(button.text(), '☰ 2')
        for action in values:
            action.setChecked(False)
        update(button, values)
        self.assertEqual(button.text(), '☰ 0')
        update(button, [])
        self.assertEqual(button.text(), '☰')

    def test_media_available_guest_filters(self):
        button = QToolButton()
        values = dict(zip(['image', 'video', 'guest_image'], actions(True, False, True)))
        host = SimpleNamespace(settings_media_filter_button=button,
            _settings_media_available_type_filter_actions=lambda: {
                k: v for k, v in values.items() if not k.startswith('guest_')})
        refresh = ns['_refresh_settings_media_results']
        refresh(host)
        self.assertEqual(button.text(), '☰ 1')
        host._settings_media_available_type_filter_actions = lambda: values
        refresh(host)
        self.assertEqual(button.text(), '☰ 2')

    def test_hymnal_refresh(self):
        button = QToolButton()
        values = dict(zip(['A', 'B'], actions(True, False)))
        host = SimpleNamespace(settings_hymn_filter_button=button,
                               settings_hymn_hymnal_filter_actions=values)
        refresh = ns['_refresh_settings_hymn_results']
        refresh(host)
        self.assertEqual(button.text(), '☰ 1')
        values['B'].setChecked(True)
        refresh(host)
        self.assertEqual(button.text(), '☰')

    def test_visual_types_and_only_modes(self):
        button = QToolButton()
        only = actions(False, False)
        host = SimpleNamespace(scene_package_filter_button=button,
            scene_package_filter_actions=dict(enumerate(actions(False, True, False, True))),
            scene_package_animated_only_action=only[0],
            scene_package_enabled_only_action=only[1])
        refresh = ns['_refresh_settings_scene_packages']
        refresh(host)
        self.assertEqual(button.text(), '☰ 2')
        for action in only:
            action.setChecked(True)
            refresh(host)
            self.assertEqual(button.text(), '☰ 1')
            action.setChecked(False)

if __name__ == '__main__':
    unittest.main()
