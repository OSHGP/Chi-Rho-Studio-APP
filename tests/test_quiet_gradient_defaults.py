"""Background Details owns speed; Scenes inherit it without separate defaults."""
import ast
import copy
import json
from pathlib import Path
import tempfile
import unittest
from chi_rho_studio.scene_styles import normalize_scene_style, normalize_presentation_appearance
from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]
BUNDLED = ROOT / 'chi_rho_studio/component_packages/bundled'
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
NAMES = {'_card_visual_defaults_for_style', '_scene_style_with_background_visual_defaults',
         '_presentation_appearance_with_background_visual_defaults'}
NODES = [node for node in TREE.body if
         (isinstance(node, ast.FunctionDef) and node.name in NAMES) or
         (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and
          t.id == 'BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in node.targets))]
NS = dict(copy=copy, json=json, TemplateManager=TemplateManager,
          normalize_scene_style=normalize_scene_style,
          normalize_presentation_appearance=normalize_presentation_appearance)
exec(compile(ast.Module(body=NODES, type_ignores=[]), '<production inheritance>', 'exec'), NS)

class QuietGradientDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TemplateManager(self.root, BUNDLED)

    def assert_inherited(self, speed):
        # Both restored Scene values and old Scene-local speeds defer to Details.
        for kind in ('hymn', 'announcement'):
            for values in ({}, {'background_motion_speed': 91}):
                style = normalize_scene_style(kind, values)
                actual = NS['_scene_style_with_background_visual_defaults'](self.manager, kind, style)
                self.assertEqual(actual['background_motion_speed'], speed)
                self.assertEqual(style['background_motion_speed'], values.get('background_motion_speed', 25))
        fixed = NS['_presentation_appearance_with_background_visual_defaults'](
            self.manager, {'background_mode': 'fixed', 'background_id': 'gradient',
                           'background_motion_speed': 91})
        self.assertEqual(fixed['background_motion_speed'], speed)

    def test_initial_details_and_scenes_inherit_fifty(self):
        self.assertEqual(self.manager.get_background('gradient')['visual_defaults']['motion_speed'], 50)
        self.assert_inherited(50)

    def test_saved_details_speed_survives_reload_and_scene_restore(self):
        self.manager.update_component_visual_defaults('background', 'gradient', {'motion_speed': 17})
        self.manager = TemplateManager(self.root, BUNDLED)
        self.assertEqual(self.manager.get_background('gradient')['visual_defaults']['motion_speed'], 17)
        self.assert_inherited(17)

    def test_other_background_defaults_are_unchanged(self):
        other = {'capabilities': {'animation': True, 'speed': True}}
        self.assertEqual(self.manager._normalize_background_visual_defaults(other)['motion_speed'], 25)
        self.assertEqual(self.manager._normalize_background_visual_defaults(other, {'motion_speed': 72})['motion_speed'], 72)

if __name__ == '__main__':
    unittest.main()
