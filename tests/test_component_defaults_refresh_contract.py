from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
WINDOW = next(n for n in MAIN.body if isinstance(n, ast.ClassDef) and any(isinstance(m, ast.FunctionDef) and m.name == '_current_output_settings_signature' for m in n.body))
METHODS = {m.name: m for m in WINDOW.body if isinstance(m, ast.FunctionDef)}
KEYS = next(n for n in MAIN.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'OUTPUT_AFFECTING_SETTING_KEYS' for t in n.targets))
NAMES = ('_output_settings_signature_from', '_current_output_settings_signature', '_refresh_output_settings_pending_state')
NAMESPACE = {'copy': copy, 'json': json}
exec(compile(ast.fix_missing_locations(ast.Module(body=[KEYS, ast.ClassDef(name='Harness', bases=[], keywords=[], body=[METHODS[n] for n in NAMES], decorator_list=[])], type_ignores=[])), 'Production refresh signature', 'exec'), NAMESPACE)
Harness = NAMESPACE['Harness']


class ComponentDefaultsRefreshContract(unittest.TestCase):
    def setUp(self):
        self.cards = [{'id': 'frosted_glass', 'name': 'Frosted Glass', 'visual_defaults': {'blur': 50, 'frost': 20, 'ice_coverage': 50}}]
        self.backgrounds = [{'id': 'stars', 'visual_defaults': {'flare_intensity': 60}}]
        self.settings = {'scene_styles': {}, 'active_theme': 'light'}
        self.window = Harness()
        self.window.template_manager = SimpleNamespace(list_cards=lambda: self.cards, list_backgrounds=lambda: self.backgrounds)
        self.window._settings_snapshot = lambda: self.settings
        self.window._set_output_settings_pending = lambda pending: setattr(self.window, 'pending', pending)
        self.window._applied_output_settings_signature = self.window._current_output_settings_signature()

    def test_saved_blur_and_frost_each_mark_output_pending(self):
        for control in ('blur', 'frost', 'ice_coverage'):
            with self.subTest(control=control):
                self.setUp()
                before = copy.deepcopy(self.settings)
                self.cards[0]['visual_defaults'][control] = 80
                self.window._refresh_output_settings_pending_state()
                self.assertTrue(self.window.pending)
                self.assertEqual(self.settings, before)

    def test_background_defaults_also_mark_output_pending(self):
        self.backgrounds[0]['visual_defaults']['flare_intensity'] = 100
        self.window._refresh_output_settings_pending_state()
        self.assertTrue(self.window.pending)

    def test_unchanged_or_restored_defaults_clear_pending(self):
        self.window._refresh_output_settings_pending_state()
        self.assertFalse(self.window.pending)
        self.cards[0]['visual_defaults']['blur'] = 0
        self.window._refresh_output_settings_pending_state()
        self.assertTrue(self.window.pending)
        self.cards[0]['visual_defaults']['blur'] = 50
        self.window._refresh_output_settings_pending_state()
        self.assertFalse(self.window.pending)

    def test_applied_signature_clears_pending_and_labels_do_not_trigger_it(self):
        self.cards[0]['visual_defaults']['frost'] = 100
        self.window._applied_output_settings_signature = self.window._current_output_settings_signature()
        self.cards[0]['name'] = 'Renamed'
        self.window._refresh_output_settings_pending_state()
        self.assertFalse(self.window.pending)

    def test_settings_close_checks_persisted_library_changes_even_when_cancelled(self):
        method = METHODS['_open_settings_at']
        # Run the actual close/refresh portion for both dialog results, stopping
        # before the unrelated accepted-only workspace/navigation work.
        start = next(i for i, node in enumerate(method.body) if isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == '_active_settings_dialog' for t in node.targets) and isinstance(node.value, ast.Constant) and node.value.value is None)
        stop = next(i for i in range(start, len(method.body)) if isinstance(method.body[i], ast.If) and isinstance(method.body[i].test, ast.Compare) and isinstance(method.body[i].test.left, ast.Name) and method.body[i].test.left.id == 'result')
        close = ast.FunctionDef(name='close_settings', args=ast.arguments(posonlyargs=[], args=[ast.arg(arg='self'), ast.arg(arg='result')], kwonlyargs=[], kw_defaults=[], defaults=[]), body=copy.deepcopy(method.body[start:stop+1]), decorator_list=[])
        namespace = {'QDialog': SimpleNamespace(DialogCode=SimpleNamespace(Accepted=1)), 'hymn_library_changed': False, 'media_library_changed': False}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[close], type_ignores=[])), 'Production Settings close path', 'exec'), namespace)
        self.window._refresh_front_scene_image_controls_for_queue_selection = lambda: None
        self.cards[0]['visual_defaults']['blur'] = 100
        for result in (0, 1):
            self.window.pending = False
            self.window._active_settings_dialog = object()
            namespace['close_settings'](self.window, result)
            self.assertIsNone(self.window._active_settings_dialog)
            self.assertTrue(self.window.pending)


if __name__ == '__main__':
    unittest.main()
