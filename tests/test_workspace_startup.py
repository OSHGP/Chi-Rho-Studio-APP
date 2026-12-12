"""First launch, missing location, and choice behavior."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit

from chi_rho_studio import application_settings
from chi_rho_studio.i18n import ApplicationLanguage, TranslationManager, read_workspace_locale
from chi_rho_studio.qt_translations import install_qt_translations
from chi_rho_studio.workspace import WorkspaceManager, WorkspaceUnavailableError
from chi_rho_studio.workspace_startup import (
    WorkspaceStartupDialog, needs_first_launch_choice, open_startup_workspace,
)
from chi_rho_studio.application_settings import FILENAME as APPLICATION_SETTINGS_FILE

ROOT = Path(__file__).resolve().parents[1]


class WorkspaceStartupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_welcome_only_without_location_or_workspace(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = WorkspaceManager(root)
            self.assertTrue(needs_first_launch_choice(manager))
            manager.default_root.mkdir()
            self.assertTrue(needs_first_launch_choice(manager))
            manager.open()
            self.assertFalse(needs_first_launch_choice(WorkspaceManager(root)))

    def test_saved_workspace_opens_without_dialog(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "other"
            manager = WorkspaceManager(root)
            manager.create_empty(existing)
            manager.activate(existing)
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                opened = open_startup_workspace(root)
            self.assertEqual(opened.root, existing)
            dialog.assert_not_called()

    def test_packaged_first_launch_combines_workspace_and_shortcut_choice(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            chosen = root / "church-workspace"
            with patch("chi_rho_studio.workspace_startup.desktop_shortcut.available", return_value=True), \
                 patch("chi_rho_studio.workspace_startup.desktop_shortcut.status", return_value="absent"), \
                 patch("chi_rho_studio.workspace_startup.desktop_shortcut.create") as create, \
                 patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog, \
                 patch("chi_rho_studio.workspace_startup.QFileDialog.getExistingDirectory", return_value=str(chosen)):
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.action = "create"
                dialog.return_value.shortcut_check.isChecked.return_value = True
                opened = open_startup_workspace(root)
                self.assertEqual(opened.root, chosen)
                create.assert_called_once_with()
                self.assertTrue((root / APPLICATION_SETTINGS_FILE).is_file())
                dialog.reset_mock()
                opened_again = open_startup_workspace(root)
                self.assertEqual(opened_again.root, chosen)
                dialog.assert_not_called()

    def test_packaged_existing_workspace_keeps_location_and_offers_setup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = WorkspaceManager(root)
            manager.open()
            location_before = manager.location_path.read_bytes()
            with patch("chi_rho_studio.workspace_startup.desktop_shortcut.available", return_value=True), \
                 patch("chi_rho_studio.workspace_startup.desktop_shortcut.status", return_value="absent"), \
                 patch("chi_rho_studio.workspace_startup.desktop_shortcut.create") as create, \
                 patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.action = "current"
                dialog.return_value.shortcut_check.isChecked.return_value = False
                opened = open_startup_workspace(root)
            self.assertEqual(opened.root, manager.root)
            self.assertEqual(manager.location_path.read_bytes(), location_before)
            self.assertTrue((root / APPLICATION_SETTINGS_FILE).is_file())
            create.assert_not_called()

    def test_cancelled_quick_setup_does_not_mark_first_run_complete(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("chi_rho_studio.workspace_startup.desktop_shortcut.available", return_value=True), \
                 patch("chi_rho_studio.workspace_startup.desktop_shortcut.status", return_value="absent"), \
                 patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                self.assertIsNone(open_startup_workspace(root))
            self.assertFalse((root / APPLICATION_SETTINGS_FILE).exists())

    def test_first_launch_creates_only_the_chosen_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            chosen = root / "church-workspace"
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog, \
                 patch("chi_rho_studio.workspace_startup.QFileDialog.getExistingDirectory", return_value=str(chosen)):
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.action = "create"
                opened = open_startup_workspace(root)
                self.assertEqual(dialog.call_args.kwargs["translator"].locale, "en-US")
            self.assertEqual(opened.root, chosen)
            self.assertTrue(WorkspaceManager.is_workspace(chosen))
            self.assertFalse((root / "workspace").exists())
            self.assertFalse(opened.paths.session.exists())

    def test_retry_after_drive_returns(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            expected = root / "mounted" / "workspace"
            parked = root / "parked"
            manager = WorkspaceManager(root)
            manager.create_empty(expected)
            manager.activate(expected)
            expected.rename(parked)

            def reconnect():
                expected.parent.mkdir(exist_ok=True)
                parked.rename(expected)
                return QDialog.DialogCode.Accepted

            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                dialog.return_value.exec.side_effect = reconnect
                dialog.return_value.action = "retry"
                opened = open_startup_workspace(root)
            self.assertEqual(opened.root, expected)
            self.assertEqual(dialog.call_count, 1)

    def test_missing_location_stays_saved_until_browse_or_retry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = root / "lost"
            moved = root / "found"
            manager = WorkspaceManager(root)
            manager.create_empty(moved)
            manager.activate(moved)
            moved.rename(old)
            original_id = WorkspaceManager(root).location_path.read_bytes()
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog, \
                 patch("chi_rho_studio.workspace_startup.QFileDialog.getExistingDirectory", return_value=str(old)):
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.action = "existing"
                opened = open_startup_workspace(root)
            self.assertEqual(opened.root, old)
            self.assertNotEqual(WorkspaceManager(root).location_path.read_bytes(), original_id)
            self.assertEqual(WorkspaceManager(root).root, old)

    def test_dialog_defaults_and_dynamic_action(self):
        welcome = WorkspaceStartupDialog()
        self.assertTrue(welcome.create_radio.isChecked())
        self.assertEqual(welcome.primary_button.text(), "Create New…")
        welcome.existing_radio.setChecked(True)
        self.assertEqual(welcome.primary_button.text(), "Open Existing…")
        missing = WorkspaceStartupDialog(missing_path=Path("/missing/workspace"))
        self.assertTrue(missing.existing_radio.isChecked())
        self.assertEqual(missing.primary_button.text(), "Open Existing…")

    def test_quick_setup_uses_saved_workspace_and_can_offer_shortcut_update(self):
        dialog = WorkspaceStartupDialog(
            quick_setup=True, current_path=Path("/portable/workspace"),
            shortcut_state="stale",
        )
        self.assertTrue(dialog.current_radio.isChecked())
        self.assertEqual(dialog.primary_button.text(), "Continue")
        self.assertFalse(dialog.shortcut_check.isChecked())
        self.assertIn("Update", dialog.shortcut_check.text())
        dialog.create_radio.setChecked(True)
        self.assertEqual(dialog.primary_button.text(), "Create New…")
        conflict = WorkspaceStartupDialog(quick_setup=True, shortcut_state="conflict")
        self.assertFalse(conflict.shortcut_check.isEnabled())

    def test_long_missing_path_stays_compact_after_retry(self):
        path = Path("/run/media/church/" + "long-removable-drive-name/" * 4 + "workspace")
        for _ in range(2):
            dialog = WorkspaceStartupDialog(missing_path=path)
            dialog.show()
            self.app.processEvents()
            self.assertTrue(dialog.path_field.isReadOnly())
            self.assertEqual(dialog.path_field.text(), str(path))
            self.assertLess(dialog.height(), 300)
            self.assertLess(dialog.width(), 500)
            dialog.close()

    def test_exit_keeps_missing_location_and_does_not_create_default(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = root / "missing"
            manager = WorkspaceManager(root)
            manager.create_empty(root / "original")
            manager.activate(root / "original")
            (root / "original").rename(old)
            saved = manager.location_path.read_bytes()
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                self.assertIsNone(open_startup_workspace(root))
            self.assertEqual(manager.location_path.read_bytes(), saved)
            self.assertFalse(manager.default_root.exists())

    def test_recorded_default_missing_does_not_recreate_workspace(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = WorkspaceManager(root)
            manager.open()
            self.assertTrue(manager.location_path.is_file())
            parked = root / "parked"
            manager.default_root.rename(parked)
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                self.assertIsNone(open_startup_workspace(root))
            self.assertEqual(dialog.call_args.kwargs["missing_path"], manager.default_root)
            self.assertFalse(manager.default_root.exists())
            self.assertTrue(parked.exists())

    def test_legacy_language_is_read_before_quick_setup_opens_the_workspace(self):
        self.addCleanup(install_qt_translations, self.app, "en-US")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = WorkspaceManager(root)
            manager.open()
            saved = b'{"settings": {"ui_locale": "ru-RU"}}'
            manager.paths.session.write_bytes(saved)
            original_open = WorkspaceManager.open

            with patch("chi_rho_studio.workspace_startup.read_workspace_locale",
                       wraps=read_workspace_locale) as read_locale:
                def open_after_read(workspace):
                    read_locale.assert_called_once_with(workspace.paths.session)
                    self.assertEqual(workspace.paths.session.read_bytes(), saved)
                    return original_open(workspace)

                with patch.object(WorkspaceManager, "open", open_after_read), \
                     patch("chi_rho_studio.workspace_startup.desktop_shortcut.available", return_value=True), \
                     patch("chi_rho_studio.workspace_startup.desktop_shortcut.status", return_value="absent"), \
                     patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                    dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                    self.assertIsNone(open_startup_workspace(root))
                    shown = WorkspaceStartupDialog(**dialog.call_args.kwargs)
                    self.assertEqual(shown.windowTitle(), "Быстрая настройка Chi Rho Studio")
                    self.assertEqual(shown.current_radio.text(), "Использовать эту рабочую область")
            self.assertEqual(manager.paths.session.read_bytes(), saved)
            self.assertFalse((root / APPLICATION_SETTINGS_FILE).exists())

    def test_fresh_install_does_not_import_language_from_another_workspace(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = WorkspaceManager(root).create_empty(root / "other")
            session = workspace / "session.json"
            saved = b'{"settings": {"ui_locale": "ru-RU"}}'
            session.write_bytes(saved)
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog, \
                 patch("chi_rho_studio.workspace_startup.QFileDialog.getExistingDirectory",
                       return_value=str(workspace)):
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.action = "existing"
                opened = open_startup_workspace(root)
            self.assertEqual(opened.root, workspace)
            self.assertEqual(dialog.call_args.kwargs["translator"].locale, "en-US")
            self.assertEqual(ApplicationLanguage(root).requested_locale, "en-US")
            self.assertEqual(session.read_bytes(), saved)

    def test_migration_and_pack_repair_preserve_requested_language(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            locales = root / "locales"
            locales.mkdir()
            shutil.copyfile(ROOT / "locales/en-US.json", locales / "en-US.json")
            manager = WorkspaceManager(root)
            manager.open()
            saved = b'{"settings": {"ui_locale": "ru-RU"}}'
            manager.paths.session.write_bytes(saved)
            language = ApplicationLanguage(root)
            open_startup_workspace(root, locales_dir=locales, language=language)
            self.assertEqual(language.requested_locale, "ru-RU")
            preferences = (root / APPLICATION_SETTINGS_FILE).read_bytes()
            for invalid_pack in (None, '{"meta":{}}',
                                 '{"meta":{"locale":"ru-RU","name":"Russian","format_version":1e999},"app":{"title":"CRS"}}'):
                with self.subTest(pack=invalid_pack):
                    if invalid_pack is not None:
                        (locales / "ru-RU.json").write_text(invalid_pack, encoding="utf-8")
                    restarted = ApplicationLanguage(root)
                    open_startup_workspace(root, locales_dir=locales, language=restarted)
                    self.assertEqual(TranslationManager(locales, restarted.startup_locale).locale, "en-US")
                    self.assertEqual((root / APPLICATION_SETTINGS_FILE).read_bytes(), preferences)
            shutil.copyfile(ROOT / "locales/ru-RU.json", locales / "ru-RU.json")
            self.assertEqual(TranslationManager(locales, ApplicationLanguage(root).startup_locale).locale, "ru-RU")
            self.assertEqual(manager.paths.session.read_bytes(), saved)

    def test_failed_migration_keeps_the_legacy_selection_and_can_retry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = WorkspaceManager(root)
            manager.open()
            saved = b'{"settings": {"ui_locale": "ru-RU"}}'
            manager.paths.session.write_bytes(saved)
            language = ApplicationLanguage(root)
            with patch.object(application_settings, "save_ui_locale", side_effect=PermissionError), \
                 self.assertLogs("chi_rho_studio.i18n", level="WARNING"):
                self.assertEqual(open_startup_workspace(root, language=language).root, manager.root)
            self.assertEqual(language.startup_locale, "ru-RU")
            self.assertIsNone(language.requested_locale)
            self.assertEqual(manager.paths.session.read_bytes(), saved)
            open_startup_workspace(root)
            self.assertEqual(ApplicationLanguage(root).requested_locale, "ru-RU")

    def test_recovery_uses_saved_application_language_with_workspace_absent(self):
        self.addCleanup(install_qt_translations, self.app, "en-US")
        self.addCleanup(self.app.setLayoutDirection, Qt.LayoutDirection.LeftToRight)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            locales = root / "locales"
            TranslationManager(locales).install_locale_file(ROOT / "tests/fixtures/locales/he-IL.json")
            manager = WorkspaceManager(root)
            manager.open()
            application_settings.save_ui_locale(root, "he-IL")
            preferences = (root / APPLICATION_SETTINGS_FILE).read_bytes()
            manager.root.rename(root / "parked")
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog, \
                 patch("chi_rho_studio.workspace_startup.read_workspace_locale") as legacy:
                dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                self.assertIsNone(open_startup_workspace(root, locales_dir=locales))
            self.assertEqual(dialog.call_args.kwargs["translator"].locale, "he-IL")
            self.assertEqual(self.app.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            self.assertEqual((root / APPLICATION_SETTINGS_FILE).read_bytes(), preferences)
            legacy.assert_not_called()

    def test_alternate_workspace_does_not_take_over_deferred_migration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = WorkspaceManager(root)
            original = manager.create_empty(root / "drive")
            alternate = manager.create_empty(root / "alternate")
            manager.activate(original)
            for workspace, locale in ((original, "he-IL"), (alternate, "ru-RU")):
                (workspace / "session.json").write_text(
                    json.dumps({"settings": {"ui_locale": locale}}), encoding="utf-8")
            parked = original.rename(root / "parked")
            with patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog, \
                 patch("chi_rho_studio.workspace_startup.QFileDialog.getExistingDirectory",
                       return_value=str(alternate)):
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.action = "existing"
                self.assertEqual(open_startup_workspace(root).root, alternate)
            open_startup_workspace(root)
            language = ApplicationLanguage(root)
            self.assertIsNone(language.requested_locale)
            self.assertEqual(language.migration_workspace, original)
            parked.rename(original)
            manager.activate(original)
            open_startup_workspace(root)
            self.assertEqual(ApplicationLanguage(root).requested_locale, "he-IL")

    def test_invalid_settings_pack_or_workspace_uses_english_without_a_write(self):
        for marker, session, pack in (
            (None, b'{"settings": []}', None),
            (None, b'{"settings": {"ui_locale": "ru-RU"}}', None),
            (None, b'{"settings": {"ui_locale": "ru-RU"}}', '{"meta": {}}'),
            (None, b'{"settings": {"ui_locale": "ru-RU"}}',
             '{"meta":{"locale":"ru-RU","name":"Русский","format_version":1e999},'
             '"common":{"continue":"Продолжить"}}'),
            (None, b'{"settings": {"ui_locale": "ru-RU"}}', "invalid canonical"),
            ('[]', b'{"settings": {"ui_locale": "ru-RU"}}', "valid"),
        ):
            with self.subTest(marker=marker, session=session, pack=pack):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    locales = root / "locales"
                    locales.mkdir()
                    shutil.copyfile(ROOT / "locales/en-US.json", locales / "en-US.json")
                    if pack == "valid":
                        shutil.copyfile(ROOT / "locales/ru-RU.json", locales / "ru-RU.json")
                    elif pack == "invalid canonical":
                        (locales / "ru-RU.json").write_text('{"meta": {}}', encoding="utf-8")
                        shutil.copyfile(ROOT / "locales/ru-RU.json", locales / "backup.json")
                    elif pack is not None:
                        (locales / "ru-RU.json").write_text(pack, encoding="utf-8")
                    manager = WorkspaceManager(root)
                    manager.open()
                    manager.paths.session.write_bytes(session)
                    if marker is not None:
                        manager.paths.marker.write_text(marker, encoding="utf-8")
                    location = manager.location_path.read_bytes()
                    with patch("chi_rho_studio.workspace_startup.desktop_shortcut.available", return_value=True), \
                         patch("chi_rho_studio.workspace_startup.desktop_shortcut.status", return_value="absent"), \
                         patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                        dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                        self.assertIsNone(open_startup_workspace(root, locales_dir=locales))
                        self.assertEqual(dialog.call_args.kwargs["translator"].locale, "en-US")
                        if marker is not None:
                            self.assertEqual(dialog.call_args.kwargs["missing_path"], manager.root)
                    self.assertEqual(manager.paths.session.read_bytes(), session)
                    self.assertEqual(manager.location_path.read_bytes(), location)

    def test_unavailable_workspace_falls_back_even_if_session_is_readable(self):
        with tempfile.TemporaryDirectory() as temporary:
            manager = WorkspaceManager(Path(temporary))
            manager.open()
            saved = b'{"settings": {"ui_locale": "ru-RU"}}'
            manager.paths.session.write_bytes(saved)
            with patch.object(WorkspaceManager, "open",
                              side_effect=WorkspaceUnavailableError("Test recovery detail")), \
                 patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog") as dialog:
                dialog.return_value.exec.return_value = QDialog.DialogCode.Rejected
                self.assertIsNone(open_startup_workspace(manager.application_root))
                self.assertEqual(dialog.call_args.kwargs["translator"].locale, "en-US")
                self.assertEqual(dialog.call_args.kwargs["issue"], "Test recovery detail")
            self.assertEqual(manager.paths.session.read_bytes(), saved)

    def test_disconnected_workspace_reloads_its_rtl_preference_after_retry(self):
        self.addCleanup(self.app.setLayoutDirection, Qt.LayoutDirection.LeftToRight)
        self.addCleanup(install_qt_translations, self.app, "en-US")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            locales = root / "locales"
            locales.mkdir()
            shutil.copyfile(ROOT / "locales/en-US.json", locales / "en-US.json")
            shutil.copyfile(ROOT / "tests/fixtures/locales/he-IL.json", locales / "he-IL.json")
            manager = WorkspaceManager(root)
            workspace = root / "drive" / "church"
            parked = root / "parked"
            manager.create_empty(workspace)
            manager.activate(workspace)
            session = workspace / "session.json"
            saved = json.dumps({"settings": {"ui_locale": "he-IL"}}).encode()
            session.write_bytes(saved)
            location = manager.location_path.read_bytes()
            workspace.rename(parked)

            def visit_startup_dialog(**values):
                dialog = WorkspaceStartupDialog(**values)
                if values["missing_path"] is not None:
                    self.assertEqual(values["translator"].locale, "en-US")
                    self.assertEqual(dialog.layoutDirection(), Qt.LayoutDirection.LeftToRight)
                    self.assertFalse(workspace.exists())
                    self.assertFalse(manager.default_root.exists())
                    self.assertEqual(manager.location_path.read_bytes(), location)
                    self.assertEqual((parked / "session.json").read_bytes(), saved)
                    parked.rename(workspace)
                    dialog.action = "retry"
                else:
                    self.assertTrue(dialog.current_radio.isChecked())
                    self.assertEqual(values["translator"].locale, "he-IL")
                    self.assertEqual(dialog.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                    path_field = dialog.findChild(QLineEdit)
                    self.assertEqual(path_field.layoutDirection(), Qt.LayoutDirection.LeftToRight)
                    self.assertEqual(path_field.text(), str(workspace))
                    dialog.action = "current"
                dialog.exec = Mock(return_value=QDialog.DialogCode.Accepted)
                return dialog

            with patch("chi_rho_studio.workspace_startup.desktop_shortcut.available", return_value=True), \
                 patch("chi_rho_studio.workspace_startup.desktop_shortcut.status", return_value="absent"), \
                 patch("chi_rho_studio.workspace_startup.WorkspaceStartupDialog",
                       side_effect=visit_startup_dialog) as dialog:
                opened = open_startup_workspace(root, locales_dir=locales)
            self.assertEqual(dialog.call_count, 2)
            self.assertEqual(opened.root, workspace)
            self.assertEqual(session.read_bytes(), saved)
            self.assertEqual(manager.location_path.read_bytes(), location)


if __name__ == "__main__":
    unittest.main()
