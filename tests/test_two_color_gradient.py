"""Real library/state persistence and production Qt Details controls."""
import ast
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QFormLayout,
    QGroupBox, QComboBox, QLabel, QSpinBox, QSlider, QCheckBox)
from chi_rho_studio.two_color_gradient import normalize_two_color_gradient
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.scene_styles import normalize_scene_style, normalize_presentation_appearance
from chi_rho_studio.queue_visual_settings import capture_queue_visual_settings, apply_queue_visual_settings, store_queue_visual_values
from chi_rho_studio.state import OutputState
from chi_rho_studio.scene_preview import build_scene_preview_state
from chi_rho_studio.scene_visual_thumbnails import scene_visual_is_animated
from chi_rho_studio.theme_data import DEFAULT_THEMES

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())


class GradientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manager = TemplateManager(Path(self.temp.name), ROOT/'chi_rho_studio/component_packages/bundled')

    def test_new_default_preserves_existing_selections_and_theme_colors(self):
        self.assertEqual(normalize_scene_style('bible', None)['background_id'], 'two_color_gradient')
        for selected in ('single_color', 'transparent', 'gradient', 'stars'):
            self.assertEqual(normalize_scene_style('bible', {'background_id': selected})['background_id'], selected)
        component = self.manager.get_background('two_color_gradient')
        self.assertFalse(component['visual_defaults']['animate'])
        self.assertFalse(component['capabilities']['animation'])
        self.assertEqual(component['visual_defaults']['gradient_angle'], 135)
        theme = dict(DEFAULT_THEMES['sanctuary'], background='#112233', background_alt='#FFAACC')
        translator = type('Translator', (), {'tr': lambda self, key, default: default})()
        preview = build_scene_preview_state('bible', normalize_scene_style('bible', None), self.manager, translator, theme)
        self.assertEqual(preview['background_id'], 'two_color_gradient')
        self.assertEqual(preview['church_theme']['background_alt'], '#FFAACC')

    def test_library_reload_queue_and_fixed_presentation_keep_controls(self):
        values = dict(gradient_style='radial', gradient_angle=270, gradient_center_x=20, gradient_center_y=80)
        self.manager.update_component_visual_defaults('background', 'two_color_gradient', values)
        manager = TemplateManager(Path(self.temp.name), ROOT/'chi_rho_studio/component_packages/bundled')
        for key, value in values.items():
            self.assertEqual(manager.get_background('two_color_gradient')['visual_defaults'][key], value)
        item = {'scene_background_id': 'two_color_gradient'}
        capture_queue_visual_settings(manager, item)
        portable = json.loads(json.dumps(item))
        before = manager.library_metadata_path.read_bytes()
        store_queue_visual_values(manager, portable, 'background', 'two_color_gradient', dict(values, gradient_center_x=70))
        style = apply_queue_visual_settings(manager, portable, normalize_scene_style('bible', None))
        self.assertEqual(style['background_gradient_center_x'], 70)
        self.assertEqual(manager.library_metadata_path.read_bytes(), before)
        state = OutputState()
        state.set_scene_style(style, manager.component_urls('background', 'two_color_gradient'),
            manager.component_urls('card', 'simple_frame'))
        state.set_presentation_appearance(dict(style, background_mode='fixed'),
            manager.component_urls('background', 'two_color_gradient'), manager.component_urls('card', 'plain_panel'))
        snapshot = state.snapshot()
        self.assertEqual(snapshot['background_gradient_center_x'], 70)
        self.assertEqual(snapshot['presentation_background_gradient_center_y'], 80)
        self.assertEqual(snapshot['presentation_background_gradient_style'], 'radial')

    def test_invalid_controls_are_bounded(self):
        self.assertEqual(normalize_two_color_gradient(dict(gradient_style='script', gradient_angle=float('nan'),
            gradient_center_x=-200, gradient_center_y=900)), dict(gradient_style='linear', gradient_angle=135,
            gradient_center_x=0, gradient_center_y=100))

    def test_details_defaults_reach_scene_and_fixed_but_not_follow_override(self):
        self.manager.update_component_visual_defaults('background', 'two_color_gradient',
            dict(gradient_style='radial', gradient_center_x=17))
        names={'_scene_style_with_background_visual_defaults', '_presentation_appearance_with_background_visual_defaults',
               '_card_visual_defaults_for_style'}
        nodes=[n for n in TREE.body if isinstance(n,ast.Assign) and any(
            isinstance(t,ast.Name) and t.id=='BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in n.targets)]
        nodes += [n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name in names]
        namespace=dict(globals())
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])), '<production defaults>', 'exec'),namespace)
        scene=namespace['_scene_style_with_background_visual_defaults'](self.manager,'bible',normalize_scene_style('bible',None))
        self.assertEqual(scene['background_gradient_center_x'],17)
        fixed=namespace['_presentation_appearance_with_background_visual_defaults'](self.manager,
            {'background_mode':'fixed','background_id':'two_color_gradient'})
        self.assertEqual(fixed['background_gradient_style'],'radial')
        followed=namespace['_presentation_appearance_with_background_visual_defaults'](self.manager,
            {'background_mode':'follow','background_id':'two_color_gradient','background_gradient_center_x':72})
        self.assertEqual(followed['background_gradient_center_x'],72)


class GradientDetailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        original = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name=='ScenePackageDetailsDialog')
        names = {'_build_gradient_visual_defaults', '_refresh_gradient_visual_defaults',
            '_select_visual_default_data', '_add_visual_default_row', '_connect_visual_default_preview_controls',
            '_build_live_preview', '_live_preview_state', '_schedule_live_preview_update', 'values'}
        node = ast.ClassDef(name='Controls', bases=[ast.Name(id='QWidget',ctx=ast.Load())], keywords=[],
            decorator_list=[], body=[n for n in original.body if isinstance(n,ast.FunctionDef) and n.name in names])
        cls.namespace = dict(globals(), ColorPickerField=QWidget)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])), '<production Details>', 'exec'), cls.namespace)
        cls.Controls = cls.namespace['Controls']

    def test_visibility_draft_preview_and_saved_values(self):
        class Translator:
            def tr(self, key, default): return default
        class Panel(QWidget):
            def __init__(self, *args, parent=None, **kwargs): super().__init__(parent); self.updates=[]
            def _ensure_preview(self): pass
            def schedule_update(self): self.updates.append(self._state_provider('bible'))
        self.namespace['AppearancePreviewPanel'] = Panel
        w = self.Controls(); self.addCleanup(w.close)
        w.translator=Translator()
        w.component={'id':'two_color_gradient', 'built_in':True, 'package_type':'background',
            'capabilities':{}, 'visual_defaults':{'gradient_style':'linear','gradient_angle':135,'gradient_center_x':50,'gradient_center_y':50}}
        original=copy.deepcopy(w.component)
        w.visual_default_widgets={};w.visual_default_labels={};w.metadata_editable=False
        for name in ('title_entry','author_entry','description_entry','keywords_entry','enabled_check'): setattr(w,name,None)
        w.live_preview_panel=None;w._preview_server=object();w._preview_cef_manager=object()
        w._preview_state_provider=lambda component, values: values
        w._build_cached_visual_preview=lambda layout: self.fail('Static adjustable gradient must get a live preview')
        layout=QVBoxLayout(w);w._build_gradient_visual_defaults(layout);w._build_live_preview(layout)
        controls=w.visual_default_widgets
        self.assertFalse(controls['gradient_angle'].isHidden())
        self.assertTrue(controls['gradient_center_x'].isHidden())
        controls['gradient_style'].setCurrentIndex(1)
        self.assertTrue(controls['gradient_angle'].isHidden())
        self.assertFalse(controls['gradient_center_x'].isHidden())
        controls['gradient_center_x'].setValue(23)
        self.assertEqual(w.live_preview_panel.updates[-1]['gradient_center_x'],23)
        self.assertEqual(w.values()['visual_defaults']['gradient_style'],'radial')
        controls['gradient_style'].setCurrentIndex(0)
        self.assertEqual(w.values()['visual_defaults']['gradient_center_x'],23)
        self.assertEqual(w.component,original)  # Cancel/close have not written the draft.
        self.app.processEvents()


if __name__=='__main__': unittest.main()
