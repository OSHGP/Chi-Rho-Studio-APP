from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'chi_rho_studio/component_packages/bundled/cards/frosted_glass'


class FrostedGlassCardContract(unittest.TestCase):
    def test_existing_card_keeps_identity_and_new_card_uses_normal_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            old = manager.get_card('soft_glass')
            self.assertEqual(old['name'], 'Soft Gradient')
            self.assertTrue(old['native_renderer'])
            frosted = manager.get_card('frosted_glass')
            self.assertTrue(frosted['built_in'])
            self.assertFalse(frosted['native_renderer'])
            self.assertEqual(frosted['theme_compatibility'], 'full')
            urls = manager.component_urls('card', 'frosted_glass')
            self.assertEqual(urls['stylesheet_url'], '/component-assets/bundled/cards/frosted_glass/style.css')
            self.assertEqual(urls['fragment_url'], '')
            self.assertEqual(urls['script_url'], '')

    def test_installed_package_cannot_replace_frosted_glass(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            archive = Path(directory) / 'frosted.zip'
            with zipfile.ZipFile(archive, 'w') as package:
                for path in PACKAGE.iterdir():
                    package.write(path, path.name)
            with self.assertRaisesRegex(ValueError, 'bundled'):
                manager.install(archive)

    def test_copied_example_can_be_installed_under_new_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / 'installed')
            manifest = json.loads((PACKAGE / 'manifest.json').read_text())
            manifest.update(id='test.frosted_variant', name='Frosted Variant')
            archive = Path(directory) / 'variant.chirho-card'
            css = (PACKAGE / 'style.css').read_text().replace('frosted_glass', 'test.frosted_variant')
            with zipfile.ZipFile(archive, 'w') as package:
                package.writestr('manifest.json', json.dumps(manifest))
                package.writestr('style.css', css)
            manager.install(archive)
            card = manager.get_card('test.frosted_variant')
            self.assertFalse(card['built_in'])
            self.assertEqual(card['theme_compatibility'], 'full')
            self.assertEqual(manager.component_urls('card', card['id'])['stylesheet_url'], '/component-assets/installed/cards/test.frosted_variant/style.css')

    def test_display_names_are_distinct_in_both_locales(self):
        for locale, soft_name, frosted_name in (
            ('en-US', 'Soft Gradient', 'Frosted Glass'),
            ('ru-RU', 'Мягкий градиент', 'Матовое стекло'),
        ):
            cards = json.loads((ROOT / 'locales' / f'{locale}.json').read_text())['builtin_content']['cards']
            self.assertEqual(cards['soft_glass']['name'], soft_name)
            self.assertEqual(cards['frosted_glass']['name'], frosted_name)
            self.assertTrue(cards['frosted_glass']['description'])


if __name__ == '__main__':
    unittest.main()
