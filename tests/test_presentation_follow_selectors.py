"""Real Qt selectors and production state, without starting CEF or a service."""
from __future__ import annotations
import ast
import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QApplication, QWidget, QComboBox, QVBoxLayout,
    QFormLayout, QGroupBox, QLabel, QCheckBox, QSlider, QSpinBox)
from chi_rho_studio.scene_styles import normalize_presentation_appearance, normalize_theme_assignments, DEFAULT_THEME_ASSIGNMENTS
from chi_rho_studio.theme_data import DEFAULT_THEMES
from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())

def extract(name, methods=None):
    node = copy.deepcopy(next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == name))
    if methods is not None:
        node.body = [n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in methods]
        node.bases = [ast.Name(id='QWidget', ctx=ast.Load())]
    ns = dict(globals())
    ns.update(_configure_long_settings_combo=lambda *a: None,
        _install_scene_image_thumbnail_tooltip=lambda *a: None,
        _set_scene_image_combo_preview=lambda *a: None,
        _scene_visual_hover_preview_path=lambda *a: None,
        localized_scene_component_text=lambda tr, visual, field: visual.get(field, visual['id']),
        scene_visual_is_animated=lambda visual: visual.get('animated', False),
        _presentation_appearance_with_background_visual_defaults=lambda manager, values: values,
        _visual_image_fit_combo=image_fit)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), node], type_ignores=[])), '<production selectors>', 'exec'), ns)
    return ns[name]

def image_fit(translator, value, **kw):
    combo = QComboBox()
    for fit in ('contain', 'cover', 'stretch'): combo.addItem(fit, fit)
    combo.setCurrentIndex(combo.findData(value))
    return combo

SceneStyleEditor = extract('SceneStyleEditor', {'_select_data', '_encode_settings_scene_visual_choice',
    '_decode_settings_scene_visual_choice', '_settings_scene_visual_group', '_add_settings_scene_visual_group_header'})
Editor = extract('PresentationAppearanceEditor')
Settings = extract('SettingsDialog', {'_populate_appearance_theme_combo', '_select_appearance_theme_combo', '_appearance_theme_changed'})

class SelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def editor(self, values=None):
        def visuals(role):
            ids = ('plain_panel', 'simple_frame', 'none') if role == 'card' else ('gradient', 'two_color_gradient', 'transparent')
            return [dict(id=i, package_type=role, animated=i == 'gradient') for i in ids] + [dict(id='photo', package_type=role+'_image')]
        manager = SimpleNamespace(list_scene_visuals=visuals, get_background=lambda id: {'capabilities': {}})
        return Editor(values or {}, manager, SimpleNamespace(tr=lambda key, fallback: fallback))

    def choose(self, combo, value):
        index = combo.findData(value)
        self.assertGreaterEqual(index, 0)
        combo.setCurrentIndex(index)

    def test_existing_fixed_and_follow_settings_roundtrip(self):
        for card_mode in ('fixed', 'follow'):
            for background_mode in ('fixed', 'follow'):
                original = normalize_presentation_appearance(dict(card_mode=card_mode, card_id='simple_frame', background_mode=background_mode, background_id='two_color_gradient'))
                widget = self.editor(original)
                self.assertEqual(widget.card_combo.itemData(0), 'follow')
                self.assertEqual(widget.background_combo.itemData(0), 'follow')
                self.assertEqual(widget.values(), original)
                self.assertFalse(hasattr(widget, 'card_mode_combo'))
                self.assertFalse(hasattr(widget, 'background_mode_combo'))
                widget.close()

    def test_independent_follow_fixed_and_library_refresh(self):
        widget = self.editor()
        self.choose(widget.card_combo, 'card:simple_frame')
        self.choose(widget.background_combo, 'background:transparent')
        self.choose(widget.card_combo, 'follow')
        self.assertEqual(widget.values()['background_mode'], 'fixed')
        self.assertEqual(widget.values()['background_id'], 'transparent')
        widget.refresh_components()
        self.assertEqual(widget.card_combo.currentData(), 'follow')
        self.assertTrue(widget.card_combo.isEnabled())
        self.choose(widget.card_combo, 'card:none')
        self.choose(widget.background_combo, 'follow')
        self.assertEqual(widget.values()['card_mode'], 'fixed')
        self.assertEqual(widget.values()['card_id'], 'none')
        widget.close()

    def test_images_survive_follow_save_reopen_and_restore(self):
        widget = self.editor()
        self.choose(widget.card_combo, 'card_image:photo')
        self.choose(widget.background_combo, 'background_image:photo')
        self.assertFalse(widget.card_image_fit_combo.isHidden())
        self.choose(widget.card_combo, 'follow')
        self.choose(widget.background_combo, 'follow')
        self.assertTrue(widget.card_image_fit_combo.isHidden())
        saved = json.loads(json.dumps(widget.values()))
        self.assertEqual(saved['card_source'], 'image')
        self.assertEqual(saved['background_source'], 'image')
        reopened = self.editor(saved)
        self.assertEqual(reopened.values(), saved)
        restored = normalize_presentation_appearance({'card_mode': 'fixed', 'background_mode': 'fixed'})
        reopened.set_values(restored)
        self.assertEqual(reopened.values(), restored)
        widget.close(); reopened.close()

    def test_theme_option_only_on_presentation_and_preserves_other_assignments(self):
        widget = Settings()
        widget.theme_combo = QComboBox()
        widget.translator = SimpleNamespace(tr=lambda key, fallback: fallback)
        widget._theme_profiles = copy.deepcopy(DEFAULT_THEMES)
        widget._theme_assignments = dict(DEFAULT_THEME_ASSIGNMENTS)
        widget._theme_display_name = lambda key, theme: theme['name']
        widget._refresh_scene_style_preview_themes = lambda: None
        widget._appearance_preview_changed = lambda: None
        widget._appearance_current_page = 'presentation'
        widget._select_appearance_theme_combo('morning_light')
        self.assertEqual(widget.theme_combo.currentData(), 'morning_light')
        self.assertEqual(widget.theme_combo.itemData(0), '__follow_scene_style__')
        self.choose(widget.theme_combo, '__follow_scene_style__'); widget._appearance_theme_changed()
        expected = dict(DEFAULT_THEME_ASSIGNMENTS, presentation='__follow_scene_style__')
        self.assertEqual(widget._theme_assignments, expected)
        self.assertEqual(normalize_theme_assignments(json.loads(json.dumps(expected)), set(DEFAULT_THEMES)), expected)
        widget._appearance_current_page = 'bible'
        widget._select_appearance_theme_combo('sanctuary')
        self.assertEqual(widget.theme_combo.findData('__follow_scene_style__'), -1)
        widget.close()

    def test_live_scene_and_settings_apply_calls_accept_follow_assignment(self):
        main = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
        calls = [n for n in ast.walk(main) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute) and n.func.attr == 'set_presentation_theme']
        self.assertEqual(len(calls), 2)
        for selected in ('__follow_scene_style__', 'royal', 'missing'):
            for call in calls:
                state = OutputState()
                owner = SimpleNamespace(theme_profiles=DEFAULT_THEMES,
                    theme_assignments={'presentation': selected}, state=state)
                module = ast.Module(body=[ast.Expr(value=copy.deepcopy(call))], type_ignores=[])
                exec(compile(ast.fix_missing_locations(module), '<production theme delivery>', 'exec'),
                     dict(self=owner, target_state=state, DEFAULT_THEMES=DEFAULT_THEMES))
                result = state.snapshot()
                self.assertEqual(result['presentation_theme_mode'],
                    'follow' if selected == '__follow_scene_style__' else 'fixed')
                self.assertEqual(result['presentation_theme']['id'],
                    'royal' if selected == 'royal' else 'morning_light')

    def test_state_theme_mode_and_clone_independence(self):
        state = OutputState()
        self.assertEqual(state.snapshot()['presentation_theme_mode'], 'fixed')
        state.set_presentation_theme(DEFAULT_THEMES['royal'], follow_scene=True)
        self.assertEqual(state.snapshot()['presentation_theme_mode'], 'follow')
        cloned = state.clone()
        state.set_presentation_theme(DEFAULT_THEMES['morning_light'])
        self.assertEqual(cloned.snapshot()['presentation_theme_mode'], 'follow')
        self.assertEqual(state.snapshot()['presentation_theme_mode'], 'fixed')
        malformed = normalize_theme_assignments({'bible': '__follow_scene_style__', 'presentation': 'missing'}, set(DEFAULT_THEMES))
        self.assertEqual(malformed['bible'], DEFAULT_THEME_ASSIGNMENTS['bible'])
        self.assertEqual(malformed['presentation'], DEFAULT_THEME_ASSIGNMENTS['presentation'])

if __name__ == '__main__': unittest.main()
