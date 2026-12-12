"""Exercise the production Card Details state builder without opening Settings."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
NODE = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)
            and n.name == 'details_preview_state' and n.args.args[0].arg == 'component')


class CardSampleTests(unittest.TestCase):
    def builder(self, labels=None):
        labels = labels or {}
        base = {'content_type': 'bible', 'overlay_visible': True}
        owner = SimpleNamespace(
            _scene_assigned_theme_for_preview=lambda kind: {'name': 'Theme'},
            _settings_details_preview_state=lambda kind, theme: dict(base),
            template_manager=SimpleNamespace(component_urls=lambda kind, identity: {'id': identity}),
            translator=SimpleNamespace(tr=lambda key, default: labels.get(key, default)))
        env = dict(self=owner, json=json)
        exec(compile(ast.Module(body=[NODE], type_ignores=[]), '<production Details state>', 'exec'), env)
        return env['details_preview_state'], base

    def test_glass_sample_labels_and_unsaved_blur_frost_are_preserved(self):
        build, base = self.builder()
        state = build({'package_type': 'card', 'id': 'frosted_glass'}, {'blur': 12, 'frost': 81})
        self.assertEqual(state['visual_thumbnail_label'], 'Card')
        self.assertEqual(state['visual_thumbnail_background_label'], 'Background')
        self.assertTrue(state['visual_preview_card_only'])
        self.assertTrue(state['visual_preview_card_reference'])
        self.assertEqual((state['card_blur'], state['card_frost']), (12, 81))
        self.assertEqual(state['card_id'], 'frosted_glass')
        self.assertEqual(base, {'content_type': 'bible', 'overlay_visible': True})

    def test_sample_uses_existing_translations(self):
        build, _ = self.builder({'settings.templates.card': 'Карточка',
                                 'settings.templates.background': 'Фон'})
        state = build({'package_type': 'card', 'id': 'frosted_glass'}, {})
        self.assertEqual((state['visual_thumbnail_label'], state['visual_thumbnail_background_label']),
                         ('Карточка', 'Фон'))

    def test_background_inspection_does_not_enable_card_sample(self):
        build, _ = self.builder()
        state = build({'package_type': 'background', 'id': 'single_color'}, {})
        self.assertTrue(state['visual_preview_background_only'])
        self.assertNotIn('visual_thumbnail_label', state)
        self.assertNotIn('visual_preview_card_reference', state)


if __name__ == '__main__':
    unittest.main()
