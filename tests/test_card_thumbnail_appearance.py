import ast
import copy
import importlib.util
from pathlib import Path
import types
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType('thumbnail_test_package')
package.__path__ = [str(ROOT / 'chi_rho_studio')]
sys.modules['thumbnail_test_package'] = package
spec = importlib.util.spec_from_file_location('thumbnail_test_package.thumbnail_helpers', ROOT / 'chi_rho_studio/scene_visual_thumbnails.py')
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)
tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
main = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
method = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == '_scene_visual_thumbnail_renderer_state')
scope = {name: getattr(helpers, name) for name in ('card_thumbnail_appearance', 'card_thumbnail_theme', 'scene_visual_is_animated')}
exec(compile(ast.Module(body=[method], type_ignores=[]), 'thumbnail state builder', 'exec'), scope)


class State:
    def __init__(self, theme): self.saved = {'church_theme': theme, 'font_size': 24, 'card_blur': 0, 'text_theme': 'dark'}
    def clone(self): return copy.deepcopy(self)
    def snapshot(self): return copy.deepcopy(self.saved)
    def set_overlay_visible(self, value): pass
    def set_local_html_preload(self, value): pass
    def set_local_html_memory_block(self, value): pass


class CardThumbnailTests(unittest.TestCase):
    def build(self, theme, component):
        state = State(theme)
        host = types.SimpleNamespace(i18n=types.SimpleNamespace(tr=lambda key, fallback: fallback), state=state, template_manager=types.SimpleNamespace(
            component_urls=lambda kind, identifier: {'id': identifier}))
        result = scope['_scene_visual_thumbnail_renderer_state'](host, component)
        self.assertEqual(state.saved, {'church_theme': theme, 'font_size': 24, 'card_blur': 0, 'text_theme': 'dark'})
        return result

    def test_card_thumbnail_is_independent_of_live_theme_and_saved_defaults(self):
        component = {'package_type': 'card', 'id': 'frosted_glass',
                     'capabilities': {'blur': True, 'frost': True}, 'visual_defaults': {'blur': 0, 'frost': 0}}
        first = self.build({'card_background': '#000000'}, component)
        second = self.build({'card_background': '#FFFFFF'}, component)
        self.assertEqual(first, second)
        self.assertEqual((first['card_blur'], first['card_frost']), (50, 50))
        self.assertTrue(first['visual_thumbnail_card'])
        self.assertEqual(first['text_theme'], 'light')
        self.assertEqual(first['verses'][0]['text'], 'Aa Bb Cc')
        self.assertEqual((first['card_width'], first['card_height']), (82, 78))
        self.assertEqual(first['content_anchor'], 'center')
        self.assertEqual(first['church_theme']['id'], 'still_waters')
        self.assertEqual(first['background_id'], 'gradient')
        self.assertEqual(first['visual_thumbnail_label'], 'Card')
        self.assertEqual(first['visual_thumbnail_background_label'], 'Background')
        self.assertFalse(first['visual_preview_card_reference'])

    def test_creator_overrides_are_bounded_and_cannot_inject_renderer_state(self):
        component = {'capabilities': {'blur': True, 'frost': True},
                     'thumbnail_values': {'blur': -10, 'frost': 999, 'ice_coverage': 7,
                                          'card_width': 1, 'background_script_url': 'outside'}}
        self.assertEqual(helpers.card_thumbnail_appearance(component),
                         {'card_blur': 0, 'card_frost': 100, 'card_ice_coverage': 50})
        for invalid in ('bad', None, float('inf')):
            component['thumbnail_values']['blur'] = invalid
            self.assertEqual(helpers.card_thumbnail_appearance(component)['card_blur'], 50)
        component['thumbnail_values'] = []
        self.assertEqual(helpers.card_thumbnail_appearance(component)['card_frost'], 50)

    def test_background_thumbnail_retains_its_own_defaults(self):
        result = self.build({'background': '#123456'}, {'package_type': 'background', 'id': 'gradient',
            'visual_defaults': {'intensity': 73}, 'capabilities': {}})
        self.assertEqual(result['background_intensity'], 73)
        self.assertEqual(result['church_theme']['id'], 'still_waters')
        self.assertEqual(result['presentation_theme']['id'], 'still_waters')
        other = self.build({'background': '#FFFFFF'}, {'package_type': 'background', 'id': 'gradient',
            'visual_defaults': {'intensity': 73}, 'capabilities': {}})
        self.assertEqual(result, other)
        self.assertNotIn('visual_thumbnail_card', result)
        self.assertFalse(result['visual_thumbnail_background'])
        self.assertEqual(result['visual_thumbnail_label'], '')
        self.assertEqual(result['visual_thumbnail_background_label'], '')

    def test_cache_generation_does_not_reuse_previous_black_card_images(self):
        root = Path('/tmp/thumbnails')
        self.assertIn('v9', helpers.scene_visual_thumbnail_path(root, 'card', 'frosted_glass').parts)
        theme = helpers.card_thumbnail_theme()
        theme['card_background'] = '#000000'
        self.assertNotEqual(helpers.card_thumbnail_theme()['card_background'], '#000000')


if __name__ == '__main__': unittest.main()
