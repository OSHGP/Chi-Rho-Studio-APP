"""Offscreen coverage for checked Bible installation feedback and modal ownership."""

from threading import Event
from time import monotonic
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel, QMessageBox
from shiboken6 import isValid

from chi_rho_studio.application_appearance import apply_application_appearance
from chi_rho_studio.database import BibleDatabase, package_sha256
from chi_rho_studio.main_window import SettingsDialog, _BibleInstallSuccessCheck

from test_bible_queue_followup import BibleQueueFixture, relative_luminance


SUCCESS = "Bible installation completed successfully."
METADATA = "Bible metadata updated; stored verses were not changed."
RU_SUCCESS = "Библия успешно установлена."
RU_METADATA = "Метаданные Библии обновлены; сохранённые стихи не изменены."


class BibleInstallFeedbackTests(BibleQueueFixture):
    def setUp(self):
        super().setUp()
        self.dialogs = []
        self.addCleanup(self.close_settings)
        self.window.show()
        self.app.processEvents()

    def open_settings(self, section="Bibles"):
        w = self.window
        dialog = SettingsDialog(
            w._settings_snapshot(), w.db, w.hymn_db, w.media_library,
            w.template_manager, w.catalog, w.i18n, w.workspace, w,
        )
        self.dialogs.append(dialog)
        w._active_settings_dialog = dialog
        dialog.select_section(section)
        dialog.show()
        self.app.processEvents()
        return dialog

    def close_settings(self):
        self.window._active_settings_dialog = None
        for dialog in self.dialogs:
            dialog.done(QDialog.DialogCode.Rejected)
        self.app.processEvents()
        for dialog in self.dialogs:
            dialog.deleteLater()
        self.dialogs.clear()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def await_import(self):
        limit = monotonic() + 5
        while self.window._import_running and monotonic() < limit:
            QTest.qWait(10)
        self.assertFalse(self.window._import_running, "Bible import did not finish")

    def package(self, abbreviation):
        path = self.root / f"{abbreviation}.usfm"
        path.write_text(
            f"\\id GEN\n\\toc2 Genesis\n\\c 1\n\\v 1 {abbreviation} fixture text.\n",
            encoding="utf-8",
        )
        return path

    def assert_success_feedback(self, dialog, progress, footer):
        self.assertEqual(dialog.bible_progress.text(), progress)
        self.assertEqual(dialog.bible_progress.textFormat(), Qt.TextFormat.PlainText)
        self.assertTrue(dialog._bible_progress_success_check.isVisible())
        self.assertEqual(dialog.settings_action_status.text(), footer)
        self.assertEqual(dialog.settings_action_status.textFormat(), Qt.TextFormat.PlainText)
        self.assertEqual(dialog.findChildren(_BibleInstallSuccessCheck), [dialog._bible_progress_success_check])
        self.assertEqual(dialog._settings_action_feedback_timer.interval(), 8000)

    def test_manual_install_repair_and_metadata_finish_without_modal(self):
        dialog = self.open_settings()
        window = self.window
        path = self.package("LOCAL")
        metadata = {"abbreviation": "LOCAL", "name": "Manual fixture"}
        with patch.object(QMessageBox, "information") as info:
            window.import_manual_bible(path, "USFM", metadata, dialog)
            self.await_import()
            self.assert_success_feedback(dialog, "LOCAL installed successfully.", SUCCESS)
            edition = self.db.translation_by_abbreviation("LOCAL")
            edition_id = int(edition["id"])
            fingerprint = self.db.translation_fingerprint(edition_id)
            installed = dialog.installed_bibles
            self.assertIn("LOCAL", [installed.item(row, 0).text() for row in range(installed.rowCount())])
            self.assertIs(self.app.activeModalWidget(), dialog)
            self.assertTrue(dialog.sidebar_tree.isEnabled())

            with patch.object(window, "_prompt_exact_bible_action", return_value="repair") as prompt:
                window.import_manual_bible(path, "USFM", metadata, dialog)
                self.await_import()
            self.assertIs(prompt.call_args.args[1], dialog)
            self.assert_success_feedback(dialog, "LOCAL installed successfully.", SUCCESS)
            self.assertEqual(int(self.db.translation_by_abbreviation("LOCAL")["id"]), edition_id)

            with patch.object(window, "_prompt_exact_bible_action", return_value="metadata"):
                window.import_manual_bible(path, "USFM", {**metadata, "name": "Revised"}, dialog)
            self.assert_success_feedback(
                dialog, "Metadata for LOCAL updated. Stored verses were not changed.", METADATA,
            )
            self.assertEqual(self.db.translation_fingerprint(edition_id), fingerprint)
            self.assertEqual(self.db.translation_by_abbreviation("LOCAL")["name"], "Revised")
        info.assert_not_called()

    def test_catalog_install_and_metadata_keep_guest_target_and_host_default(self):
        window = self.window
        window.guest_service_plan_path = self.root / "guest.chirho"
        window.guest_bible_db = guest_db = BibleDatabase(self.root / "guest.sqlite3")
        before_host = self.db.translation_summaries()
        path = self.package("GUEST")
        occupied_path = self.package("OCCUPIED")
        guest_db.import_manual(occupied_path, "USFM", {"abbreviation": "GUEST", "name": "Existing Guest Bible"})
        entry = {
            "id": "guest-fixture", "abbreviation": "GUEST", "name": "Guest fixture",
            "language": "English", "source": "Test provider", "license": "Public Domain",
            "rights_status": "public_domain", "format": "USFM", "downloadable": True,
            "download_url": path.as_uri(), "sha256": package_sha256(path),
        }
        dialog = self.open_settings()
        with (
            patch.object(window.catalog, "entry", return_value=entry),
            patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as consent,
            patch.object(QMessageBox, "information") as success_box,
        ):
            window.install_catalog_bible(entry["id"], dialog)
            self.await_import()
            self.assert_success_feedback(dialog, "GUEST(1) installed successfully.", SUCCESS)
            self.assertIs(consent.call_args.args[0], dialog)
            self.assertEqual(consent.call_args.args[-1], QMessageBox.StandardButton.No)
            edition_id = int(guest_db.translation_by_abbreviation("GUEST(1)")["id"])
            fingerprint = guest_db.translation_fingerprint(edition_id)
            guest_db.update_translation_display_identity(
                edition_id, name="Renamed Guest edition", abbreviation="GUEST-ALIAS",
            )
            repacked = self.root / "repacked.usfm"
            repacked.write_bytes(path.read_bytes() + b"\n")
            entry.update(download_url=repacked.as_uri(), sha256=package_sha256(repacked))
            window.install_catalog_bible(entry["id"], dialog)
            self.await_import()
            self.assert_success_feedback(dialog, "GUEST-ALIAS installed successfully.", SUCCESS)

            entry["name"] = "Revised Guest fixture"
            with patch.object(window, "_prompt_exact_bible_action", return_value="metadata"):
                window.install_catalog_bible(entry["id"], dialog)
            self.assert_success_feedback(
                dialog, "Metadata for GUEST-ALIAS updated. Stored verses were not changed.", METADATA,
            )
            self.assertEqual(guest_db.translation_by_abbreviation("GUEST-ALIAS")["name"], entry["name"])
            self.assertEqual(guest_db.translation_fingerprint(edition_id), fingerprint)
        success_box.assert_not_called()
        self.assertEqual(consent.call_count, 2)
        self.assertEqual(self.db.translation_summaries(), before_host)
        self.assertEqual(window.default_bible, "BASE")

    def test_closed_initiator_uses_fallback_even_after_settings_reopens(self):
        window = self.window
        first = self.open_settings()
        release = Event()
        self.addCleanup(release.set)

        def finish_after_reopen():
            if not release.wait(3):
                raise RuntimeError("Test did not release the import worker")
            return self.base_id

        with patch.object(QMessageBox, "information") as info:
            window._run_import(finish_after_reopen, "Importing…", first, target_database=self.db)
            self.close_settings()
            self.assertFalse(isValid(first))
            second = self.open_settings()
            previous = second.bible_progress.text()
            with patch.object(second, "refresh_bibles", wraps=second.refresh_bibles) as refresh:
                release.set()
                self.await_import()
            self.assertEqual(second.bible_progress.text(), previous)
            self.assertTrue(second._bible_progress_success_check.isHidden())
            refresh.assert_not_called()
            surface = window._bible_install_status
            self.assertTrue(surface.isVisible())
            self.assertEqual(surface.findChild(QLabel).text(), SUCCESS)
            self.assertTrue(surface.findChild(_BibleInstallSuccessCheck).isVisible())
            self.assertEqual(surface._timeout.interval(), 8000)
        info.assert_not_called()

    def test_next_install_clears_success_and_failure_preserves_unrelated_feedback(self):
        window = self.window
        dialog = self.open_settings()
        path = self.package("FIRST")
        window.import_manual_bible(path, "USFM", {"abbreviation": "FIRST", "name": "First"}, dialog)
        self.await_import()
        self.assert_success_feedback(dialog, "FIRST installed successfully.", SUCCESS)

        release = Event()
        self.addCleanup(release.set)

        def fail():
            if not release.wait(5):
                raise RuntimeError("Test did not release the import worker")
            raise RuntimeError("Fixture import error")

        with patch.object(QMessageBox, "critical") as error:
            window._run_import(fail, "Importing the next Bible…", dialog, target_database=self.db)
            try:
                self.assertEqual(dialog.bible_progress.text(), "Importing the next Bible…")
                self.assertEqual(dialog.settings_action_status.text(), "")
                self.assertTrue(dialog._bible_progress_success_check.isHidden())
                self.assertFalse(dialog._settings_action_feedback_timer.isActive())
                dialog._show_settings_action_feedback("Unrelated Settings feedback")
                window._import_progress("Reading Bible text…", dialog)
                self.assertEqual(dialog.settings_action_status.text(), "Unrelated Settings feedback")
            finally:
                release.set()
                self.await_import()
            error.assert_called_once()
            self.assertIs(error.call_args.args[0], dialog)
            self.assertEqual(error.call_args.args[2], "Fixture import error")
            self.assertEqual(dialog.bible_progress.text(), "Failed: Fixture import error")
            self.assertEqual(dialog.settings_action_status.text(), "Unrelated Settings feedback")
            self.assertTrue(dialog._bible_progress_success_check.isHidden())

    def test_failure_clears_bible_success_before_showing_the_error(self):
        window = self.window
        dialog = self.open_settings()
        window._import_completed(dialog, abbreviation="BASE", metadata_only=True)
        self.assert_success_feedback(
            dialog, "Metadata for BASE updated. Stored verses were not changed.", METADATA,
        )

        def check_footer(parent, _title, _message):
            self.assertIs(parent, dialog)
            self.assertEqual(dialog.settings_action_status.text(), "")
            self.assertTrue(dialog._bible_progress_success_check.isHidden())
            self.assertFalse(dialog._settings_action_feedback_timer.isActive())

        with patch.object(QMessageBox, "critical", side_effect=check_footer) as error:
            window._import_failed("Fixture import error", dialog)
        error.assert_called_once()
        self.assertEqual(dialog.bible_progress.text(), "Failed: Fixture import error")

    def test_failure_after_reopen_owns_active_modal_and_preserves_progress(self):
        window = self.window
        first = self.open_settings()
        release = Event()
        self.addCleanup(release.set)

        def fail_after_reopen():
            if not release.wait(3):
                raise RuntimeError("Test did not release the import worker")
            raise RuntimeError("Fixture import error")

        window._run_import(fail_after_reopen, "Importing…", first, target_database=self.db)
        self.close_settings()
        self.assertFalse(isValid(first))
        second = self.open_settings()
        initial = second.bible_progress.text()
        second._show_settings_action_feedback("New Settings feedback")
        self.assertIs(self.app.activeModalWidget(), second)
        boxes = []

        def close_error_box():
            for box in self.app.topLevelWidgets():
                if isinstance(box, QMessageBox) and box.isVisible():
                    boxes.append((box.parentWidget(), box.text(), box.isModal(), box.icon()))
                    box.accept()

        timer = QTimer(second)
        timer.timeout.connect(close_error_box)
        timer.start(10)
        try:
            release.set()
            self.await_import()
            self.assertEqual(second.bible_progress.text(), initial)
            self.assertEqual(second.settings_action_status.text(), "New Settings feedback")
            window._import_failed("Visible import error", second)
            self.assertEqual(second.bible_progress.text(), "Failed: Visible import error")
        finally:
            timer.stop()
        self.assertEqual(boxes, [
            (second, "Fixture import error", True, QMessageBox.Icon.Critical),
            (second, "Visible import error", True, QMessageBox.Icon.Critical),
        ])
        self.assertIs(self.app.activeModalWidget(), second)
        self.close_settings()
        self.assertIs(window._bible_install_dialog_parent(), window)

    def test_preflight_warnings_and_errors_use_settings_and_keep_details(self):
        window = self.window
        dialog = self.open_settings()
        with (
            patch.object(QMessageBox, "warning") as warning,
            patch.object(QMessageBox, "critical") as error,
            patch.object(window.catalog, "entry") as entry,
        ):
            entry.side_effect = KeyError("missing")
            window.install_catalog_bible("missing", dialog)
            entry.side_effect = None
            entry.return_value = {}
            window.install_catalog_bible("information-only", dialog)
            entry.return_value = {"downloadable": True, "download_url": "file:///fixture"}
            window.install_catalog_bible("no-rights", dialog)
            window.import_manual_bible(self.root / "missing.usfm", "USFM", {}, dialog)
        self.assertIs(error.call_args.args[0], dialog)
        self.assertIn("not available", error.call_args.args[2])
        self.assertEqual(warning.call_count, 3)
        for call, detail in zip(warning.call_args_list, ("information only", "public domain", "does not exist")):
            self.assertIs(call.args[0], dialog)
            self.assertIn(detail, call.args[2])

    def test_footer_replacement_timeout_navigation_and_persistent_progress(self):
        dialog = self.open_settings()
        status = dialog.settings_action_status
        check = dialog._bible_progress_success_check
        dialog._show_settings_action_feedback("Older success", timeout_ms=30, bible_install_success=True)
        dialog._show_settings_action_feedback("Ordinary message", timeout_ms=0)
        QTest.qWait(60)
        self.assertEqual(status.text(), "Ordinary message")
        self.assertTrue(check.isHidden())

        dialog._show_settings_action_feedback("Older success", timeout_ms=30, bible_install_success=True)
        self.window._import_completed(dialog, abbreviation="BASE")
        QTest.qWait(60)
        self.assert_success_feedback(dialog, "BASE installed successfully.", SUCCESS)
        dialog.select_section("Application")
        self.assertFalse(check.isVisible())
        self.assertEqual(status.text(), "")
        self.assertEqual(dialog.bible_progress.text(), "BASE installed successfully.")
        dialog.select_section("Bibles")
        self.assertTrue(check.isVisible())
        self.window._import_completed(dialog, abbreviation="BASE")
        self.assert_success_feedback(dialog, "BASE installed successfully.", SUCCESS)
        dialog._settings_action_feedback_timer.start(10)
        QTest.qWait(60)
        self.assertEqual(status.text(), "")
        self.assertTrue(check.isVisible())
        self.assertEqual(dialog.bible_progress.text(), "BASE installed successfully.")

    def test_status_fallback_replacement_dismissal_and_timeout(self):
        w = self.window
        w.statusBar().showMessage("Importing…")
        w._import_completed()
        surface = w._bible_install_status
        label = surface.findChild(QLabel)
        self.assertTrue(surface.isVisible())
        self.assertEqual(label.text(), SUCCESS)
        surface._timeout.start(30)
        w._import_completed(metadata_only=True)
        QTest.qWait(60)
        self.assertTrue(surface.isVisible())
        self.assertEqual(label.text(), METADATA)
        w.statusBar().showMessage("Unrelated status")
        self.assertTrue(surface.isHidden())
        self.assertEqual(w.statusBar().currentMessage(), "Unrelated status")
        w.statusBar().clearMessage()
        self.assertTrue(surface.isHidden())
        w._import_completed()
        self.assertTrue(surface.isVisible())
        surface._timeout.start(10)
        QTest.qWait(60)
        self.assertTrue(surface.isHidden())
        self.assertEqual(len(w.statusBar().findChildren(_BibleInstallSuccessCheck)), 1)

    def test_checked_feedback_uses_plain_localized_text_and_contrasting_palette(self):
        w = self.window
        w.i18n.set_locale("ru-RU")
        dialog = self.open_settings(w.i18n.tr("settings.navigation.bibles", "Bibles"))
        w._import_completed(dialog, abbreviation="BASE")
        self.assert_success_feedback(dialog, "Перевод BASE успешно установлен.", RU_SUCCESS)
        w._import_completed(dialog, abbreviation="BASE", metadata_only=True)
        self.assert_success_feedback(
            dialog, "Метаданные перевода BASE обновлены. Сохранённые стихи не изменены.", RU_METADATA,
        )
        w._import_completed()
        status = w._bible_install_status
        self.assertEqual(status.findChild(QLabel).text(), RU_SUCCESS)
        for mode, color in (("light", "#176B35"), ("dark", "#7EDC9B")):
            with self.subTest(mode=mode):
                apply_application_appearance(self.app, mode)
                self.app.processEvents()
                for check in (dialog._bible_progress_success_check, status.findChild(_BibleInstallSuccessCheck)):
                    image = check.grab().toImage()
                    colors = {
                        image.pixelColor(x, y).name()
                        for y in range(image.height())
                        for x in range(image.width())
                    }
                    self.assertIn(color.lower(), colors)
                    background = check.palette().color(QPalette.ColorRole.Window)
                    luminances = sorted([relative_luminance(QColor(color)), relative_luminance(background)])
                    self.assertGreater((luminances[1] + 0.05) / (luminances[0] + 0.05), 4.5)
        dialog.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.app.processEvents()
        self.assertGreater(dialog._bible_progress_success_check.x(), dialog.bible_progress.x())
