from __future__ import annotations

import ast
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from chi_rho_studio.scene_styles import normalize_scene_style, normalize_presentation_appearance
from chi_rho_studio.state import OutputState
from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]
MAIN = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
HELPERS = {'_card_visual_defaults_for_style', '_scene_style_with_background_visual_defaults', '_presentation_appearance_with_background_visual_defaults'}
NAMESPACE = dict(copy=copy, json=json, TemplateManager=TemplateManager,
                 normalize_scene_style=normalize_scene_style,
                 normalize_presentation_appearance=normalize_presentation_appearance)
NODES = [node for node in MAIN.body if isinstance(node, ast.FunctionDef) and node.name in HELPERS
         or isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in node.targets)]
exec(compile(ast.Module(body=NODES, type_ignores=[]), str(ROOT / 'chi_rho_studio/main_window.py'), 'exec', flags=__import__('__future__').annotations.compiler_flag), NAMESPACE)


class BackgroundFlareIntensityContract(unittest.TestCase):
    def test_capability_defaults_bounds_and_workspace_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            stars = manager.get_background('stars')
            self.assertTrue(stars['capabilities']['flare_intensity'])
            self.assertEqual(stars['visual_defaults']['flare_intensity'], 60)
            self.assertEqual(manager.update_component_visual_defaults('background', 'stars', {'flare_intensity': -5})['visual_defaults']['flare_intensity'], 0)
            self.assertEqual(manager.update_component_visual_defaults('background', 'stars', {'flare_intensity': 200})['visual_defaults']['flare_intensity'], 100)
            manager.update_component_visual_defaults('background', 'stars', {'flare_intensity': 37})
            reopened = TemplateManager(Path(directory) / 'installed')
            self.assertEqual(reopened.get_background('stars')['visual_defaults']['flare_intensity'], 37)

    def test_unsupported_background_has_no_flare(self):
        normalized = TemplateManager._normalize_background_visual_defaults({'capabilities': {'intensity': True}}, {'flare_intensity': 100})
        self.assertEqual(normalized['flare_intensity'], 0)

    def test_scene_and_presentation_normalize_without_losing_zero(self):
        for normalize in (lambda value: normalize_scene_style('bible', value), normalize_presentation_appearance):
            for requested, expected in ((-9, 0), (0, 0), (37, 37), (500, 100)):
                self.assertEqual(normalize({'background_flare_intensity': requested})['background_flare_intensity'], expected)

    def test_details_defaults_flow_into_scene_and_fixed_presentation(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            manager.update_component_visual_defaults('background', 'stars', {'flare_intensity': 23})
            style = {'background_id': 'stars', 'background_source': 'component', 'background_flare_intensity': 80}
            self.assertEqual(NAMESPACE['_scene_style_with_background_visual_defaults'](manager, 'hymn', style)['background_flare_intensity'], 23)
            fixed = dict(style, background_mode='fixed')
            self.assertEqual(NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager, fixed)['background_flare_intensity'], 23)
            follow = dict(style, background_mode='follow')
            self.assertEqual(NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager, follow)['background_flare_intensity'], 80)

    def test_output_snapshot_clone_and_fixed_presentation_preserve_value(self):
        state = OutputState()
        state.set_scene_style({'background_flare_intensity': 0}, {'id': 'stars'}, {'id': 'none'})
        self.assertEqual(state.snapshot()['background_flare_intensity'], 0)
        saved = state.clone()
        state.set_scene_style({'background_flare_intensity': 95}, {'id': 'stars'}, {'id': 'none'})
        self.assertEqual(saved.snapshot()['background_flare_intensity'], 0)
        state.set_presentation_appearance({'background_mode': 'fixed', 'background_flare_intensity': 39}, {'id': 'stars'}, {'id': 'none'})
        self.assertEqual(state.snapshot()['presentation_background_flare_intensity'], 39)

    def test_renderer_delivers_zero_and_fixed_presentation_value(self):
        source = (ROOT / 'templates/standard_renderer/index.html').read_text()
        self.assertIn('state.background_flare_intensity ?? 60', source)
        self.assertIn('effective.background_flare_intensity = state.presentation_background_flare_intensity ?? 60', source)
        self.assertIn('setProperty("--crs-background-flare-intensity", String(flareIntensity))', source)


os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QFormLayout, QGroupBox, QCheckBox, QSlider, QLabel, QComboBox, QSpinBox
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, 'PySide6 is required for the Details widget check')
class FlareDetailsUiContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        methods = {'_build_visual_defaults', '_add_visual_default_row', '_refresh_visual_default_controls', 'values'}
        details = next(node for node in MAIN.body if isinstance(node, ast.ClassDef) and any(isinstance(n, ast.FunctionDef) and n.name == '_build_visual_defaults' for n in node.body))
        nodes = [node for node in details.body if isinstance(node, ast.FunctionDef) and node.name in methods]
        namespace = dict(globals())
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'Details production methods', 'exec', flags=__import__('__future__').annotations.compiler_flag), namespace)
        cls.harness_type = type('DetailsHarness', (), {name: namespace[name] for name in methods})

    def build(self, supports_flare):
        harness = self.harness_type()
        harness.component = {'package_type': 'background', 'capabilities': {'intensity': True, 'flare_intensity': supports_flare}, 'visual_defaults': {'flare_intensity': 42}}
        harness.translator = type('Translator', (), {'tr': lambda self, key, fallback: fallback})()
        harness.visual_default_widgets = {}; harness.visual_default_labels = {}
        harness.visual_defaults_group = None
        harness._connect_visual_default_preview_controls = lambda: None
        harness.metadata_editable = False
        for name in ('title_entry', 'author_entry', 'description_entry', 'keywords_entry', 'enabled_check'):
            setattr(harness, name, None)
        holder = QWidget(); layout = QVBoxLayout(holder)
        harness._build_visual_defaults(layout)
        return harness, holder

    def test_slider_is_available_in_static_mode_and_serializes_zero(self):
        harness, holder = self.build(True)
        slider = harness.visual_default_widgets['flare_intensity']
        self.assertEqual((slider.minimum(), slider.maximum(), slider.value()), (0, 100, 42))
        self.assertTrue(slider.isEnabled())
        slider.setValue(0)
        self.assertEqual(harness.values()['visual_defaults']['flare_intensity'], 0)
        holder.close()

    def test_background_without_capability_does_not_show_slider(self):
        harness, holder = self.build(False)
        self.assertNotIn('flare_intensity', harness.visual_default_widgets)
        holder.close()


if __name__ == '__main__':
    unittest.main()
