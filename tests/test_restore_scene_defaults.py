"""Exercise production restore methods with real Qt controls, without CEF."""
import ast
import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QWidget, QComboBox, QSpinBox, QSlider, QCheckBox, QLabel, QPushButton, QLineEdit
from chi_rho_studio.scene_styles import (CONTENT_TYPES, DEFAULT_THEME_ASSIGNMENTS,
    normalize_scene_style, normalize_scene_styles, normalize_presentation_appearance,
    normalize_theme_assignments, scene_scroll_mode)
from chi_rho_studio.theme_data import DEFAULT_THEMES, normalize_theme
from chi_rho_studio.state import OutputState

ROOT=Path(__file__).resolve().parents[1]
TREE=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())

def production_class(original, methods):
    cls=next(n for n in TREE.body if isinstance(n,ast.ClassDef) and n.name==original)
    node=ast.ClassDef(name='Harness',bases=[ast.Name(id='QWidget',ctx=ast.Load())],
        keywords=[],decorator_list=[],body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in methods])
    namespace=dict(globals(),DEFAULT_OBS_TRANSITION='Fade',DEFAULT_OBS_TRANSITION_DURATION=250)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])), '<production restore methods>', 'exec'),namespace)
    return namespace['Harness']

def combo(*values):
    widget=QComboBox()
    for value in values: widget.addItem(str(value),value)
    return widget

class RestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])

    def scene_editor(self, kind):
        cls=production_class('SceneStyleEditor', {'set_values','refresh_components',
            '_settings_scene_visual_state','_preferred_settings_scene_visual_choice',
            '_encode_settings_scene_visual_choice','_decode_settings_scene_visual_choice',
            '_refresh_image_source_controls','_select_data'})
        w=cls();self.addCleanup(w.close)
        w.content_type=kind;w._values=normalize_scene_style(kind,None)
        w._component_background_id='stars';w._component_card_id='frosted_glass'
        w.background_combo=combo('background:stars','background:single_color','background:two_color_gradient','background:gradient','background_image:test','__random__')
        w.card_combo=combo('card:frosted_glass','card:simple_frame','card:rounded_corner','card_image:test','__random__')
        for name, options in {
            'obs_scene_combo':['','Camera'], 'card_position_combo':['top','center','bottom'],
            'card_size_combo':['small','large','automatic'], 'content_anchor_combo':['top','center','bottom'],
            'text_alignment_combo':['left','center','right'], 'background_image_fit_combo':['cover','contain'],
            'card_image_fit_combo':['cover'], 'motion_mode_combo':['scroll','orbital'],
            'video_mode_combo':['framed','fullscreen'], 'video_fit_combo':['contain','cover']}.items():
            setattr(w,name,combo(*options))
        for name in ('card_width_spin','card_height_spin','font_size_spin','line_spacing_spin','motion_angle_spin',
                'motion_speed_slider','motion_travel_slider','background_intensity_slider','background_dim_strength_slider'):
            control=QSpinBox();control.setRange(0,1000);setattr(w,name,control)
        for name in ('card_fill_edge_check','background_animate_check','background_reduced_motion_check','background_auto_dim_check'):
            setattr(w,name,QCheckBox())
        for name in ('background_image_fit_label','card_image_fit_label'):setattr(w,name,QLabel())
        for name in ('background_library_button','card_library_button'):setattr(w,name,QPushButton())
        w._obs_transitions=[];w.obs_transition_field=SimpleNamespace(update_transitions=lambda *args:None)
        for name in ('_refresh_motion_directions','_refresh_motion_controls','_schedule_preview_update','_refresh_card_geometry_controls','_refresh_fullscreen_state'):
            setattr(w,name,lambda:None)
        def populate(control,role):
            wanted=w._preferred_settings_scene_visual_choice(role)
            w._select_data(control,wanted)
        w._populate_settings_scene_visual_combo=populate
        # Real signal callbacks can update the model during restore.
        w.card_position_combo.currentIndexChanged.connect(w._refresh_image_source_controls)
        return w

    def test_restore_replaces_package_image_and_random_selections(self):
        for kind in ('bible','hymn','announcement'):
            for choice in ('package','image','random'):
                with self.subTest(kind=kind,choice=choice):
                    w=self.scene_editor(kind)
                    if choice!='package':
                        w.background_combo.setCurrentIndex(3 if choice=='image' else 4)
                        w.card_combo.setCurrentIndex(3 if choice=='image' else 4)
                    w._verse_mode_content_anchor='bottom'
                    defaults=normalize_scene_style(kind,None)
                    original=copy.deepcopy(defaults)
                    w.set_values(defaults)
                    self.assertEqual(w.background_combo.currentData(),'background:'+defaults['background_id'])
                    self.assertEqual(w.card_combo.currentData(),'card:'+defaults['card_id'])
                    self.assertEqual(w._values['background_source'],'component')
                    self.assertEqual(w._values['card_source'],'component')
                    self.assertEqual(w._verse_mode_content_anchor,defaults['content_anchor'])
                    self.assertEqual(defaults,original)

    def settings(self):
        cls=production_class('SettingsDialog', {'_restore_scene_defaults','_restore_presentation_appearance_defaults',
            '_restore_idle_defaults','_scene_reading_mode','_scene_reading_mode_changed',
            '_presentation_reading_values','_appearance_context_opacity_changed','_appearance_theme_changed',
            '_scene_assigned_theme_for_preview','_idle_preview_state','_select_data',
            '_refresh_appearance_preview_context_controls'})
        w=cls();self.addCleanup(w.close)
        w._scene_styles=normalize_scene_styles(None);w.scene_style_editors={}
        w._theme_assignments=dict(DEFAULT_THEME_ASSIGNMENTS);w._theme_profiles=copy.deepcopy(DEFAULT_THEMES)
        w._appearance_current_page='bible';w._scene_context_opacity=70
        w._presentation_appearance=normalize_presentation_appearance({'scroll_mode':'verse_by_verse','context_opacity':80})
        w.presentation_appearance_editor=SimpleNamespace(_values=copy.deepcopy(w._presentation_appearance))
        w.presentation_appearance_editor.set_values=lambda value:setattr(w.presentation_appearance_editor,'_values',copy.deepcopy(value))
        w.appearance_preview=SimpleNamespace(example_combo=combo('presentation_media','presentation_card'),
            sample_text_combo=combo('hymn','bible'),sample_length_combo=combo('sample','longest'))
        w.hymn_title_page_default_combo=combo('none','title_and_number')
        w.scroll_mode_combo=combo('verse_by_verse','continuous')
        for name in ('_select_appearance_theme_combo','_refresh_appearance_preview_context_controls',
                '_refresh_scene_style_preview_themes','_refresh_continuous_content_anchor_controls',
                '_appearance_preview_changed','_refresh_idle_logo_controls'):
            setattr(w,name,lambda *args:None)
        for name in ('idle_title_entry','idle_subtitle_entry'):setattr(w,name,QLineEdit('Old'))
        for name in ('idle_show_title_check','idle_show_subtitle_check','idle_use_church_logo_check'):setattr(w,name,QCheckBox())
        w.idle_layout_combo=combo('fullscreen_logo','logo_with_text');w.idle_fit_combo=combo('cover','contain')
        w.translator=SimpleNamespace(tr=lambda key,default,**kw:default.format(**kw))
        w._idle_preview_logo_url=lambda:''
        w.template_manager=SimpleNamespace(component_urls=lambda kind,id:{'id':id})
        return w

    def test_restore_scene_resets_opacity_and_retains_other_scene(self):
        w=self.settings()
        for kind in ('bible','hymn'):
            w.scene_style_editors[kind]=self.scene_editor(kind)
        w.scene_style_editors['hymn']._values['scroll_mode']='continuous'
        w._restore_scene_defaults('bible')
        self.assertEqual(w._scene_context_opacity,35)
        self.assertEqual(w._scene_reading_mode('bible'),'continuous')
        self.assertEqual(w._scene_reading_mode('hymn'),'continuous')
        w._restore_scene_defaults('hymn')
        self.assertEqual(w._scene_reading_mode('hymn'),'verse_by_verse')
        self.assertEqual(w.hymn_title_page_default_combo.currentData(),'title_and_number')

    def test_presentation_restore_and_controls_are_independent(self):
        w=self.settings();w._appearance_current_page='presentation'
        w._scene_styles['bible']['scroll_mode']='verse_by_verse'
        scene_before=copy.deepcopy(w._scene_styles)
        w._restore_presentation_appearance_defaults()
        self.assertEqual(w._scene_reading_mode('presentation'),'continuous')
        self.assertEqual(w._presentation_reading_values()['context_opacity'],35)
        self.assertEqual(w.appearance_preview.example_combo.currentData(),'presentation_card')
        self.assertEqual(w.appearance_preview.sample_text_combo.currentData(),'bible')
        w._reading_mode_target='presentation';w._scene_reading_mode_changed()
        w._appearance_context_opacity_changed(55)
        self.assertEqual(w._presentation_reading_values()['scroll_mode'],'verse_by_verse')
        self.assertEqual(w._presentation_reading_values()['context_opacity'],55)
        self.assertEqual(w._scene_styles,scene_before)
        self.assertEqual(w._scene_context_opacity,70)
        reloaded=normalize_presentation_appearance(json.loads(json.dumps(w._presentation_reading_values())))
        self.assertEqual(reloaded['context_opacity'],55)

    def test_idle_theme_changes_preview_and_restores_royal_independently(self):
        w=self.settings();w._appearance_current_page='idle'
        w.theme_combo=combo('sanctuary');w._appearance_theme_changed()
        self.assertEqual(w._theme_assignments['idle'],'sanctuary')
        self.assertEqual(w._theme_assignments['presentation'],'morning_light')
        before=w._idle_preview_state()
        self.assertEqual(before['idle_theme']['background'],DEFAULT_THEMES['sanctuary']['background'])
        w._restore_idle_defaults()
        self.assertEqual(w._theme_assignments['idle'],'royal')
        state=w._idle_preview_state()
        self.assertEqual(state['idle_theme']['background'],DEFAULT_THEMES['royal']['background'])
        self.assertEqual(state['idle_title'],'Welcome')
        self.assertEqual(w._theme_assignments['presentation'],'morning_light')

    def test_shared_controls_switch_without_overwriting_other_pages(self):
        w=self.settings()
        del w._refresh_appearance_preview_context_controls
        panel=w.appearance_preview
        for name in ('scroll_mode_label','context_opacity_label','hymn_title_page_label','sample_length_label'):
            setattr(panel,name,QLabel())
        panel.hymn_title_page_combo=combo('none','title_and_number')
        panel.sample_media_combo=combo('')
        panel.scroll_mode_combo=w.scroll_mode_combo
        panel.context_opacity_spin=QSpinBox();panel.context_opacity_spin.setRange(10,100)
        w.context_opacity_spin=panel.context_opacity_spin
        panel.schedule_update=lambda:None
        panel.example_combo.addItem('Bible','bible')
        panel.example_combo.addItem('Hymn','hymn')
        w.scroll_mode_combo.currentIndexChanged.connect(w._scene_reading_mode_changed)
        w.context_opacity_spin.valueChanged.connect(w._appearance_context_opacity_changed)
        w._select_data(panel.example_combo,'bible')
        w._refresh_appearance_preview_context_controls()
        self.assertEqual(w.scroll_mode_combo.currentData(),'continuous')
        self.assertEqual(w.context_opacity_spin.value(),70)
        w._appearance_current_page='presentation'
        w._select_data(panel.example_combo,'presentation_card')
        w._refresh_appearance_preview_context_controls()
        self.assertEqual(w.scroll_mode_combo.currentData(),'verse_by_verse')
        self.assertEqual(w.context_opacity_spin.value(),80)
        w._select_data(w.scroll_mode_combo,'continuous')
        w.context_opacity_spin.setValue(45)
        w._appearance_current_page='hymn'
        w._select_data(panel.example_combo,'hymn')
        w._refresh_appearance_preview_context_controls()
        self.assertEqual(w.scroll_mode_combo.currentData(),'verse_by_verse')
        self.assertEqual(w.context_opacity_spin.value(),70)
        self.assertEqual(w._scene_reading_mode('presentation'),'continuous')
        self.assertEqual(w._presentation_reading_values()['context_opacity'],45)

    def test_theme_migration_and_runtime_state(self):
        ids=set(DEFAULT_THEMES)
        self.assertEqual(normalize_theme_assignments(None,ids)['idle'],'royal')
        self.assertEqual(normalize_theme_assignments({'presentation':'harvest'},ids)['idle'],'harvest')
        self.assertEqual(normalize_theme_assignments({'presentation':'harvest','idle':'royal'},ids)['idle'],'royal')
        state=OutputState();state.set_scroll_mode('verse_by_verse');state.set_context_opacity(65)
        state.set_idle_theme(DEFAULT_THEMES['royal'])
        state.set_presentation_appearance({'scroll_mode':'continuous','context_opacity':35},{},{})
        snapshot=state.snapshot()
        self.assertEqual(snapshot['scroll_mode'],'verse_by_verse')
        self.assertEqual(snapshot['context_opacity'],65)
        self.assertEqual(snapshot['presentation_scroll_mode'],'continuous')
        self.assertEqual(snapshot['presentation_context_opacity'],35)
        self.assertEqual(snapshot['idle_theme']['background'],DEFAULT_THEMES['royal']['background'])

if __name__=='__main__':unittest.main()
