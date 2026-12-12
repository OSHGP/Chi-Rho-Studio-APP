"""First-run choices, preserved workspaces, and independent Scene reading modes."""
import ast
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget, QComboBox, QLabel, QSpinBox

from chi_rho_studio.scene_styles import (
    DEFAULT_THEME_ASSIGNMENTS, normalize_scene_styles,
    normalize_presentation_appearance, scene_scroll_mode,
)

ROOT = Path(__file__).resolve().parents[1]


class DefaultsTests(unittest.TestCase):
    def test_first_run_defaults_do_not_require_a_camera(self):
        for legacy in (None, {'background_id': None, 'card_id': None}):
            styles = normalize_scene_styles(None, legacy)
            bible = styles['bible']
            self.assertEqual((bible['background_id'], bible['card_id'], bible['card_size'],
                              bible['card_position'], bible['text_alignment']),
                             ('two_color_gradient', 'simple_frame', 'large', 'center', 'left'))
            self.assertEqual(scene_scroll_mode('bible', styles), 'continuous')
            self.assertEqual(scene_scroll_mode('hymn', styles), 'verse_by_verse')
            self.assertEqual(styles['hymn']['hymn_title_page_mode'], 'title_and_number')
            self.assertEqual(styles['hymn']['card_id'], 'rounded_corner')
            for kind in ('hymn', 'announcement'):
                self.assertEqual(styles[kind]['background_id'], 'gradient')
                self.assertTrue(styles[kind]['background_animate'])
            self.assertEqual(styles['announcement']['video_fit'], 'contain')
            self.assertEqual(styles['announcement']['video_mode'], 'fullscreen')
        presentation = normalize_presentation_appearance(None)
        self.assertEqual((presentation['background_mode'], presentation['card_mode'],
                          presentation['card_size']), ('follow', 'follow', 'large'))
        self.assertEqual(DEFAULT_THEME_ASSIGNMENTS, dict(bible='sanctuary', hymn='royal',
            announcement='still_waters', presentation='morning_light', idle='royal'))

    def test_existing_layout_title_and_shared_reading_choices_are_preserved(self):
        saved = {'bible': {'background_id': 'transparent', 'card_position': 'top',
                           'card_size': 'automatic', 'card_width': 100},
                 'hymn': {'hymn_title_page_mode': 'none'}}
        before = copy.deepcopy(saved)
        for mode in ('continuous', 'verse_by_verse'):
            styles = normalize_scene_styles(saved, scroll_mode=mode)
            for kind in ('bible', 'hymn'):
                self.assertEqual(styles[kind]['scroll_mode'], mode)
            for key, value in saved['bible'].items():
                self.assertEqual(styles['bible'][key], value)
            self.assertEqual(styles['hymn']['hymn_title_page_mode'], 'none')
        self.assertEqual(saved, before)

    def test_explicit_scene_modes_survive_save_and_reload(self):
        styles = normalize_scene_styles(None)
        styles['bible']['scroll_mode'] = 'verse_by_verse'
        styles['hymn']['scroll_mode'] = 'continuous'
        reloaded = normalize_scene_styles(styles, scroll_mode='verse_by_verse')
        self.assertEqual(scene_scroll_mode('bible', reloaded), 'verse_by_verse')
        self.assertEqual(scene_scroll_mode('hymn', reloaded), 'continuous')

    def test_runtime_take_mode_and_stacked_parallel_override(self):
        tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                      and n.name == '_render_queue_item_into_state')
        # Execute the actual mode-selection block without starting output/CEF.
        start = next(i for i,n in enumerate(method.body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'effective_scroll_mode' for t in n.targets))
        block = ast.Module(body=method.body[start:start+3], type_ignores=[])
        styles = normalize_scene_styles(None)
        for kind, parallel, layout, expected in [('bible',False,'stacked','continuous'),
                ('hymn',False,'stacked','verse_by_verse'),
                ('bible',True,'stacked','verse_by_verse'),('bible',True,'side_by_side','continuous')]:
            calls=[]
            namespace=dict(self=SimpleNamespace(scene_styles=styles,scroll_mode='continuous'),
                style_type=kind, content_type=kind, effective_parallel=parallel,
                parallel_layout=layout, scene_scroll_mode=scene_scroll_mode,
                target_state=SimpleNamespace(set_scroll_mode=calls.append))
            exec(compile(ast.fix_missing_locations(block),'<production reading mode>','exec'),namespace)
            self.assertEqual(calls,[expected])


class ReadingModeWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_existing_selector_tracks_each_scene_and_content_anchor(self):
        tree=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
        settings=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SettingsDialog')
        names={'_scene_reading_mode','_scene_reading_mode_changed',
               '_refresh_continuous_content_anchor_controls','_refresh_appearance_preview_context_controls'}
        node=ast.ClassDef(name='ReadingControls',bases=[ast.Name(id='QWidget',ctx=ast.Load())],
            keywords=[],decorator_list=[],body=[n for n in settings.body if isinstance(n,ast.FunctionDef) and n.name in names])
        namespace=dict(QWidget=QWidget,scene_scroll_mode=scene_scroll_mode)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'<production reading controls>','exec'),namespace)
        shell=namespace['ReadingControls']();self.addCleanup(shell.close)
        shell.translator=SimpleNamespace(tr=lambda key,default,**values:default.format(**values))
        shell._scene_styles=normalize_scene_styles(None)
        shell._appearance_current_page='bible'
        shell.scene_style_editors={}
        for kind in ('bible','hymn'):
            values=copy.deepcopy(shell._scene_styles[kind]);anchor=QComboBox()
            anchor.addItem('Top','top');anchor.addItem('Center','center')
            editor=SimpleNamespace(_values=values,content_anchor_combo=anchor,values=lambda values=values:values)
            shell.scene_style_editors[kind]=editor
        panel=SimpleNamespace(schedule_update=lambda:None)
        for name in ('scroll_mode_label','context_opacity_label','hymn_title_page_label','sample_length_label'):
            setattr(panel,name,QLabel())
        for name in ('scroll_mode_combo','hymn_title_page_combo','example_combo','sample_text_combo','sample_media_combo','sample_length_combo'):
            setattr(panel,name,QComboBox())
        panel.scroll_mode_combo.addItem('Continuous','continuous');panel.scroll_mode_combo.addItem('Verse by Verse','verse_by_verse')
        panel.example_combo.addItem('Bible','bible');panel.example_combo.addItem('Hymn','hymn')
        panel.sample_length_combo.addItems(['Sample','Longest']);panel.context_opacity_spin=QSpinBox()
        shell.appearance_preview=panel;shell.scroll_mode_combo=panel.scroll_mode_combo;shell.context_opacity_spin=panel.context_opacity_spin
        shell._select_data=lambda combo,value:combo.setCurrentIndex(combo.findData(value))
        shell.scroll_mode_combo.currentIndexChanged.connect(shell._scene_reading_mode_changed)
        shell._refresh_appearance_preview_context_controls()
        self.assertEqual(shell.scroll_mode_combo.currentData(),'continuous')
        self.assertFalse(shell.scene_style_editors['bible'].content_anchor_combo.isEnabled())
        self.assertTrue(shell.scene_style_editors['hymn'].content_anchor_combo.isEnabled())
        shell.scroll_mode_combo.setCurrentIndex(1)
        shell._appearance_current_page='hymn';panel.example_combo.setCurrentIndex(1)
        shell._refresh_appearance_preview_context_controls()
        self.assertEqual(shell.scroll_mode_combo.currentData(),'verse_by_verse')
        shell.scroll_mode_combo.setCurrentIndex(0)
        self.assertEqual(shell._scene_reading_mode('bible'),'verse_by_verse')
        self.assertEqual(shell._scene_reading_mode('hymn'),'continuous')
        shell._appearance_current_page='bible';panel.example_combo.setCurrentIndex(0)
        shell._refresh_appearance_preview_context_controls()
        self.assertEqual(shell.scroll_mode_combo.currentData(),'verse_by_verse')


if __name__ == '__main__':
    unittest.main()
