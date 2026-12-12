"""Regression coverage for the Windows beta Hymn and language findings."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import zipfile

from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton, QWidget

from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.i18n import ApplicationLanguage, TranslationManager
from chi_rho_studio.import_results import ImportResultStatus
from chi_rho_studio.main_window import SettingsDialog
from chi_rho_studio.package_help_markdown import PackageHelpText
from test_bible_queue_followup import BibleQueueFixture

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "Title: Church Hymnal\nLanguage: English\n"
HYMN = "Title: Imported Example\nHymn Number: 1\n\n# Verse 1\n\nExample lyrics.\n"


class HymnImportOwner(QWidget):
    _settings_import_hymn_paths = SettingsDialog._settings_import_hymn_paths
    _show_hymn_import_examples = SettingsDialog._show_hymn_import_examples


class HymnExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.owner = HymnImportOwner()
        self.addCleanup(self.owner.deleteLater)
        self.owner.translator = TranslationManager(ROOT / "locales")
        self.owner.hymn_database = HymnDatabase(self.root / "hymns.sqlite")
        self.owner.hymn_library_status = ImportResultStatus(self.owner.translator, self.owner)
        self.owner._refresh_settings_hymn_results = Mock()
        self.owner._invalidate_appearance_hymn_preview = Mock()
        self.text_file = self.root / "empty.md"
        self.text_file.write_text("", encoding="utf-8")
        self.missing_members = self.root / "missing-hymns.ZIP"
        with zipfile.ZipFile(self.missing_members, "w") as archive:
            archive.writestr("hymnal.md", MANIFEST)

    def import_paths(self, *paths):
        status = self.owner.hymn_library_status
        with patch.object(status, "show_details"):
            self.owner._settings_import_hymn_paths(list(paths))
        return status.create_details_dialog()

    def read_example(self, report, *, open_folder=False):
        button = next(button for button in report.findChildren(QPushButton)
                      if button.text() == "View Example")
        rendered = []

        def examine(dialog):
            viewer = dialog.findChild(PackageHelpText)
            self.assertIsNotNone(viewer)
            self.assertTrue(viewer.isReadOnly())
            rendered.append(viewer.toPlainText())
            launch.assert_not_called()
            if open_folder:
                folder = next(button for button in dialog.findChildren(QPushButton)
                              if button.text() == "Open Example Folder")
                folder.click()
                self.assertEqual(Path(launch.call_args.args[0].toLocalFile()), ROOT / "examples")
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=examine), patch.object(QDesktopServices, "openUrl") as launch:
            button.click()
        self.assertEqual(len(rendered), 1)
        return rendered[0]

    def test_text_failure_shows_individual_example_with_literal_headings(self):
        report = self.import_paths(self.text_file)
        self.addCleanup(report.deleteLater)
        example = self.read_example(report, open_folder=True)
        self.assertIn("Individual Hymn (.md or .txt)", example)
        self.assertIn("# Verse 1", example)
        self.assertNotIn("hymnal.md", example)

    def test_zip_without_members_shows_tree_manifest_and_member(self):
        report = self.import_paths(self.missing_members)
        self.addCleanup(report.deleteLater)
        self.assertIn("Hymnal archive contains no .md/.txt Hymn files under hymns/.",
                      self.owner.hymn_library_status._report[2])
        example = self.read_example(report)
        self.assertIn("Church Hymnal.zip", example)
        self.assertIn("hymnal.md", example)
        self.assertIn("hymns/0001.md", example)
        self.assertIn("Hymn Number: 1", example)
        self.assertNotIn("Individual Hymn", example)

        # The same manifest and member shown by View Example form a valid ZIP.
        guide = (ROOT / "examples" / "hymnal_zip_example.md").read_text(encoding="utf-8")
        _tree, manifest, member = guide.split('```text\n')[1:]
        valid = self.root / "from-example.zip"
        with zipfile.ZipFile(valid, "w") as archive:
            archive.writestr("hymnal.md", manifest.split('```', 1)[0])
            archive.writestr("hymns/0001.md", member.split('```', 1)[0])
        imported, reused, failures = self.owner.hymn_database.import_hymnal_zip(valid)
        self.assertEqual(len(imported), 1)
        self.assertFalse(reused or failures)

    def test_mixed_failure_context_is_snapshotted_and_partial_import_still_works(self):
        partial = self.root / "partial.zip"
        with zipfile.ZipFile(partial, "w") as archive:
            archive.writestr("hymnal.md", MANIFEST)
            archive.writestr("hymns/0001.md", HYMN)
            archive.writestr("hymns/0002.md", "")
        mixed = self.import_paths(self.text_file, partial)
        self.addCleanup(mixed.deleteLater)
        self.owner._invalidate_appearance_hymn_preview.assert_called_once()
        self.assertIn("Imported Example", self.owner.hymn_library_status._report[2])

        subsequent = self.import_paths(self.missing_members)
        self.addCleanup(subsequent.deleteLater)
        example = self.read_example(mixed)
        self.assertIn("Individual Hymn (.md or .txt)", example)
        self.assertIn("Hymnal ZIP", example)
        self.assertNotIn("Individual Hymn", self.read_example(subsequent))


def locale_bytes(locale, version, menu=None):
    payload = {
        "meta": {"locale": locale, "name": locale, "format_version": 3, "version": version},
        "app": {"title": "Chi Rho Studio"},
    }
    if menu is not None:
        payload["menu"] = {"check_for_updates": menu}
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class ActivePackRestartTests(BibleQueueFixture):
    locale = "ru-RU"

    def setUp(self):
        packs = TemporaryDirectory()
        self.addCleanup(packs.cleanup)
        self.locales = Path(packs.name)
        shutil.copyfile(ROOT / "locales" / "en-US.json", self.locales / "en-US.json")
        (self.locales / "ru-RU.json").write_bytes(locale_bytes("ru-RU", "1.1"))
        with patch("chi_rho_studio.main_window.TranslationManager",
                   side_effect=lambda _path, locale: TranslationManager(self.locales, locale)):
            super().setUp()
        self.restart = Mock()
        self.window._restart_application = self.restart

    def open_settings(self, action, *, result=QDialog.DialogCode.Accepted):
        def exercise(dialog):
            self.assertIs(self.window._active_settings_dialog, dialog)
            action(dialog)
            self.restart.assert_not_called()
            return result

        with patch.object(SettingsDialog, "exec", new=exercise), \
             patch.object(QMessageBox, "information") as information, \
             patch.object(QMessageBox, "warning") as warning:
            self.window.open_settings()
            self.app.processEvents()
        return information, warning

    def fresh_translator(self):
        preference = ApplicationLanguage(self.window.workspace.application_root)
        self.assertEqual(preference.requested_locale, self.locale)
        return TranslationManager(self.locales, preference.startup_locale)

    def test_catalog_update_waits_until_settings_closes_and_reloads_new_key(self):
        translated = "Проверить обновления…"
        self.assertEqual(self.window._check_updates_action.text(), "Check for Updates…")

        def update(dialog):
            dialog._language_download_completed(({"locale": self.locale},
                                                 locale_bytes(self.locale, "1.2", translated)))
            self.assertEqual(self.window._check_updates_action.text(), "Check for Updates…")

        information, warning = self.open_settings(update)
        warning.assert_not_called()
        self.assertIn("Accept and close Settings", information.call_args_list[0].args[2])
        self.restart.assert_called_once_with()
        fresh = self.fresh_translator()
        self.assertEqual(fresh.tr("menu.check_for_updates"), translated)
        self.assertFalse(fresh.locale_installed_this_run(self.locale))

    def test_persisted_downgrade_survives_rejected_settings_and_keeps_fallback(self):
        self.open_settings(
            lambda dialog: dialog._language_download_completed(
                ({"locale": self.locale}, locale_bytes(self.locale, "1.0"))),
            result=QDialog.DialogCode.Rejected,
        )
        self.restart.assert_not_called()
        fresh = self.fresh_translator()
        self.assertEqual(fresh.locale_details()[-1]["version"], "1.0")
        self.assertEqual(fresh.tr("menu.check_for_updates"), "Check for Updates…")
        self.open_settings(lambda _dialog: None)
        self.restart.assert_called_once_with()

    def test_manual_replacement_restarts_without_an_explicit_locale_selection(self):
        manual = self.root / "manual.json"
        manual.write_bytes(locale_bytes(self.locale, "1.1", "Новый перевод"))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.open_settings(lambda dialog: dialog._install_language_path(manual))
        self.restart.assert_called_once_with()
        self.assertEqual(self.fresh_translator().tr("menu.check_for_updates"), "Новый перевод")

    def test_inactive_install_or_update_never_requests_restart(self):
        def update_inactive(dialog):
            for version in ("1.0", "1.1"):
                dialog._language_download_completed(
                    ({"locale": "es-US"}, locale_bytes("es-US", version)))

        self.open_settings(update_inactive)
        self.assertTrue((self.locales / "es-US.json").is_file())
        self.restart.assert_not_called()
        self.assertEqual(self.fresh_translator().locale, self.locale)

    def test_declined_manual_replacement_and_failed_download_do_not_restart(self):
        manual = self.root / "manual.json"
        manual.write_bytes(locale_bytes(self.locale, "1.2", "Новый перевод"))
        old = (self.locales / "ru-RU.json").read_bytes()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.open_settings(lambda dialog: dialog._install_language_path(manual))
        _, warning = self.open_settings(
            lambda dialog: dialog._language_download_completed(({"locale": self.locale}, b"not JSON"))
        )
        warning.assert_called_once()
        self.restart.assert_not_called()
        self.assertEqual((self.locales / "ru-RU.json").read_bytes(), old)
