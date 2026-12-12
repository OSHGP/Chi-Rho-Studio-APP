"""Verify language catalog attempt metadata and the Settings labels offline."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from chi_rho_studio.download import DownloadCancelled
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.language_catalog import LanguageCatalog


ROOT = Path(__file__).resolve().parents[1]
URL = "https://example.invalid/languages.json"
PUBLISHER_DATE = "2026-11-20T10:00:00+00:00"
ENTRIES = [{"locale": "es-US", "name": "Español", "version": "1.0.3",
            "native_review": {"status": "not_reviewed"}}]
PUBLISHED = {
    "format_version": 1,
    "updated": PUBLISHER_DATE,
    "generated_at": PUBLISHER_DATE,
    "entries": ENTRIES,
}
RAW = json.dumps(PUBLISHED).encode("utf-8")


class LanguageCatalogAttemptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = ROOT / "chi_rho_studio" / "main_window.py"
        tree = ast.parse(source.read_bytes())
        settings = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                        and node.name == "SettingsDialog")
        names = {"_refresh_language_catalog_time_labels", "_language_catalog_refresh_failed",
                 "_language_catalog_refresh_completed"}
        methods = [node for node in settings.body if isinstance(node, ast.FunctionDef)
                   and node.name in names]
        # The status presentation uses imports from the localization patch.
        imports = [node for node in tree.body if isinstance(node, ast.ImportFrom)
                   and node.level == 1 and node.module == "download_messages"]
        namespace = {"__package__": "chi_rho_studio"}
        module = ast.Module(body=imports + methods, type_ignores=[])
        exec(compile(module, str(source), "exec"), namespace)
        cls.methods = {name: namespace[name] for name in names}

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "catalog.json"
        self.catalog = LanguageCatalog(self.path)
        self.owner = SimpleNamespace(
            translator=TranslationManager(ROOT / "locales"),
            language_catalog=self.catalog,
            language_catalog_last_updated_label=Mock(),
            language_catalog_last_checked_label=Mock(),
            language_catalog_status_label=Mock(),
            language_catalog_report=Mock(),
            language_catalog_refresh_button=Mock(),
            _show_settings_action_feedback=Mock(),
            _format_catalog_timestamp=lambda value: value or "",
            _populate_language_catalog=Mock(),
            _language_catalog_entries=[],
        )
        for name, method in self.methods.items():
            setattr(self.owner, name, method.__get__(self.owner))

    def at_hour(self, hour):
        stamp = datetime(2026, 11, 26, hour, tzinfo=timezone.utc)
        clock = patch("chi_rho_studio.language_catalog.datetime")
        clock.start().now.return_value = stamp
        self.addCleanup(clock.stop)
        return stamp.isoformat()

    def success(self):
        with patch("chi_rho_studio.language_catalog.read_download", return_value=RAW):
            result = self.catalog.refresh_from_url(URL)
        self.owner._language_catalog_refresh_completed(result)
        return result

    def failure(self):
        with patch("chi_rho_studio.language_catalog.read_download", side_effect=OSError("offline")):
            try:
                self.catalog.refresh_from_url(URL)
            except RuntimeError as error:
                self.owner._language_catalog_refresh_failed(str(error))
            else:
                self.fail("Expected offline refresh to fail")

    def assert_labels(self, updated, checked, status):
        self.owner.language_catalog_last_updated_label.setText.assert_called_with(f"Last Updated: {updated}")
        self.owner.language_catalog_last_checked_label.setText.assert_called_with(f"Last Checked: {checked}")
        self.owner.language_catalog_status_label.setText.assert_called_with(f"Status: {status}")

    def test_first_failure_is_persisted_without_a_successful_catalog(self):
        self.owner._refresh_language_catalog_time_labels()
        self.assert_labels("Not available", "Never", "Never Checked")
        checked = self.at_hour(10)
        self.failure()
        self.assert_labels("Not available", checked, "Unable to Check")
        self.owner._show_settings_action_feedback.assert_called_once_with(
            "Could not refresh language catalog. Showing installed languages and cached results."
        )
        self.owner._populate_language_catalog.assert_not_called()
        restarted = LanguageCatalog(self.path)
        self.assertEqual(restarted.entries(), [])
        self.assertEqual(restarted.cache_metadata(), {
            "format_version": 1, "last_checked_at": checked, "last_check_status": "failed",
        })
        self.catalog = self.owner.language_catalog = restarted
        self.owner._refresh_language_catalog_time_labels()
        self.assert_labels("Not available", checked, "Unable to Check")

        successful = self.at_hour(11)
        self.assertEqual(self.success(), {"count": 1, "status": "updated"})
        self.assert_labels(PUBLISHER_DATE, successful, "Updated")
        self.assertEqual(self.catalog.cache_metadata()["refreshed_at"], successful)
        self.assertEqual(self.owner._language_catalog_entries[0]["locale"], "es-US")

    def test_failed_retry_preserves_catalog_and_last_success_then_recovers(self):
        successful = self.at_hour(10)
        self.success()
        previous_payload = json.loads(self.path.read_bytes())
        previous_entries = self.owner._language_catalog_entries
        failed = self.at_hour(11)
        self.failure()
        self.assertIs(self.owner._language_catalog_entries, previous_entries)
        self.assertEqual(self.owner._populate_language_catalog.call_count, 1)
        self.assert_labels(PUBLISHER_DATE, failed, "Unable to Check")
        expected = dict(previous_payload, last_checked_at=failed, last_check_status="failed")
        self.assertEqual(json.loads(self.path.read_bytes()), expected)
        restarted = LanguageCatalog(self.path)
        self.assertEqual(restarted.entries(), previous_entries)
        self.assertEqual(restarted.cache_metadata()["refreshed_at"], successful)

        recovered = self.at_hour(12)
        self.assertEqual(self.success()["status"], "no_update")
        self.assert_labels(PUBLISHER_DATE, recovered, "No Update Available")
        self.assertEqual(self.catalog.cache_metadata()["refreshed_at"], recovered)
        self.assertEqual(self.catalog.cache_metadata()["last_checked_at"], recovered)

    def test_cancellation_restores_previous_labels_and_keeps_metadata(self):
        for already_checked in (False, True):
            with self.subTest(already_checked=already_checked):
                if already_checked:
                    checked = self.at_hour(10)
                    self.success()
                else:
                    checked = "Never"
                previous = self.path.read_bytes() if self.path.exists() else None
                self.owner._show_settings_action_feedback.reset_mock()
                report_calls = self.owner.language_catalog_report.mock_calls.copy()
                self.owner.language_catalog_status_label.setText("Status: Checking…")
                with patch("chi_rho_studio.language_catalog.read_download",
                           side_effect=DownloadCancelled("Download cancelled.")):
                    with self.assertRaises(DownloadCancelled):
                        self.catalog.refresh_from_url(URL)
                self.owner._language_catalog_refresh_failed("")
                self.assertEqual(self.path.read_bytes() if self.path.exists() else None, previous)
                if already_checked:
                    self.assert_labels(PUBLISHER_DATE, checked, "Updated")
                else:
                    self.assert_labels("Not available", checked, "Never Checked")
                self.owner._show_settings_action_feedback.assert_not_called()
                self.assertEqual(self.owner.language_catalog_report.mock_calls, report_calls)

    def test_legacy_cache_keeps_known_success_and_unknown_failed_attempt(self):
        self.path.write_text(json.dumps(dict(PUBLISHED, refreshed_at=PUBLISHER_DATE)), encoding="utf-8")
        self.owner._refresh_language_catalog_time_labels()
        self.assert_labels(PUBLISHER_DATE, PUBLISHER_DATE, "No Update Available")
        legacy_failure = dict(PUBLISHED, refreshed_at=PUBLISHER_DATE, last_check_status="failed")
        self.path.write_text(json.dumps(legacy_failure), encoding="utf-8")
        original = self.path.read_bytes()
        self.owner._refresh_language_catalog_time_labels()
        self.assert_labels(PUBLISHER_DATE, "Not available", "Unable to Check")
        self.assertEqual(self.path.read_bytes(), original)

    def test_first_failure_uses_existing_russian_labels(self):
        self.owner.translator.set_locale("ru-RU")
        checked = self.at_hour(10)
        self.failure()
        self.owner.language_catalog_last_checked_label.setText.assert_called_with(
            f"Последняя проверка: {checked}"
        )
        self.owner.language_catalog_status_label.setText.assert_called_with("Состояние: Не удалось проверить")


if __name__ == "__main__":
    unittest.main()
