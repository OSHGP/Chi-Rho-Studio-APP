"""Check localized Bible catalog errors at the warning dialog boundary."""

import ast
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from chi_rho_studio.download_messages import download_error_text
from chi_rho_studio.i18n import TranslationManager


ROOT = Path(__file__).resolve().parents[1]


class BibleCatalogWarningTests(unittest.TestCase):
    def test_no_cached_catalog_warning_preserves_error_details(self):
        source = ROOT / "chi_rho_studio" / "main_window.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        settings = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "SettingsDialog"
        )
        handler = next(
            node for node in settings.body
            if isinstance(node, ast.FunctionDef) and node.name == "_catalog_refresh_failed"
        )
        message_box = Mock()
        namespace = {"QMessageBox": message_box, "download_error_text": download_error_text}
        module = ast.Module(body=[handler], type_ignores=[])
        exec(compile(module, str(source), "exec"), namespace)

        error = r"Could not read C:\new\test (server returned \n\n)."
        with TemporaryDirectory() as directory:
            locales = Path(directory)
            for locale in ("en-US", "ru-RU"):
                shutil.copyfile(ROOT / "locales" / f"{locale}.json", locales / f"{locale}.json")
            translator = TranslationManager(locales)
            translator.install_locale_file(ROOT / "tests" / "fixtures" / "locales" / "es-US.json")

            for locale in ("en-US", "ru-RU", "es-US"):
                with self.subTest(locale=locale):
                    translator.set_locale(locale)
                    self.assertEqual(translator.locale, locale)
                    message_box.reset_mock()
                    dialog = SimpleNamespace(
                        translator=translator,
                        catalog_refresh_button=Mock(),
                        catalog=Mock(),
                        _refresh_catalog_time_labels=Mock(),
                        set_bible_progress=Mock(),
                    )
                    dialog.catalog.entries.return_value = []

                    namespace[handler.name](dialog, error)

                    message_box.warning.assert_called_once()
                    _, _, text = message_box.warning.call_args.args
                    summary, separator, details = text.partition("\n\n")
                    self.assertTrue(summary)
                    self.assertEqual(separator, "\n\n")
                    self.assertEqual(details, error)
                    dialog.set_bible_progress.assert_called_once_with(text)


if __name__ == "__main__":
    unittest.main()
