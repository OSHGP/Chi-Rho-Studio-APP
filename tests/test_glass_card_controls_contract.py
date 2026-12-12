from __future__ import annotations

import ast
import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from chi_rho_studio.scene_styles import normalize_scene_style, normalize_presentation_appearance
from chi_rho_studio.state import OutputState
from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]
MAIN = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
FLAGS = __import__('__future__').annotations.compiler_flag
HELPERS = {'_card_visual_defaults_for_style', '_scene_style_with_background_visual_defaults', '_presentation_appearance_with_background_visual_defaults'}
NAMESPACE = dict(copy=copy, json=json, TemplateManager=TemplateManager,
                 normalize_scene_style=normalize_scene_style,
                 normalize_presentation_appearance=normalize_presentation_appearance)
NODES = [n for n in MAIN.body if isinstance(n, ast.FunctionDef) and n.name in HELPERS
         or isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in n.targets)]
exec(compile(ast.Module(body=NODES, type_ignores=[]), 'Production style helpers', 'exec', flags=FLAGS), NAMESPACE)


class GlassCardControlsContract(unittest.TestCase):
    def test_creator_defaults_bounds_and_workspace_save(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            card = manager.get_card('frosted_glass')
            self.assertEqual(card['visual_defaults'], {'blur': 50, 'frost': 20})
            self.assertTrue(card['capabilities']['blur'])
            self.assertTrue(card['capabilities']['frost'])
            updated = manager.update_component_visual_defaults('card', 'frosted_glass', {'blur': -1, 'frost': 500})
            self.assertEqual(updated['visual_defaults'], {'blur': 0, 'frost': 100})
            reopened = TemplateManager(Path(directory) / 'installed')
            self.assertEqual(reopened.get_card('frosted_glass')['visual_defaults'], {'blur': 0, 'frost': 100})
            self.assertEqual(reopened.get_card('soft_glass')['visual_defaults'], {})

    def test_scene_and_fixed_presentation_use_card_defaults_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            manager.update_component_visual_defaults('card', 'frosted_glass', {'blur': 73, 'frost': 0})
            values = {'card_id': 'frosted_glass', 'card_blur': 1, 'card_frost': 9}
            style = NAMESPACE['_scene_style_with_background_visual_defaults'](manager, 'hymn', values)
            self.assertEqual((style['card_blur'], style['card_frost']), (73, 0))
            fixed = NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager, dict(values, card_mode='fixed'))
            self.assertEqual((fixed['card_blur'], fixed['card_frost']), (73, 0))
            follow = NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager, dict(values, card_mode='follow'))
            self.assertEqual((follow['card_blur'], follow['card_frost']), (1, 9))
            image = NAMESPACE['_card_visual_defaults_for_style'](manager, dict(values, card_source='image'))
            self.assertEqual(image['card_blur'], 1)

    def test_output_state_preserves_zero_and_clamps_both_controls(self):
        state = OutputState()
        state.set_scene_style({'card_blur': 0, 'card_frost': 101}, {'id': 'stars'}, {'id': 'frosted_glass'})
        self.assertEqual((state.snapshot()['card_blur'], state.snapshot()['card_frost']), (0, 100))
        state.set_presentation_appearance({'card_mode': 'fixed', 'card_blur': 100, 'card_frost': 0}, {}, {'id': 'frosted_glass'})
        self.assertEqual((state.snapshot()['presentation_card_blur'], state.snapshot()['presentation_card_frost']), (100, 0))
        self.assertNotIn('visual_preview_card_reference', state.snapshot())

    def test_reference_and_unsaved_values_are_confined_to_details(self):
        provider = next(n for n in ast.walk(MAIN) if isinstance(n, ast.FunctionDef) and n.name == 'details_preview_state' and any(a.arg == 'visual_defaults' for a in n.args.args))
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            original = {'card_blur': 50, 'card_frost': 20, 'background_id': 'stars'}
            harness = SimpleNamespace(
                scene_style_editors={'bible': SimpleNamespace(build_preview_state=lambda theme: dict(original))},
                _scene_assigned_theme_for_preview=lambda content_type: {}, template_manager=manager,
            )
            namespace = dict(self=harness, json=json)
            exec(compile(ast.Module(body=[provider], type_ignores=[]), 'Production Details preview', 'exec'), namespace)
            preview = namespace['details_preview_state'](manager.get_card('frosted_glass'), {'blur': 81, 'frost': 0})
            self.assertTrue(preview['visual_preview_card_reference'])
            self.assertTrue(preview['visual_preview_card_only'])
            self.assertFalse(preview['background_animate'])
            self.assertEqual((preview['card_blur'], preview['card_frost']), (81, 0))
            self.assertNotIn('visual_preview_card_reference', original)
            self.assertEqual(manager.get_card('frosted_glass')['visual_defaults'], {'blur': 50, 'frost': 20})
            thumbnail = next(n for n in ast.walk(MAIN) if isinstance(n, ast.FunctionDef) and n.name == '_scene_visual_thumbnail_renderer_state')
            namespace = dict(json=json)
            exec(compile(ast.Module(body=[thumbnail], type_ignores=[]), 'Production thumbnail state', 'exec'), namespace)
            thumbnail_harness = SimpleNamespace(template_manager=manager, state=OutputState())
            rendered = namespace['_scene_visual_thumbnail_renderer_state'](thumbnail_harness, manager.get_card('frosted_glass'))
            self.assertFalse(rendered['visual_preview_card_reference'])


os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QFormLayout, QGroupBox, QCheckBox, QSlider, QLabel, QComboBox, QSpinBox
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, 'PySide6 is required for the Card Details widget checks')
class GlassCardDetailsUiContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        names = {'_build_card_visual_defaults', '_build_visual_defaults', '_add_visual_default_row', 'values'}
        details = next(n for n in MAIN.body if isinstance(n, ast.ClassDef) and any(isinstance(m, ast.FunctionDef) and m.name == '_build_card_visual_defaults' for m in n.body))
        namespace = dict(globals())
        exec(compile(ast.Module(body=[m for m in details.body if isinstance(m, ast.FunctionDef) and m.name in names], type_ignores=[]), 'Production Details controls', 'exec', flags=FLAGS), namespace)
        cls.harness_type = type('CardDetailsHarness', (), {name: namespace[name] for name in names})

    def build(self, capabilities):
        harness = self.harness_type()
        harness.component = {'package_type': 'card', 'capabilities': capabilities, 'visual_defaults': {'blur': 50, 'frost': 20}}
        harness.translator = type('Translator', (), {'tr': lambda self, key, fallback: fallback})()
        harness.visual_default_widgets = {}; harness.visual_default_labels = {}; harness.visual_defaults_group = None
        harness._connect_visual_default_preview_controls = lambda: None
        harness.metadata_editable = False
        for name in ('title_entry', 'author_entry', 'description_entry', 'keywords_entry', 'enabled_check'):
            setattr(harness, name, None)
        holder = QWidget(); layout = QVBoxLayout(holder); harness._build_visual_defaults(layout)
        return harness, holder

    def test_two_independent_sliders_serialize_zero_and_maximum(self):
        harness, holder = self.build({'blur': True, 'frost': True})
        self.assertEqual(set(harness.visual_default_widgets), {'blur', 'frost'})
        harness.visual_default_widgets['blur'].setValue(0)
        harness.visual_default_widgets['frost'].setValue(100)
        self.assertEqual(harness.values()['visual_defaults'], {'blur': 0, 'frost': 100})
        holder.close()

    def test_ordinary_card_has_no_glass_controls(self):
        harness, holder = self.build({})
        self.assertEqual(harness.visual_default_widgets, {})
        self.assertIsNone(harness.visual_defaults_group)
        holder.close()


if __name__ == '__main__':
    unittest.main()
