"""Guest labels and source categories through real search/filter methods."""
from __future__ import annotations
import ast
import importlib
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType('_crs_guest_asset_filters')
package.__path__ = [str(ROOT/'chi_rho_studio')]
sys.modules[package.__name__] = package
hymns = importlib.import_module(package.__name__+'.hymn_database')
visual_filter = importlib.import_module(package.__name__+'.scene_visual_filter').scene_visual_matches_filter
main = ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
settings = next(n for n in main.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
methods = {}
for node in settings.body:
    if isinstance(node, ast.FunctionDef) and node.name in {
        '_settings_hymn_search_records', '_settings_scene_package_guest_scope',
        '_settings_scene_package_available_filter_actions', '_settings_scene_package_filter_accepts',
        '_settings_scene_package_set_filter_checked', '_settings_scene_package_clear_only_filters',
        '_settings_scene_package_type_filter_changed', '_settings_scene_package_select_all_toggled',
        '_settings_scene_package_only_filter_toggled',
    }:
        namespace = {'HymnDatabase': hymns.HymnDatabase, '_search_text': hymns._search_text,
                     'scene_visual_matches_filter': visual_filter,
                     'scene_visual_is_animated': lambda component: bool(component.get('capabilities', {}).get('animation'))}
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<real Settings method>', 'exec'), namespace)
        methods[node.name] = namespace[node.name]

class Translator:
    def tr(self, key, fallback, **values):
        if key == 'hymns.guest_hymn_label': fallback = '{title} [Гость]'
        return fallback.format(**values)

class Action:
    def __init__(self, checked=True): self.checked = checked; self.blocked = False
    def isChecked(self): return self.checked
    def setChecked(self, checked): self.checked = checked
    def blockSignals(self, blocked): previous = self.blocked; self.blocked = blocked; return previous

class Settings:
    def __init__(self, guest=True):
        self.translator = Translator()
        self.parent_window = types.SimpleNamespace(_is_guest_plan=lambda: guest, queue=[{'scene_background_id': 'stars'}])
        self.scene_package_filter_actions = {key: Action() for key in (
            'background', 'background_image', 'card', 'card_image',
            'guest_background', 'guest_background_image', 'guest_card', 'guest_card_image')}
        self.scene_package_animated_only_action = Action(False)
        self.scene_package_enabled_only_action = Action(False)
        self.scene_package_select_all_action = Action()
        self.scene_package_keyword_filter = types.SimpleNamespace(text=lambda: '')
        self._settings_scene_package_guest_filter_kinds = {'guest_background', 'guest_card_image'}
        self.refreshes = 0
    def _refresh_settings_scene_packages(self): self.refreshes += 1

for name, fn in methods.items():
    setattr(Settings, name, staticmethod(fn) if name == '_settings_scene_package_set_filter_checked' else fn)

class HymnSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.host = hymns.HymnDatabase(Path(self.tmp.name)/'host.sqlite')
        self.guest = hymns.HymnDatabase(Path(self.tmp.name)/'guest.sqlite')
        for database, title, lyric in ((self.host, 'Host hymn', 'Host-only words'),
                                       (self.guest, 'Благодать', 'Unique guest lyric')):
            database.save({'title': title, 'author': 'Test Author', 'sections': [{'label': 'Verse 1', 'text': lyric}]})
        self.settings = Settings()
    def search(self, source, query):
        database = self.guest if source == 'guest' else self.host
        return self.settings._settings_hymn_search_records(source, database, query, database.search(''))
    def test_guest_title_is_searchable(self):
        self.assertEqual([row['title'] for row in self.search('guest', 'бЛаГоДаТь')], ['Благодать'])
    def test_guest_and_localized_suffix_match_temporary_library(self):
        for query in ('Guest', '[Гость]', 'Благодать [Гость]'):
            with self.subTest(query=query): self.assertEqual(len(self.search('guest', query)), 1)
        self.assertEqual(self.search('host', 'Guest'), [])
    def test_existing_lyrics_author_search_and_empty_query_remain(self):
        self.assertEqual(len(self.search('guest', 'Unique guest lyric')), 1)
        self.assertEqual(len(self.search('guest', 'Test Author')), 1)
        self.assertEqual(len(self.search('host', 'Host-only')), 1)
        self.assertEqual(len(self.search('guest', '')), 1)
    def test_duplicate_database_and_title_matches_are_not_added_twice(self):
        self.assertEqual(len(self.search('guest', 'Благодать')), 1)
    def test_query_matching_nothing_remains_empty(self):
        self.assertEqual(self.search('guest', 'No such hymn'), [])

class VisualFilterTests(unittest.TestCase):
    def setUp(self): self.settings = Settings()
    def visual(self, **extra):
        return {'package_type': 'background', 'id': 'host.clouds', 'name': 'Clouds',
                'keywords': ['Christmas'], 'enabled': True, 'capabilities': {'animation': True}, **extra}
    def test_guest_asset_and_host_package_with_guest_controls_are_distinguished(self):
        self.assertEqual(self.settings._settings_scene_package_guest_scope(self.visual(source='guest')), 'guest')
        self.assertEqual(self.settings._settings_scene_package_guest_scope(self.visual(id='stars', built_in=True)), 'guest_plan')
        self.assertEqual(self.settings._settings_scene_package_guest_scope(self.visual()), '')
    def test_guest_type_category_is_independent_from_host_type(self):
        self.settings.scene_package_filter_actions['background'].setChecked(False)
        self.assertFalse(self.settings._settings_scene_package_filter_accepts(self.visual()))
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest')))
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(self.visual(id='stars')))
        self.settings.scene_package_filter_actions['guest_background'].setChecked(False)
        self.assertFalse(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest')))
    def test_guest_keyword_search_and_regular_keywords_combine_with_category(self):
        self.settings.scene_package_keyword_filter.text = lambda: 'Guest'
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest')))
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(self.visual(id='stars')))
        self.assertFalse(self.settings._settings_scene_package_filter_accepts(self.visual()))
        self.settings.scene_package_keyword_filter.text = lambda: 'Christmas'
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest')))
    def test_images_use_their_own_guest_category(self):
        image = self.visual(package_type='card_image', source='guest')
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(image))
        self.settings.scene_package_filter_actions['guest_card_image'].setChecked(False)
        self.assertFalse(self.settings._settings_scene_package_filter_accepts(image))
    def test_only_modes_continue_to_span_types(self):
        self.settings._settings_scene_package_only_filter_toggled('animated', True)
        self.settings.scene_package_animated_only_action.setChecked(True)
        self.assertTrue(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest')))
        self.assertFalse(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest', capabilities={})))
        self.settings._settings_scene_package_only_filter_toggled('enabled', True)
        self.settings.scene_package_enabled_only_action.setChecked(True)
        self.assertFalse(self.settings._settings_scene_package_filter_accepts(self.visual(source='guest', enabled=False)))
    def test_all_applies_only_to_available_categories(self):
        self.settings._settings_scene_package_select_all_toggled(False)
        available = self.settings._settings_scene_package_available_filter_actions()
        self.assertTrue(all(not action.isChecked() for action in available.values()))
        self.assertTrue(self.settings.scene_package_filter_actions['guest_card'].isChecked())
        self.settings._settings_scene_package_select_all_toggled(True)
        self.assertTrue(all(action.isChecked() for action in available.values()))
    def test_closing_guest_removes_plan_scope_and_hidden_categories(self):
        self.settings.parent_window._is_guest_plan = lambda: False
        self.settings._settings_scene_package_guest_filter_kinds = set()
        self.assertEqual(self.settings._settings_scene_package_guest_scope(self.visual(id='stars')), '')
        self.assertFalse(any(key.startswith('guest_') for key in self.settings._settings_scene_package_available_filter_actions()))

if __name__ == '__main__': unittest.main()
