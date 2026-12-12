"""Exercise production navigation/save methods with real Qt editor widgets.

Extract methods to avoid booting unrelated CEF/output services. The library and
refresh surfaces are stand-ins; these checks do not claim full dialog playback.
"""
import ast
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QLineEdit

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
DIALOG = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'MediaDetailsDialog')
SETTINGS = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == '_settings_show_media_details')


def functions(nodes, namespace):
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])),
                 '<production Media Details>', 'exec'), namespace)


class NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.saved = {'a': {'id': 'a', 'kind': 'html', 'title': 'A',
                            'crs_scene_values': {'headline': 'Baked value'}},
                      'b': {'id': 'b', 'kind': 'html', 'title': 'B',
                            'crs_scene_values': {'headline': 'Other'}}}
        self.bake_calls = []
        def unexpected_bake(*args):
            self.bake_calls.append(args)
            raise AssertionError('Navigation must not bake')
        self.unexpected_bake = unexpected_bake
        self.writes = []
        def update(identity, values):
            self.writes.append(identity)
            self.saved[identity]['crs_scene_values'] = copy.deepcopy(values)
            return copy.deepcopy(self.saved[identity])
        library = SimpleNamespace(editable_source_for=lambda identity: copy.deepcopy(self.saved[identity]),
                                  update_html_scene_values=update, bake_html_scene=self.unexpected_bake)
        settings = SimpleNamespace(_settings_media_source_writable=lambda source: True,
            _refresh_settings_media_results=lambda *a, **kw: None,
            _refresh_settings_media_dependents=lambda *a: None,
            settings_media_status=SimpleNamespace(setText=lambda text: None),
            translator=SimpleNamespace(tr=lambda key, default, **kw: default))
        self.state = {'index': 0, 'media_id': 'a'}
        self.namespace = dict(self=settings, library=library, source_key='host', checked=[],
            state=self.state, read_only=False, visible_ids=['a', 'b'],
            payload_for=lambda index: {'media': copy.deepcopy(self.saved[['a', 'b'][index]])}
                if 0 <= index < 2 else None)
        functions([n for n in SETTINGS.body if isinstance(n, ast.FunctionDef)
                   and n.name in {'save_current', 'navigate'}], self.namespace)
        methods = {}
        functions([n for n in DIALOG.body if isinstance(n, ast.FunctionDef)
                   and n.name in {'values', '_navigate'}], methods)
        self.editor = QLineEdit('Edited value')
        self.name = QLineEdit('A')
        def load_media(media):
            self.dialog.media = media
            self.name.setText(media['title'])
            self.editor.setText(media['crs_scene_values']['headline'])
        self.dialog = SimpleNamespace(_validate=lambda **kw: True, _named_unnamed_defaults=lambda: False, _named_values=lambda: {},
            navigation_callback=self.namespace['navigate'], name_entry=self.name,
            media=copy.deepcopy(self.saved['a']), _scene_bake_callback=self.unexpected_bake,
            _scene_control_values=lambda: {'headline': self.editor.text()},
            _html_security_review_values=lambda: None, load_media=load_media)
        self.dialog.values = lambda **kw: methods['values'](self.dialog, **kw)
        self.navigate = lambda direction: methods['_navigate'](self.dialog, direction)

    def test_next_previous_persist_edits_without_touching_baked_output(self):
        self.navigate(1)
        self.assertEqual(self.saved['a']['crs_scene_values']['headline'], 'Edited value')
        self.editor.setText('Edited second scene')
        self.navigate(-1)
        self.assertEqual(self.editor.text(), 'Edited value')
        self.assertEqual(self.saved['b']['crs_scene_values']['headline'], 'Edited second scene')
        self.assertEqual(self.writes, ['a', 'b'])
        self.assertEqual(self.bake_calls, [])
        # Reopen from the saved source rather than a baked snapshot.
        self.dialog.load_media(copy.deepcopy(self.saved['a']))
        self.assertEqual(self.editor.text(), 'Edited value')

    def test_failed_save_keeps_current_editor_and_navigation_position(self):
        self.namespace['save_current'] = lambda *a: False
        self.navigate(1)
        self.assertEqual(self.state['index'], 0)
        self.assertEqual(self.editor.text(), 'Edited value')
        self.assertEqual(self.writes, [])

    def test_read_only_navigation_does_not_write_host_values(self):
        self.namespace['read_only'] = True
        self.navigate(1)
        self.assertEqual(self.state['index'], 1)
        self.assertEqual(self.writes, [])
        self.assertEqual(self.saved['a']['crs_scene_values']['headline'], 'Baked value')

    def test_invalid_editor_does_not_navigate_or_save(self):
        self.dialog._validate = lambda **kw: False
        self.navigate(1)
        self.assertEqual(self.state['index'], 0)
        self.assertEqual(self.writes, [])


if __name__ == '__main__':
    unittest.main()
