"""Check English and Russian download failure presentation using offline fixtures."""

from __future__ import annotations

import ast
from pathlib import Path
from string import Formatter
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from chi_rho_studio.bible_catalog import BibleCatalog, BibleCatalogError
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.download import DownloadError
from chi_rho_studio.download_messages import (
    MESSAGE_TEMPLATES, DownloadValidationError, download_error_text, download_failure_payload,
)
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.language_catalog import LanguageCatalog, LanguageCatalogError


ROOT = Path(__file__).resolve().parents[1]
URL = "https://example.invalid/payload"
DETAIL = r"Request failed for C:\new\{file}\test" + "\n<raw>& detail"


class DownloadErrorLocalizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "chi_rho_studio" / "main_window.py"
        tree = ast.parse(path.read_bytes())
        names = {
            "_catalog_refresh_failed", "_import_failed", "_language_catalog_refresh_failed",
            "_language_catalog_refresh_completed", "_language_download_failed",
        }
        methods = [
            method for node in tree.body if isinstance(node, ast.ClassDef)
            and node.name in {"SettingsDialog", "MainWindow"}
            for method in node.body if isinstance(method, ast.FunctionDef) and method.name in names
        ]
        cls.namespace = {
            "SettingsDialog": object, "download_error_text": download_error_text,
        }
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), "exec"), cls.namespace)

    def setUp(self):
        self.box = Mock()
        self.namespace["QMessageBox"] = self.box
        self.translator = TranslationManager(ROOT / "locales")
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.bible_catalog = BibleCatalog(root / "bible.json")
        self.language_catalog = LanguageCatalog(root / "language.json")
        self.database = BibleDatabase(root / "bibles.sqlite3")
        self.owner = Mock()
        self.owner.translator = self.owner.i18n = self.translator
        self.owner.catalog = self.bible_catalog
        self.owner.language_catalog = self.language_catalog
        self.language_entry = {"locale": "es-US", "download_url": URL}
        self.bible_entry = {"downloadable": True, "download_url": URL}

    def test_bible_catalog_warning_localizes_wrapper_and_preserves_details(self):
        with patch("chi_rho_studio.bible_catalog.read_download", side_effect=OSError(DETAIL)):
            with self.assertRaises(BibleCatalogError) as result:
                self.bible_catalog.refresh_from_url(URL)
        error = download_failure_payload(result.exception)
        self.assertIs(error, result.exception)
        for locale, expected in (
            ("en-US", "Could not download the Bible catalog: "),
            ("ru-RU", "Не удалось скачать каталог Библий: "),
        ):
            with self.subTest(locale=locale):
                self.translator.set_locale(locale)
                self.namespace["_catalog_refresh_failed"](self.owner, error)
                warning = self.box.warning.call_args.args[-1]
                self.assertEqual(warning.partition("\n\n")[2], expected + DETAIL)
                self.owner.set_bible_progress.assert_called_with(warning)

    def test_bible_package_localizes_known_transport_errors_only(self):
        cases = (
            (DownloadError("Windows HTTPS request failed: HostNotFoundError."),
             "Windows HTTPS request failed: HostNotFoundError.",
             "Ошибка запроса HTTPS в Windows: HostNotFoundError."),
            (OSError("Windows HTTPS request failed: HostNotFoundError."),
             "Windows HTTPS request failed: HostNotFoundError.",
             "Windows HTTPS request failed: HostNotFoundError."),
        )
        for error, english, russian in cases:
            with patch("chi_rho_studio.database.download_to", side_effect=error):
                with self.assertRaises(type(error)) as result:
                    self.database.import_catalog_bible(self.bible_entry)
            handler = self.namespace["_import_failed"]
            dialog = self.owner._active_settings_dialog
            for locale, expected in (("en-US", english), ("ru-RU", russian)):
                with self.subTest(locale=locale, source_type=type(error)):
                    self.translator.set_locale(locale)
                    handler(self.owner, download_failure_payload(result.exception), dialog)
                    self.assertEqual(self.box.critical.call_args.args[-1], expected)
                    prefix = "Ошибка: " if locale == "ru-RU" else "Failed: "
                    dialog.set_bible_progress.assert_called_with(prefix + expected)

    def test_language_catalog_uses_existing_footer_and_nonmodal_diagnostic(self):
        with patch("chi_rho_studio.language_catalog.read_download", side_effect=OSError(DETAIL)):
            with self.assertRaises(LanguageCatalogError) as result:
                self.language_catalog.refresh_from_url(URL)
        for locale, title, prefix, footer in (
            ("en-US", "Language Catalog", "Could not download the language catalog: ",
             "Could not refresh language catalog. Showing installed languages and cached results."),
            ("ru-RU", "Каталог языков", "Не удалось скачать каталог языков: ",
             "Не удалось обновить каталог языков. Показаны установленные языки и сохранённые результаты."),
        ):
            with self.subTest(locale=locale):
                self.translator.set_locale(locale)
                self.namespace["_language_catalog_refresh_failed"](self.owner, result.exception)
                self.owner._show_settings_action_feedback.assert_called_with(footer)
                self.owner.language_catalog_report.set_details.assert_called_with(
                    title, footer, prefix + DETAIL
                )
        self.assertEqual(self.box.mock_calls, [])
        self.owner.language_catalog_report.show_details.assert_not_called()

    def test_completed_refreshes_replace_report_and_cancellation_does_not(self):
        self.translator.set_locale("ru-RU")
        after_success = self.namespace["_language_catalog_refresh_completed"]
        after_failure = self.namespace["_language_catalog_refresh_failed"]
        report = self.owner.language_catalog_report
        self.language_catalog.save_entries([{"locale": "es-US", "name": "Español"}], source_url=URL)
        after_success(self.owner, {"status": "updated"})
        report.set_details.assert_called_once_with(
            "Каталог языков", "Список языков и каталог обновлены.",
            "Состояние: Обновлено\nЗаписей в каталоге: 1",
        )
        after_failure(self.owner, "earlier failure")
        after_failure(self.owner, DETAIL)
        self.assertEqual(report.set_details.call_count, 3)
        self.assertEqual(report.set_details.call_args.args[2], DETAIL)
        failure = report.set_details.call_args
        after_failure(self.owner, "")
        self.assertEqual(report.set_details.call_count, 3)
        self.assertEqual(report.set_details.call_args, failure)
        after_success(self.owner, {"status": "no_update"})
        self.assertEqual(report.set_details.call_count, 4)
        report.set_details.assert_called_with(
            "Каталог языков", "Список языков и каталог обновлены.",
            "Состояние: Обновлений нет\nЗаписей в каталоге: 1",
        )
        report.show_details.assert_not_called()
        self.assertEqual(self.box.mock_calls, [])

    def test_language_package_localizes_validation_and_preserves_nested_diagnostics(self):
        with patch("chi_rho_studio.language_catalog.read_download",
                   side_effect=DownloadError("TLS certificate verification failed: HostNameMismatch, Untrusted")):
            with self.assertRaises(LanguageCatalogError) as result:
                self.language_catalog.download_locale(self.language_entry)
        for locale, expected in (
            ("en-US", "Could not download the language file: TLS certificate verification failed: HostNameMismatch, Untrusted"),
            ("ru-RU", "Не удалось скачать языковой файл: Не удалось проверить сертификат TLS: HostNameMismatch, Untrusted"),
        ):
            with self.subTest(locale=locale):
                self.translator.set_locale(locale)
                self.namespace["_language_download_failed"](self.owner, result.exception)
                self.assertEqual(self.box.warning.call_args.args[-1], expected)
        with patch("chi_rho_studio.language_catalog.read_download", return_value=b"{}"):
            with self.assertRaises(LanguageCatalogError) as result:
                self.language_catalog.download_locale(dict(self.language_entry, sha256="0" * 64))
            self.namespace["_language_download_failed"](self.owner, result.exception)
            self.assertIn("Контрольная сумма", self.box.warning.call_args.args[-1])
        with patch("chi_rho_studio.language_catalog.read_download", return_value=(
            b'{"meta":{"locale":"en-US","name":"English","format_version":3},"app":{"title":"CRS"}}'
        )):
            with self.assertRaises(LanguageCatalogError) as result:
                self.language_catalog.download_locale(self.language_entry)
            self.namespace["_language_download_failed"](self.owner, result.exception)
            self.assertEqual(self.box.warning.call_args.args[-1],
                             "В языковом файле указан код en-US. Ожидался код es-US.")

    def test_unknown_errors_are_exact_and_cancellation_has_no_feedback(self):
        self.translator.set_locale("ru-RU")
        for error in (RuntimeError(DETAIL), DownloadError(DETAIL), DownloadValidationError(DETAIL)):
            self.assertEqual(download_error_text(self.translator, error), DETAIL)
        for name in ("_catalog_refresh_failed", "_import_failed", "_language_catalog_refresh_failed",
                     "_language_download_failed"):
            self.namespace[name](self.owner, "")
        self.assertEqual(self.box.mock_calls, [])
        self.owner._show_settings_action_feedback.assert_not_called()
        self.owner.language_catalog_report.set_details.assert_not_called()
        self.assertFalse(self.language_catalog.cache_path.exists())

    def test_catalogs_supply_every_known_template_with_exact_placeholders(self):
        formatter = Formatter()
        for locale in ("en-US", "ru-RU"):
            self.translator.set_locale(locale)
            for key, template in MESSAGE_TEMPLATES.items():
                with self.subTest(locale=locale, key=key):
                    ref = "download_messages." + key
                    fields = {field for _, field, _, _ in formatter.parse(template) if field}
                    translated = self.translator.tr(ref)
                    self.assertEqual({f for _, f, _, _ in formatter.parse(translated) if f}, fields)
                    values = {field: f"{{literal {field}}}" for field in fields}
                    actual = download_error_text(self.translator, DownloadValidationError(template, **values))
                    self.assertEqual(actual, translated.format(**values))
                    self.assertTrue(all(value in actual for value in values.values()))
                    if locale == "en-US":
                        self.assertEqual(translated, template)
                    else:
                        self.assertNotEqual(translated, template)


if __name__ == "__main__":
    unittest.main()
