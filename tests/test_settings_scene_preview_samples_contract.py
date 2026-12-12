"""Test draft preview isolation and ready Media sample selection without CEF."""
from __future__ import annotations
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QComboBox
from chi_rho_studio.scene_styles import normalize_scene_style, DEFAULT_THEME_ASSIGNMENTS

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
class MediaLibraryError(Exception):
    pass

def method(name):
    node = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = {'normalize_scene_style': normalize_scene_style, 'MediaLibraryError': MediaLibraryError, 'DEFAULT_THEME_ASSIGNMENTS': DEFAULT_THEME_ASSIGNMENTS}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'main_window.py', 'exec'), ns)
    return ns[name]

class Harness:
    _media_scene_preview_samples = method('_media_scene_preview_samples')
    _apply_media_preview_sample = method('_apply_media_preview_sample')
    _theme_palette_preview_state = method('_theme_palette_preview_state')
    _appearance_preview_state = method('_appearance_preview_state')
    _set_appearance_page = method('_set_appearance_page')

    def __init__(self, items=()):
        self.items = list(items)
        self.translator = SimpleNamespace(tr=lambda key, fallback, **kw: fallback.format(**kw))
        self.media_library = SimpleNamespace(
            list_presentation_items=lambda: self.items,
            source_path=lambda m: SimpleNamespace(is_file=lambda: not m.get('missing', False)),
            source_url=lambda m: '/media/' + m['id'])
        self.template_manager = SimpleNamespace(component_urls=lambda kind, name: {
            'stylesheet_url': '/' + name + '.css', 'fragment_url': '/' + name + '.html',
            'script_url': '', 'capabilities': {}})
        self.theme = {'primary': '#123456'}
        self._draft_theme_for_preview = lambda: dict(self.theme)
        self._scene_assigned_theme_for_preview = lambda kind: dict(self.theme)
        self._appearance_current_page = 'announcement'
        self.scene_style_editors = {'announcement': SimpleNamespace(build_preview_state=lambda theme: {
            'content_type': 'announcement', 'card_width': 41, 'video_mode': 'framed',
            'settings_preview_media_label': 'Media Preview', 'media_kind': 'image'})}

class PreviewTests(unittest.TestCase):
    def test_first_alphabetical_ready_file_for_each_type(self):
        h = Harness([
            {'id':'z','title':'Zebra','kind':'image'},
            {'id':'v','title':'Video','kind':'video'},
            {'id':'missing','title':'AAA','kind':'image','missing':True},
            {'id':'a','title':'apple','kind':'image'},
            {'id':'plain','title':'AAA','kind':'html'},
            {'id':'baked','title':'Baked scene','kind':'html','crs_scene_bake':{}},
        ])
        samples = h._media_scene_preview_samples()
        self.assertEqual({k:v['id'] for k,v in samples.items()}, {'image':'a','video':'v','crs_html':'baked'})

    def test_media_scene_keeps_geometry_and_uses_real_media(self):
        for kind, category in [('image','image'),('video','video'),('html','crs_html')]:
            media = {'id':'one','title':'Sample','kind':kind,'crs_scene_bake':{}}
            h = Harness([media])
            state = h._appearance_preview_state('media_' + category)
            self.assertEqual(state['card_width'],41)
            self.assertEqual(state['media_kind'],kind)
            self.assertEqual(state['media_url'],'/media/one')
            self.assertEqual(state['video_mode'],'framed')
            self.assertNotIn('settings_preview_as_presentation',state)

    def test_removed_sample_and_text_fall_back_to_placeholder(self):
        h = Harness()
        for key in ('media_image','media_video','media_crs_html','media_text'):
            state = h._appearance_preview_state(key)
            self.assertEqual(state['image_url'],'')
            self.assertEqual(state['media_kind'],'image')
            self.assertEqual(state['settings_preview_media_label'],'Media Preview')

    def test_theme_never_reads_scene_or_library(self):
        h = Harness()
        h._appearance_current_page = 'church_theme'
        h.scene_style_editors = {} # No scene editor needed; no calculation side effects.
        h.media_library = None
        state = h._appearance_preview_state('theme_palette')
        self.assertEqual(state['card_size'],'custom')
        self.assertEqual(state['card_position'],'center')
        self.assertEqual((state['card_width'],state['card_height']),(82,78))
        self.assertFalse(state['background_animate'])
        self.assertNotIn('settings_preview_size_warning',state)
        self.assertNotIn('card_auto_height_request_key',state)
        self.assertEqual(len(state['verses']),1)
        self.assertEqual(state['church_theme'],h.theme)
        h.theme['primary']='#ABCDEF'
        self.assertEqual(h._theme_palette_preview_state()['church_theme']['primary'],'#ABCDEF')

    def test_type_dropdown_default_and_session_selection(self):
        app = QApplication.instance() or QApplication([])
        h = Harness([{'id':'one','title':'A long title','kind':'image'},
                     {'id':'two','title':'Z video','kind':'video'}])
        combo = QComboBox()
        config = {}
        def context(title, provider, examples):
            combo.clear()
            for label, key in examples:
                combo.addItem(label,key)
        h.appearance_preview = SimpleNamespace(example_combo=combo, set_context=context,
            configure_fields=lambda **kw: config.update(kw))
        h._appearance_page_indices = {'announcement':0,'church_theme':1}
        h.appearance_center_stack = SimpleNamespace(setCurrentIndex=lambda index: None)
        h._theme_assignments = {}
        h._active_theme = 'sanctuary'
        h._select_appearance_theme_combo = lambda theme: None
        h._theme_selected = lambda: None
        h._refresh_appearance_preview_context_controls = lambda: None
        h._refresh_appearance_image_note = lambda: None
        h._set_appearance_page('announcement')
        self.assertEqual([combo.itemText(i) for i in range(combo.count())],['Text','Video','Image'])
        self.assertEqual(combo.currentData(),'media_video')
        self.assertTrue(config['preview_enabled'])
        combo.setCurrentIndex(0)
        h._appearance_preview_state(combo.currentData())
        h._set_appearance_page('church_theme')
        self.assertEqual(combo.count(),1)
        self.assertFalse(config['preview_enabled'])
        h._set_appearance_page('announcement')
        self.assertEqual(combo.currentData(),'media_text')

    def test_presentation_no_media_behavior_is_preserved(self):
        h = Harness(); state = {}
        h._apply_media_preview_sample(state,None)
        self.assertEqual(state['settings_preview_media_label'],'No Media available')
        self.assertEqual(state['verses'],[])

if __name__ == '__main__':
    unittest.main()
