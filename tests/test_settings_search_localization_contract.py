"""Check Settings search aliases using the production translator and filter."""
from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from chi_rho_studio.i18n import TranslationManager
from test_settings_tree_session_contract import Item, Tree, production_navigation

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'chi_rho_studio/main_window.py'


def search_methods():
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
    method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_settings_search_keywords')
    namespace = {}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(SOURCE), 'exec'), namespace)
    init = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '__init__')
    aliases = {
        n.args[0].value: n.args[1].value
        for n in ast.walk(init)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == '_settings_search_keywords'
    }
    return namespace['_settings_search_keywords'], aliases


class SettingsSearchLocalizationTests(unittest.TestCase):
    def setUp(self):
        self.search, self.aliases = search_methods()
        self.translator = TranslationManager(ROOT / 'locales', 'ru-RU')

    def keywords(self, section):
        return self.search(SimpleNamespace(translator=self.translator), section, self.aliases[section])

    def matches(self, query):
        nav = production_navigation()()
        root = Item('Настройки')
        for section in self.aliases:
            Item(section, root)
        nav.sidebar_tree = Tree([root])
        nav._sidebar_filtering = False
        nav._sidebar_search_expansion = None
        nav._tree_item_keywords = {id(child): self.keywords(child.label).casefold() for child in root.children}
        nav._filter_sidebar_tree(query)
        return {child.label for child in root.children if not child.hidden}

    def test_every_page_has_nonempty_english_and_russian_aliases(self):
        self.assertEqual(len(self.aliases), 24)
        for locale in ('en-US', 'ru-RU'):
            payload = json.loads((ROOT / f'locales/{locale}.json').read_text(encoding='utf-8'))
            entries = payload['settings']['navigation_keywords']
            self.assertEqual(set(entries), set(self.aliases))
            self.assertTrue(all(isinstance(value, str) and value.strip() for value in entries.values()))
            if locale == 'ru-RU':
                self.assertTrue(all(any('а' <= c.casefold() <= 'я' for c in value) for value in entries.values()))

    def test_russian_port_finds_both_outputs_and_connection(self):
        self.assertEqual(self.matches('ПОРТ'), {'browser_output', 'connection', 'bibles', 'hymns', 'media'})
        # Import/export also contain this substring, as in the existing filter.
        for section in ('browser_output', 'connection'):
            self.assertIn('порт', self.keywords(section))

    def test_russian_control_terms_find_relevant_pages(self):
        for term, expected in {
            'шрифт': {'theme', 'bible_scene', 'hymn_scene', 'presentation', 'idle'},
            'титульная': {'hymn_scene'},
            'пароль': {'connection'},
            'громкость': {'audio'},
            'ключевые слова': {'media', 'backgrounds_cards'},
            'горячие': {'keyboard_shortcuts'},
        }.items():
            with self.subTest(term=term):
                self.assertEqual(self.matches(term), expected)

    def test_english_and_technical_terms_remain_available_in_russian(self):
        self.assertIn('browser_output', self.matches('server'))
        self.assertIn('connection', self.matches('WebSocket'))
        self.assertIn('hymns', self.matches('Markdown'))
        self.assertIn('function_buttons', self.matches('F12'))
        self.assertIn('text_scene', self.matches('reveal'))

    def test_russian_text_scene_alias_finds_its_page(self):
        self.assertEqual(self.matches('ПОКАЗ ПО ПУНКТАМ'), {'text_scene'})

    def test_missing_locale_key_uses_english_fallback(self):
        obj = SimpleNamespace(translator=self.translator)
        value = self.search(obj, 'future_page', 'future controls')
        self.assertIn('future controls', value)
        self.assertNotIn('settings.navigation_keywords', value)


if __name__ == '__main__':
    unittest.main()
