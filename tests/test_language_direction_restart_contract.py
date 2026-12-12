"""Application language ownership, session preservation, and direction."""

import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import MethodType
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QMessageBox, QWidget

from chi_rho_studio import application_settings
from chi_rho_studio.i18n import ApplicationLanguage, TranslationManager
from chi_rho_studio.interface_direction import apply_interface_direction
from chi_rho_studio.main_window import MainWindow, SettingsDialog
from chi_rho_studio.output_server_settings import save_output_server_settings
from chi_rho_studio.qt_translations import install_qt_translations
from chi_rho_studio.state import OutputState
from chi_rho_studio.workspace import WorkspaceManager
from chi_rho_studio.workspace_startup import open_startup_workspace

ROOT = Path(__file__).resolve().parents[1]


class LanguageRestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.locales = self.root / "locales"
        self.locales.mkdir()
        shutil.copyfile(ROOT / "locales/en-US.json", self.locales / "en-US.json")
        self.addCleanup(self.app.setLayoutDirection, Qt.LayoutDirection.LeftToRight)
        self.window = QWidget()
        self.addCleanup(self.window.close)
        self.window.application_language = ApplicationLanguage(self.root)
        self.window.i18n = TranslationManager(self.locales)
        self.window.ui_locale = "en-US"
        self.window._is_guest_plan = Mock(return_value=False)
        self.window._restart_in_progress = False
        self.window._restart_application = Mock()
        self.window._save_session = Mock()
        self.window._save_application_language = MethodType(
            MainWindow._save_application_language, self.window)
        self.window._settings_snapshot = Mock(return_value={})
        self.window._set_settings = Mock()

    def check_transition(self, current, pending, direction, restarted):
        self.window.i18n.install_locale_file(ROOT / "tests/fixtures/locales/he-IL.json")
        self.window.i18n.set_locale(current)
        apply_interface_direction(self.app, self.window.i18n)
        built = QWidget()
        self.addCleanup(built.close)
        self.assertTrue(self.window._save_application_language(pending))
        self.assertEqual(self.window.i18n.locale, current)
        self.assertEqual(self.app.layoutDirection(), direction)
        self.assertEqual(built.layoutDirection(), direction)

        preference = ApplicationLanguage(self.root)
        translator = TranslationManager(self.locales, preference.startup_locale)
        apply_interface_direction(self.app, translator)
        self.assertEqual(translator.locale, pending)
        self.assertEqual(self.app.layoutDirection(), restarted)
        state = OutputState()
        for primary, parallel in (("ltr", "rtl"), ("rtl", "ltr")):
            state.show({"type": "bible", "direction": primary, "parallel_direction": parallel})
            snapshot = state.snapshot()
            self.assertEqual((snapshot["direction"], snapshot["parallel_direction"]), (primary, parallel))

    def test_pending_hebrew_keeps_ltr_until_restart(self):
        self.check_transition("en-US", "he-IL", Qt.LeftToRight, Qt.RightToLeft)

    def test_pending_english_keeps_rtl_until_restart(self):
        self.check_transition("he-IL", "en-US", Qt.RightToLeft, Qt.LeftToRight)

    def test_main_window_constructor_uses_application_language_in_both_forms(self):
        manager = WorkspaceManager(self.root)
        manager.open()
        save_output_server_settings(manager.root, {"auto_select_port": True})
        manager.paths.session.write_text(
            '{"settings":{"ui_locale":"en-US"}}', encoding="utf-8")
        self.addCleanup(install_qt_translations, self.app, "en-US")
        for direct in (True, False):
            with self.subTest(direct=direct):
                settings_path = self.root / application_settings.FILENAME
                if direct:
                    application_settings.save_ui_locale(self.root, "ru-RU")
                    before = settings_path.read_bytes()
                    window = MainWindow(manager)
                else:
                    # A failed migration write leaves startup's selection in memory.
                    settings_path.unlink()
                    startup = ApplicationLanguage(self.root)
                    with patch.object(application_settings, "save_ui_locale", side_effect=PermissionError), \
                         self.assertLogs("chi_rho_studio.i18n", level="WARNING"):
                        startup.migrate("ru-RU")
                    window = MainWindow(manager, startup)
                try:
                    self.assertEqual(window.i18n.locale, "ru-RU")
                    self.assertEqual(window.ui_locale, "ru-RU")
                    if direct:
                        self.assertEqual(settings_path.read_bytes(), before)
                    else:
                        self.assertIs(window.application_language, startup)
                        self.assertFalse(settings_path.exists())
                finally:
                    self.app.processEvents()
                    window._restart_in_progress = True
                    window.close()
                    window.deleteLater()
                    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    self.app.processEvents()

    def test_settings_autosave_preserves_fallback_until_explicit_english_selection(self):
        self.window.application_language.select("he-IL")
        dialog = Mock(selected_ui_locale=None)
        dialog.values.return_value = {"context_opacity": 40, "church_identity": {}}
        self.window._install_idle_logo = Mock(return_value="")
        self.window._install_church_logo = Mock(return_value="")
        self.assertTrue(MainWindow._commit_settings_dialog_draft(self.window, dialog))
        self.assertEqual(ApplicationLanguage(self.root).requested_locale, "he-IL")
        self.assertNotIn("ui_locale", self.window._set_settings.call_args.args[0])

        dialog.language_combo = QComboBox(self.window)
        dialog.language_combo.addItem("English", "en-US")
        SettingsDialog._select_ui_locale(dialog, 0)
        self.assertTrue(MainWindow._commit_settings_dialog_draft(self.window, dialog))
        self.assertEqual(ApplicationLanguage(self.root).requested_locale, "en-US")

    def test_language_menu_honors_confirmation_and_guest_restriction(self):
        self.window.application_language.select("he-IL")
        self.window.language_menu = QMenu(self.window)
        with patch.object(QMessageBox, "question") as question, \
             patch.object(QTimer, "singleShot") as schedule:
            self.window._is_guest_plan.return_value = True
            MainWindow._select_menu_language(self.window, "en-US")
            question.assert_not_called()
            self.window._is_guest_plan.return_value = False
            question.return_value = QMessageBox.StandardButton.No
            MainWindow._select_menu_language(self.window, "en-US")
            self.assertEqual(ApplicationLanguage(self.root).requested_locale, "he-IL")
            schedule.assert_not_called()

            question.return_value = QMessageBox.StandardButton.Yes
            MainWindow._select_menu_language(self.window, "en-US")
            self.assertEqual(ApplicationLanguage(self.root).requested_locale, "en-US")
            schedule.assert_called_once_with(0, self.window._restart_application)
            self.window._save_session.assert_not_called()

    def test_failed_language_save_leaves_preference_and_does_not_restart(self):
        self.window.application_language.select("he-IL")
        self.window.language_menu = QMenu(self.window)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
             patch.object(QMessageBox, "warning") as warning, \
             patch.object(QTimer, "singleShot") as schedule, \
             patch.object(application_settings, "save_ui_locale", side_effect=PermissionError("Denied")):
            MainWindow._select_menu_language(self.window, "en-US")
        self.assertIn("Denied", warning.call_args.args[2])
        schedule.assert_not_called()
        self.assertEqual(ApplicationLanguage(self.root).requested_locale, "he-IL")

    def test_session_resume_and_guest_save_preserve_legacy_workspace_language(self):
        self.window.application_language.select("he-IL")
        self.window.session_path = self.root / "session.json"
        self.window.session_path.write_text(
            '{"settings":{"ui_locale":"ru-RU"},"resume_session_once":true}', encoding="utf-8")
        self.window._legacy_workspace_language = {}
        self.window._detached_media_from_session_payload = Mock(return_value={})
        self.window._restore_queue_from_session_payload = Mock(return_value=False)
        self.window._save_session = MethodType(MainWindow._save_session, self.window)
        self.window._update_window_title = Mock()
        self.window.queue = []
        self.window.current_queue_index = -1
        MainWindow._load_session(self.window)
        self.window._restore_queue_from_session_payload.assert_called_once()
        host_session = self.window.session_path.read_bytes()
        restored = json.loads(host_session)
        self.assertEqual(restored["settings"]["ui_locale"], "ru-RU")
        self.assertFalse(restored["resume_session_once"])
        self.window._is_guest_plan.return_value = True
        self.window._restart_in_progress = True
        self.window._save_session()
        self.assertEqual(self.window.session_path.read_bytes(), host_session)
        self.assertEqual(ApplicationLanguage(self.root).requested_locale, "he-IL")

    def test_workspace_use_create_copy_and_move_keep_application_language(self):
        self.window.application_language.select("en-US")
        manager = WorkspaceManager(self.root)
        manager.open()
        existing = manager.create_empty(self.root / "existing")
        session = existing / "session.json"
        session.write_text('{"settings":{"ui_locale":"ru-RU"}}', encoding="utf-8")
        self.window.workspace = manager
        self.window.presentation_windows = []
        self.window.server = Mock()
        with patch.object(QMessageBox, "information"):
            for mode, target in (("use", existing), ("create", self.root / "new"),
                                 ("copy", self.root / "copy"), ("move", self.root / "moved")):
                with self.subTest(mode=mode):
                    MainWindow._apply_workspace_change(self.window, mode, target)
                    self.assertEqual(open_startup_workspace(self.root).root, target)
                    self.assertEqual(ApplicationLanguage(self.root).requested_locale, "en-US")
        self.assertEqual(self.window._restart_application.call_count, 4)
        self.assertEqual(json.loads(session.read_bytes())["settings"]["ui_locale"], "ru-RU")

    def test_workspace_switch_keeps_unresolved_legacy_migration_with_its_source(self):
        manager = WorkspaceManager(self.root)
        manager.open()
        manager.paths.session.write_text("{", encoding="utf-8")
        open_startup_workspace(self.root, language=self.window.application_language)
        self.assertIsNone(self.window.application_language.requested_locale)
        alternate = manager.create_empty(self.root / "alternate")
        (alternate / "session.json").write_text(
            '{"settings":{"ui_locale":"ru-RU"}}', encoding="utf-8")
        self.window.workspace = manager
        self.window.presentation_windows = []
        self.window.server = Mock()
        with patch.object(QMessageBox, "information"):
            MainWindow._apply_workspace_change(self.window, "use", alternate)
        open_startup_workspace(self.root)
        preference = ApplicationLanguage(self.root)
        self.assertIsNone(preference.requested_locale)
        self.assertEqual(preference.migration_workspace, manager.root)


if __name__ == "__main__":
    unittest.main()
