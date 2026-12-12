from pathlib import Path
import ast
import importlib.util
import json
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('about_document', ROOT / 'chi_rho_studio/about_document.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AboutDocumentTests(unittest.TestCase):
    def test_english_document_and_reference_locale_match(self):
        source = (ROOT / 'ABOUT.md').read_text(encoding='utf-8')
        locale = json.loads((ROOT / 'locales/en-US.json').read_text(encoding='utf-8'))
        sections = list(module._SECTION.finditer(source))
        self.assertEqual(len(sections), 5)
        for section in sections:
            self.assertEqual(locale['app'][section[1].split('.')[1]], section[2])
        rendered = module.load_about_markdown(ROOT, lambda key, fallback: fallback)
        self.assertNotIn('<!--', rendered)
        self.assertIn('public-domain translations', rendered)
        self.assertIn('not affiliated with', rendered)
        self.assertIn('Qt for Python (PySide6/shiboken6)', rendered)
        self.assertIn('localhost', rendered)
        self.assertIn('Licenses & Notices', rendered)
        self.assertNotIn('bcf2a49', rendered)

    def test_russian_uses_existing_locale_keys(self):
        locale = json.loads((ROOT / 'locales/ru-RU.json').read_text(encoding='utf-8'))
        rendered = module.load_about_markdown(ROOT, lambda key, fallback: locale['app'].get(key.split('.')[1], fallback))
        self.assertIn('Независимый проект', rendered)
        self.assertIn('общественном достоянии', rendered)
        self.assertIn('Стороннее программное обеспечение', rendered)
        self.assertIn('Лицензии и уведомления', rendered)
        self.assertIn('https://github.com/OSHGP/Chi-Rho-Studio-DLC', rendered)
        self.assertNotIn('<!--', rendered)

    def test_missing_document_still_shows_independence_notice(self):
        with tempfile.TemporaryDirectory() as directory:
            rendered = module.load_about_markdown(Path(directory), lambda key, fallback: fallback)
        self.assertIn('independent project', rendered)
        self.assertIn('OpenLyrics', rendered)

    def test_about_dialog_loads_bundled_document_and_runtime_version(self):
        tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'show_about')
        source = ast.unparse(method)
        self.assertIn('load_about_markdown(self.root, self.i18n.tr)', source)
        self.assertIn('__version__', source)
        self.assertIn('QTextBrowser(dialog)', source)
        self.assertIn('setOpenLinks(False)', source)
        self.assertIn('"https"', source.replace("'", '"'))

    def test_license_dialog_is_reachable_from_help_and_about(self):
        source = (ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        self.assertTrue(any(isinstance(n, ast.FunctionDef) and n.name == 'show_licenses_and_notices'
                            for n in ast.walk(tree)))
        self.assertIn('menu.licenses_notices', source)
        self.assertIn('show_licenses_and_notices(', source)


if __name__ == '__main__':
    unittest.main()
