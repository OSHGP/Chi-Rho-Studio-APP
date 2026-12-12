from __future__ import annotations

import ast
import os
from pathlib import Path
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QLineEdit
from chi_rho_studio.scene_visual_thumbnails import scene_visual_is_animated

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
NAMES = {
    '_settings_scene_package_set_filter_checked',
    '_settings_scene_package_clear_only_filters',
    '_settings_scene_package_type_filter_changed',
    '_settings_scene_package_select_all_toggled',
    '_settings_scene_package_only_filter_toggled',
    '_settings_scene_package_filter_accepts',
}
METHODS = [n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name in NAMES]
HARNESS = ast.ClassDef(name='FilterHarness', bases=[], keywords=[], body=METHODS, decorator_list=[])
NAMESPACE = {'scene_visual_is_animated': scene_visual_is_animated}
exec(compile(ast.fix_missing_locations(ast.Module(body=[HARNESS], type_ignores=[])),
             'Production library filter', 'exec'), NAMESPACE)
TYPES = ('background', 'background_image', 'card', 'card_image')


class SceneVisualAnimatedFilterContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def owner(self):
        owner = NAMESPACE['FilterHarness']()
        owner.refreshes = 0
        def refresh():
            owner.refreshes += 1
        def action(checked):
            result = QAction()
            result.setCheckable(True)
            result.setChecked(checked)
            return result
        owner.scene_package_filter_actions = {key: action(True) for key in TYPES}
        owner.scene_package_select_all_action = action(True)
        owner.scene_package_animated_only_action = action(False)
        owner.scene_package_enabled_only_action = action(False)
        owner.scene_package_keyword_filter = QLineEdit()
        owner._refresh_settings_scene_packages = refresh
        for item in owner.scene_package_filter_actions.values():
            item.toggled.connect(owner._settings_scene_package_type_filter_changed)
        owner.scene_package_select_all_action.toggled.connect(owner._settings_scene_package_select_all_toggled)
        owner.scene_package_animated_only_action.toggled.connect(
            lambda checked: owner._settings_scene_package_only_filter_toggled('animated', checked))
        owner.scene_package_enabled_only_action.toggled.connect(
            lambda checked: owner._settings_scene_package_only_filter_toggled('enabled', checked))
        return owner

    def accepts(self, owner, role, animated=False, enabled=True, **extra):
        return owner._settings_scene_package_filter_accepts(dict(
            package_type=role, capabilities={'animation': animated}, enabled=enabled, **extra))

    def assert_types_cleared(self, owner):
        self.assertFalse(owner.scene_package_select_all_action.isChecked())
        self.assertFalse(any(a.isChecked() for a in owner.scene_package_filter_actions.values()))

    def test_all_types_include_static_animated_enabled_and_disabled(self):
        owner = self.owner()
        for role in TYPES:
            for animated in ((False, True) if role in ('background', 'card') else (False,)):
                for enabled in (False, True):
                    self.assertTrue(self.accepts(owner, role, animated, enabled))

    def test_animated_only_spans_both_roles_and_ignores_animate_playback(self):
        owner = self.owner()
        owner.scene_package_animated_only_action.setChecked(True)
        self.assert_types_cleared(owner)
        for role in TYPES:
            for animated in (False, True):
                self.assertEqual(self.accepts(owner, role, animated, False,
                    visual_defaults={'animate': False}), role in ('background', 'card') and animated)
        self.assertEqual(owner.refreshes, 1)

    def test_enabled_only_spans_all_types_regardless_of_animation(self):
        owner = self.owner()
        owner.scene_package_enabled_only_action.setChecked(True)
        self.assert_types_cleared(owner)
        for role in TYPES:
            for animated in (False, True):
                self.assertTrue(self.accepts(owner, role, animated, True))
                self.assertFalse(self.accepts(owner, role, animated, False))
        self.assertEqual(owner.refreshes, 1)

    def test_only_modes_are_mutually_exclusive_in_both_directions(self):
        owner = self.owner()
        owner.scene_package_animated_only_action.setChecked(True)
        owner.scene_package_enabled_only_action.setChecked(True)
        self.assertFalse(owner.scene_package_animated_only_action.isChecked())
        self.assertTrue(owner.scene_package_enabled_only_action.isChecked())
        owner.scene_package_animated_only_action.setChecked(True)
        self.assertFalse(owner.scene_package_enabled_only_action.isChecked())
        self.assertTrue(owner.scene_package_animated_only_action.isChecked())
        self.assertEqual(owner.refreshes, 3)
        self.assert_types_cleared(owner)

    def test_type_selection_exits_either_only_mode(self):
        for name in ('scene_package_animated_only_action', 'scene_package_enabled_only_action'):
            owner = self.owner()
            getattr(owner, name).setChecked(True)
            owner.scene_package_filter_actions['background'].setChecked(True)
            self.assertFalse(owner.scene_package_animated_only_action.isChecked())
            self.assertFalse(owner.scene_package_enabled_only_action.isChecked())
            self.assertFalse(owner.scene_package_select_all_action.isChecked())
            self.assertTrue(self.accepts(owner, 'background', True, False))
            self.assertFalse(self.accepts(owner, 'card', True))
            self.assertEqual(owner.refreshes, 2)

    def test_select_all_and_partial_selection_stay_in_sync(self):
        owner = self.owner()
        owner.scene_package_enabled_only_action.setChecked(True)
        owner.scene_package_select_all_action.setChecked(True)
        self.assertFalse(owner.scene_package_enabled_only_action.isChecked())
        self.assertTrue(all(a.isChecked() for a in owner.scene_package_filter_actions.values()))
        self.assertEqual(owner.refreshes, 2)
        for action in owner.scene_package_filter_actions.values():
            action.setChecked(False)
            self.assertFalse(owner.scene_package_select_all_action.isChecked())
            action.setChecked(True)
            self.assertTrue(owner.scene_package_select_all_action.isChecked())
        owner.scene_package_select_all_action.setChecked(False)
        self.assert_types_cleared(owner)
        self.assertFalse(self.accepts(owner, 'background', True))

    def test_unchecking_only_mode_leaves_no_selection(self):
        owner = self.owner()
        owner.scene_package_animated_only_action.setChecked(True)
        owner.scene_package_animated_only_action.setChecked(False)
        self.assert_types_cleared(owner)
        self.assertFalse(self.accepts(owner, 'background', True))

    def test_keyword_filter_applies_in_every_mode(self):
        for mode in ('types', 'animated', 'enabled'):
            owner = self.owner()
            if mode != 'types':
                getattr(owner, f'scene_package_{mode}_only_action').setChecked(True)
            owner.scene_package_keyword_filter.setText('win')
            self.assertTrue(self.accepts(owner, 'background', True, keywords=['Winter']))
            self.assertFalse(self.accepts(owner, 'background', True, keywords=['Summer']))
            owner.scene_package_keyword_filter.clear()
            self.assertTrue(self.accepts(owner, 'background', True, keywords=['Summer']))


if __name__ == '__main__':
    unittest.main()
