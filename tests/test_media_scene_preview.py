"""Production Media Scene selection/fallback contracts, without launching Qt/CEF."""
import ast
import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Callable
import unittest
from unittest.mock import Mock

ROOT = Path(os.environ.get('CRS_MEDIA_PREVIEW_ROOT', Path(__file__).resolve().parents[1]))
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))


class MediaLibraryError(Exception):
    pass


def extracted(class_name, names):
    owner = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    methods = [n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in methods} == names
    node = ast.ClassDef(name='Harness', bases=[], keywords=[], body=methods, decorator_list=[])
    namespace = {'Callable':Callable, 'MediaLibraryError':MediaLibraryError,
                 'DEFAULT_THEME_ASSIGNMENTS':{'announcement':'sanctuary','text':'sanctuary'}}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                 '<production methods>', 'exec'), namespace)
    return namespace['Harness']


Settings = extracted('SettingsDialog', {'_set_appearance_page', '_appearance_preview_state',
    '_media_scene_preview_samples', '_apply_media_preview_sample'})
Panel = extracted('AppearancePreviewPanel', {'set_context', 'configure_fields'})


class Combo:
    """Minimal selection model; the production panel populates it."""
    def __init__(self): self.items, self.index, self.enabled = [], -1, True
    def currentData(self): return self.items[self.index][1] if 0 <= self.index < len(self.items) else None
    def blockSignals(self, value): return False
    def clear(self): self.items, self.index = [], -1
    def addItem(self, label, data):
        self.items.append((label, data))
        if self.index < 0: self.index = 0
    def findData(self, data): return next((i for i, item in enumerate(self.items) if item[1] == data), -1)
    def setCurrentIndex(self, index): self.index = index
    def setEnabled(self, enabled): self.enabled = bool(enabled)


def harness(samples=None, choice=''):
    w = Settings()
    w.translator = SimpleNamespace(tr=lambda key, fallback, **values:fallback.format(**values))
    w._appearance_page_indices = {'announcement':0, 'text':1}
    w._ensure_appearance_editor = Mock()
    w.appearance_center_stack = Mock()
    w._theme_assignments = {'announcement':'sanctuary','text':'sanctuary'}
    w._select_appearance_theme_combo = Mock()
    w._refresh_appearance_preview_context_controls = Mock()
    w._refresh_appearance_image_note = Mock()
    w._scene_assigned_theme_for_preview = Mock(return_value={'id':'sanctuary'})
    w._media_scene_preview_choice = choice
    w._media_scene_preview_samples = Mock(return_value=samples or {})
    # Include stale media data to verify that fallback clears every source.
    seed = {'content_type':'announcement', 'card_width':82, 'video_fit':'contain',
            'reference':'old', 'translation':'old', 'verses':[{'text':'old'}],
            'media_kind':'html', 'media_url':'old', 'image_url':'old', 'video_url':'old', 'html_url':'old'}
    w.scene_style_editors = {'announcement':SimpleNamespace(
        build_preview_state=Mock(side_effect=lambda theme:copy.deepcopy(seed)))}
    panel = Panel()
    panel.example_combo = Combo()
    for name in ('context_label','example_label','active_theme_label','sample_text_label',
                 'sample_text_combo','sample_media_label','sample_media_combo'):
        setattr(panel, name, Mock())
    panel.activate = Mock()
    w.appearance_preview = panel
    w._set_appearance_page('announcement')
    return w


class MediaPreviewTests(unittest.TestCase):
    def assert_placeholder(self, state):
        self.assertEqual(state['media_kind'], 'image')
        for key in ('media_url','image_url','video_url','html_url','reference','translation'):
            self.assertEqual(state[key], '')
        self.assertEqual(state['verses'], [])
        self.assertEqual(state['settings_preview_media_label'], 'No Media available')
        self.assertEqual(state['card_width'], 82)

    def test_dropdown_contains_only_three_media_types_even_with_empty_library(self):
        w = harness()
        self.assertEqual(w.appearance_preview.example_combo.items,
                         [('CRS HTML','media_crs_html'),('Video','media_video'),('Image','media_image')])
        self.assertTrue(w.appearance_preview.example_combo.enabled)

    def test_initial_selection_prefers_a_ready_sample_and_repairs_old_text_choice(self):
        for samples, expected in [({},'media_crs_html'), ({'image':{}},'media_image'),
                                  ({'video':{},'image':{}},'media_video'),
                                  ({'crs_html':{},'video':{}},'media_crs_html')]:
            with self.subTest(samples=samples):
                w = harness(samples, choice='media_text')
                self.assertEqual(w.appearance_preview.example_combo.currentData(), expected)

    def test_selected_missing_type_stays_selected_and_uses_placeholder(self):
        for kind in ('crs_html','video','image'):
            with self.subTest(kind=kind):
                w = harness({'image':{}}, choice='media_'+kind)
                self.assertEqual(w.appearance_preview.example_combo.currentData(), 'media_'+kind)
                self.assert_placeholder(w._appearance_preview_state('media_'+kind))
                self.assertEqual(w._media_scene_preview_choice, 'media_'+kind)

    def test_usable_samples_render_their_actual_kind_and_clear_other_urls(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/'sample'
            source.touch()
            for key, kind, url_key in [('crs_html','html','html_url'), ('video','video','video_url'),
                                       ('image','image','image_url')]:
                media = {'kind':kind, 'title':'Sample'}
                w = harness({key:media})
                w.media_library = SimpleNamespace(source_path=lambda m:source,
                                                  source_url=lambda m:'/user-assets/sample')
                state = w._appearance_preview_state('media_'+key)
                self.assertEqual(state['media_kind'], kind)
                self.assertEqual(state[url_key], '/user-assets/sample')
                self.assertEqual(state['reference'], 'Sample')
                self.assertEqual(state['settings_preview_media_label'], 'Sample')
                for other in {'image_url','video_url','html_url'} - {url_key}:
                    self.assertEqual(state[other], '')

    def test_removed_sample_and_library_error_both_clear_stale_media(self):
        media = {'kind':'video','title':'Removed'}
        for source_path in (Mock(return_value=Path('/definitely-missing-crs-sample')),
                            Mock(side_effect=MediaLibraryError('removed'))):
            w = harness({'video':media})
            w.media_library = SimpleNamespace(source_path=source_path, source_url=Mock())
            self.assert_placeholder(w._appearance_preview_state('media_video'))
            w.media_library.source_url.assert_not_called()

    def test_empty_resolved_url_also_uses_placeholder(self):
        with tempfile.TemporaryDirectory() as directory:
            media = {'kind':'html','title':'Unavailable URL'}
            w = harness({'crs_html':media})
            w.media_library = SimpleNamespace(source_path=lambda m:Path(directory), source_url=lambda m:'')
            # A file is required, even when the directory exists.
            self.assert_placeholder(w._appearance_preview_state('media_crs_html'))
            source = Path(directory)/'sample.html'; source.touch()
            w.media_library.source_path = lambda m:source
            self.assert_placeholder(w._appearance_preview_state('media_crs_html'))

    def test_choice_survives_leaving_and_returning_to_media_scene(self):
        w = harness(choice='media_video')
        w._appearance_preview_state('media_video')
        w._set_appearance_page('text')
        self.assertEqual(w.appearance_preview.example_combo.items, [('Text','text')])
        self.assertFalse(w.appearance_preview.example_combo.enabled)
        w._set_appearance_page('announcement')
        self.assertEqual(w.appearance_preview.example_combo.currentData(), 'media_video')

    def test_sample_discovery_excludes_missing_and_non_crs_html_files(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/'ready'; source.touch()
            items = [{'id':'ordinary','kind':'html','title':'A'},
                     {'id':'missing','kind':'video','title':'B'},
                     {'id':'ready','kind':'video','title':'C'},
                     {'id':'crs','kind':'html','title':'D','crs_scene_bake':{}},
                     {'id':'image','kind':'image','title':'E'}]
            w = Settings()
            w.media_library = SimpleNamespace(list_presentation_items=lambda:items,
                source_path=lambda m:Path(directory)/'missing' if m['id']=='missing' else source)
            result = w._media_scene_preview_samples()
            self.assertEqual(set(result), {'video','crs_html','image'})
            self.assertEqual(result['video']['id'], 'ready')


if __name__ == '__main__':
    unittest.main()
