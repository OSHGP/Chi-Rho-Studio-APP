"""Library/queue/state color persistence plus production Qt Details controls."""
import ast
import copy
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QWidget, QHBoxLayout, QVBoxLayout,
    QFormLayout, QGroupBox, QComboBox, QLabel, QLineEdit, QPushButton,
    QCheckBox, QSlider, QSpinBox, QColorDialog)
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.queue_visual_settings import capture_queue_visual_settings, apply_queue_visual_settings, store_queue_visual_values
from chi_rho_studio.scene_styles import normalize_scene_style, normalize_presentation_appearance, normalize_background_color
from chi_rho_studio.state import OutputState
from chi_rho_studio.scene_preview import build_scene_preview_state
from chi_rho_studio.theme_data import DEFAULT_THEMES
from chi_rho_studio.scene_visual_thumbnails import scene_visual_is_animated

ROOT=Path(__file__).resolve().parents[1]
BUNDLED=ROOT/'chi_rho_studio/component_packages/bundled'
TREE=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())


class Translator:
    def tr(self,key,default,**values):return default.format(**values)


def compile_nodes(nodes, namespace):
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),
        '<production color controls>','exec'),namespace)


class ColorPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.manager=TemplateManager(self.root,BUNDLED)

    def test_use_theme_retains_custom_color_across_library_reload(self):
        manifest=BUNDLED/'backgrounds/single_color/manifest.json'
        before=manifest.read_bytes()
        self.manager.update_component_visual_defaults('background','single_color',
            {'color_mode':'custom','custom_color':'#2a4b6c'})
        self.manager.update_component_visual_defaults('background','single_color',{'color_mode':'theme'})
        manager=TemplateManager(self.root,BUNDLED)
        defaults=manager.get_background('single_color')['visual_defaults']
        self.assertEqual((defaults['color_mode'],defaults['custom_color']),('theme','#2A4B6C'))
        self.assertEqual(manifest.read_bytes(),before)

    def test_explicit_queue_and_foreign_overrides_do_not_change_host_defaults(self):
        self.manager.update_component_visual_defaults('background','single_color',
            {'color_mode':'custom','custom_color':'#112233'})
        host=self.manager.library_metadata_path.read_bytes()
        item={'scene_background_id':'single_color'}
        capture_queue_visual_settings(self.manager,item)
        portable=json.loads(json.dumps(item))
        store_queue_visual_values(self.manager,portable,'background','single_color',
            {'color_mode':'custom','custom_color':'#AABBCC','card_width':1,'obs_scene':'foreign'})
        style=apply_queue_visual_settings(self.manager,portable,
            normalize_scene_style('bible',{'card_width':82,'background_id':'single_color'}))
        self.assertEqual(style['background_custom_color'],'#AABBCC')
        self.assertEqual(style['card_width'],82)
        self.assertNotIn('obs_scene',portable['scene_visual_settings']['background']['values'])
        self.assertEqual(self.manager.library_metadata_path.read_bytes(),host)
        self.assertEqual(item['scene_visual_settings']['background']['values']['custom_color'],'#112233')

    def test_color_normalization_rejects_css_and_unsupported_modes(self):
        for value in ('red','url(https://invalid/)','#123','#12GG00','var(--secret)'):
            self.assertEqual(normalize_background_color({'custom_color':value})['custom_color'],'#000000')
        self.assertEqual(normalize_background_color({'color_mode':'other'})['color_mode'],'theme')

    def test_live_and_fixed_presentation_state_carry_independent_colors(self):
        state=OutputState()
        style=normalize_scene_style('bible',{'background_color_mode':'custom','background_custom_color':'#112233'})
        state.set_scene_style(style,{'id':'single_color'},{'id':'simple_frame'})
        appearance=normalize_presentation_appearance({'background_mode':'fixed',
            'background_id':'single_color','background_color_mode':'custom','background_custom_color':'#AABBCC'})
        state.set_presentation_appearance(appearance,{'id':'single_color'},{'id':'simple_frame'})
        snapshot=state.snapshot()
        self.assertEqual(snapshot['background_custom_color'],'#112233')
        self.assertEqual(snapshot['presentation_background_custom_color'],'#AABBCC')
        preview=build_scene_preview_state('bible',style,self.manager,Translator(),DEFAULT_THEMES['sanctuary'])
        self.assertEqual(preview['background_color_mode'],'custom')
        self.assertEqual(preview['background_custom_color'],'#112233')

    def test_library_color_projects_into_followed_and_fixed_scene_styles(self):
        self.manager.update_component_visual_defaults('background','single_color',
            {'color_mode':'custom','custom_color':'#345678'})
        names={'_scene_style_with_background_visual_defaults','_presentation_appearance_with_background_visual_defaults',
               '_card_visual_defaults_for_style'}
        namespace=dict(copy=copy,json=json,TemplateManager=TemplateManager,
            normalize_scene_style=normalize_scene_style,normalize_presentation_appearance=normalize_presentation_appearance)
        assignments=[n for n in TREE.body if isinstance(n,ast.Assign) and any(
            isinstance(t,ast.Name) and t.id=='BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in n.targets)]
        compile_nodes(assignments+[n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name in names],namespace)
        scene=namespace['_scene_style_with_background_visual_defaults'](self.manager,'bible',normalize_scene_style('bible',{'background_id':'single_color'}))
        self.assertEqual(scene['background_custom_color'],'#345678')
        fixed=namespace['_presentation_appearance_with_background_visual_defaults'](self.manager,
            {'background_mode':'fixed','background_id':'single_color'})
        self.assertEqual(fixed['background_custom_color'],'#345678')
        followed=namespace['_presentation_appearance_with_background_visual_defaults'](self.manager,
            {'background_mode':'follow','background_id':'single_color','background_custom_color':'#ABCDEF'})
        self.assertEqual(followed['background_custom_color'],'#ABCDEF')


class ColorWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        namespace=dict(globals(),set_technical_text_direction=lambda widget:None)
        picker=next(n for n in TREE.body if isinstance(n,ast.ClassDef) and n.name=='ColorPickerField')
        compile_nodes([picker],namespace)
        cls.Picker=namespace['ColorPickerField']
        original=next(n for n in TREE.body if isinstance(n,ast.ClassDef) and n.name=='ScenePackageDetailsDialog')
        names={'_build_live_preview','_live_preview_state','_schedule_live_preview_update',
            '_build_color_visual_defaults','_refresh_color_visual_defaults',
            '_connect_visual_default_preview_controls','_add_visual_default_row','_select_visual_default_data','values'}
        test_class=ast.ClassDef(name='DetailsControls',bases=[ast.Name(id='QWidget',ctx=ast.Load())],
            keywords=[],body=[n for n in original.body if isinstance(n,ast.FunctionDef) and n.name in names],decorator_list=[])
        compile_nodes([test_class],namespace)
        cls.Controls=namespace['DetailsControls']
        cls.namespace=namespace

    def test_static_color_gets_live_preview_and_publishes_unsaved_color(self):
        class Panel(QWidget):
            def __init__(self, *args, parent=None, **kwargs):
                super().__init__(parent)
                self.updates=[]
            def _ensure_preview(self):
                pass
            def schedule_update(self):
                self.updates.append(self._state_provider('bible'))

        widget=self.Controls();self.addCleanup(widget.close)
        widget.translator=Translator()
        widget.component={'package_type':'background','id':'single_color',
            'capabilities':{'color':True},
            'visual_defaults':{'color_mode':'custom','custom_color':'#123456'}}
        widget.visual_default_widgets={};widget.visual_default_labels={}
        widget.metadata_editable=False
        for key in ('title_entry','author_entry','description_entry','keywords_entry','enabled_check'):
            setattr(widget,key,None)
        widget.live_preview_panel=None
        widget._preview_server=object();widget._preview_cef_manager=object()
        widget._preview_state_provider=lambda component, defaults: dict(defaults)
        cached=[]
        widget._build_cached_visual_preview=lambda layout: cached.append(True)
        layout=QVBoxLayout(widget)
        widget._build_color_visual_defaults(layout)
        with patch.dict(self.namespace, AppearancePreviewPanel=Panel):
            widget._build_live_preview(layout)
        panel=widget.live_preview_panel
        self.assertIsInstance(panel,Panel)
        self.assertFalse(cached)
        widget.visual_default_widgets['custom_color'].setColor('#550e73')
        self.assertEqual(panel.updates[-1]['custom_color'],'#550E73')
        widget.visual_default_widgets['color_mode'].setCurrentIndex(0)
        self.assertEqual(panel.updates[-1]['color_mode'],'theme')
        self.assertEqual(widget.component['visual_defaults']['custom_color'],'#123456')
        self.app.processEvents()

        # Missing services keep the cached fallback; unrelated static visuals
        # still avoid starting CEF.
        widget.live_preview_panel=None
        widget._preview_cef_manager=None
        widget._build_live_preview(layout)
        self.assertEqual(len(cached),1)
        widget._preview_cef_manager=object()
        widget.component={'package_type':'background','id':'transparent','capabilities':{}}
        widget._build_live_preview(layout)
        self.assertEqual(len(cached),2)

    def test_theme_custom_switching_keeps_color_and_schedules_draft_preview(self):
        widget=self.Controls();self.addCleanup(widget.close)
        widget.translator=Translator()
        widget.component={'capabilities':{'color':True},'visual_defaults':{'color_mode':'theme','custom_color':'#123456'}}
        widget.visual_default_widgets={};widget.visual_default_labels={}
        widget.metadata_editable=False
        for key in ('title_entry','author_entry','description_entry','keywords_entry','enabled_check'):
            setattr(widget,key,None)
        updates=[];widget._schedule_live_preview_update=lambda *args:updates.append(True)
        layout=QVBoxLayout(widget);widget._build_color_visual_defaults(layout)
        mode=widget.visual_default_widgets['color_mode'];color=widget.visual_default_widgets['custom_color']
        self.assertFalse(color.isEnabled())
        mode.setCurrentIndex(mode.findData('custom'));self.assertTrue(color.isEnabled())
        color.setColor('#abcdef')
        mode.setCurrentIndex(mode.findData('theme'));self.assertFalse(color.isEnabled())
        self.assertEqual(widget.values()['visual_defaults']['custom_color'],'#ABCDEF')
        self.assertEqual(widget.values()['visual_defaults']['color_mode'],'theme')
        mode.setCurrentIndex(mode.findData('custom'))
        self.assertEqual(color.color(),'#ABCDEF');self.assertGreaterEqual(len(updates),4)


if __name__=='__main__':unittest.main()
