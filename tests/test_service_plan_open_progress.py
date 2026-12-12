"""Exercise progress and Open ownership through the real MainWindow."""

import copy
from pathlib import Path
import sqlite3
import threading
from time import perf_counter
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QFileDialog, QMessageBox

import chi_rho_studio.main_window as main
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.queue_thumbnails import occurrence_thumbnail_path
from chi_rho_studio.service_plans import load_service_plan, save_service_plan
from test_bible_queue_followup import BibleQueueFixture, install, make_preview


def dispatch_events(milliseconds):
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


class ServicePlanOpenProgressTests(BibleQueueFixture):
    def make_plan(self, name, *, foreign=False, bible_names=()):
        bibles = None
        queue = [self.db.select_passage(self.base_id, "JHN", "1:1-3")]
        if bible_names:
            bibles = BibleDatabase(self.root / f"{name}.sqlite")
            queue = [bibles.select_passage(install(bibles, code, text=name), "JHN", "1:1-3")
                     for code in bible_names]
        plan = self.root / f"{name}.chirho"
        save_service_plan(plan, name=name, queue=queue, app_version="test",
                          media_library=None, bible_database=bibles,
                          owner_workspace_id="foreign" if foreign else self.window.workspace.workspace_id)
        return plan

    def open_foreign(self, plan, action, mode="full", *, replace=False, confirm=False):
        with patch.object(self.window, "_ask_guest_open_options",
                          return_value=(action, mode, replace, True)):
            self.window._open_service_plan_path(plan, confirm_change=confirm)

    def test_open_media_progress_is_continuous_in_english_and_russian(self):
        locales = Path(__file__).resolve().parents[1] / "locales"
        total = 4096
        stages = (
            ("media", "Video A", 1, 1024),
            ("media", "Video A", 1, 2048),
            ("media_installing", "Video A", 1, 2048),
            ("media", "Video B", 2, 2048),
            ("media", "Video B", 2, 3072),
            ("media_installing", "Video B", 2, 4096),
        )
        for locale in ("en-US", "ru-RU"):
            with self.subTest(locale=locale):
                i18n = TranslationManager(locales, locale)
                dialog = main.ServicePlanOpenProgressDialog(i18n, "Sunday", self.window)
                try:
                    self.assertEqual(dialog.windowTitle(), i18n.tr("service_plans.opening_title"))
                    for phase in ("preparing", "bibles"):
                        dialog.update_progress({"phase": phase})
                        self.assertEqual(dialog.progress_bar.maximum(), 0)
                    seen = []
                    for phase, label, index, done in stages:
                        dialog.update_progress({
                            "phase": phase, "label": label, "bytes_done": done, "bytes_total": total,
                            "asset_index": index, "asset_total": 2,
                        })
                        self.assertEqual(dialog.progress_bar.maximum(), 1000)
                        self.assertEqual(dialog.progress_bar.format(), i18n.tr(
                            "service_plans.opening_bytes", done=f"{done // 1024}.0 KB", total="4.0 KB",
                        ))
                        self.assertIn(label, dialog.detail_label.text())
                        if phase == "media_installing":
                            self.assertEqual(dialog.detail_label.text(), i18n.tr(
                                "service_plans.opening_media_installing", name=label,
                            ))
                        seen.append(dialog.progress_bar.value())
                    self.assertEqual(seen, [250, 500, 500, 500, 750, 1000])
                    dialog.update_progress({"phase": "finalizing"})
                    self.assertEqual(dialog.progress_bar.maximum(), 0)
                    self.assertEqual(dialog.detail_label.text(), i18n.tr("service_plans.opening_finalizing"))
                finally:
                    dialog.finish()

    def test_installation_can_be_first_delivered_media_update(self):
        # The Open dialog samples the latest worker event, so a short extraction
        # can finish before the dialog receives any extraction event.
        dialog = main.ServicePlanOpenProgressDialog(self.window.i18n, "Sunday", self.window)
        try:
            dialog.update_progress({"phase": "media_installing", "label": "Video A",
                                    "bytes_done": 1024, "bytes_total": 4096})
            self.assertEqual(dialog.progress_bar.maximum(), 1000)
            self.assertEqual(dialog.progress_bar.value(), 250)
        finally:
            dialog.finish()

    def test_fast_open_cancels_delayed_show_and_keeps_first_output(self):
        window = self.window
        plan = self.make_plan("Fast")
        shows = []
        original = main.ServicePlanOpenProgressDialog.showEvent

        def shown(dialog, event):
            shows.append(dialog.isVisible())
            original(dialog, event)

        with patch.object(main.ServicePlanOpenProgressDialog, "showEvent", shown):
            window._open_service_plan_path(plan)
            self.assertEqual(window.state.snapshot()["reference"], "John 1:1-3")
            self.assertIsNone(window._service_plan_open_progress)
            self.assertIsNone(window._service_plan_load_thread)
            self.assertFalse(window._service_plan_open_active)
            self.assertTrue(window.isEnabled())
            dispatch_events(325)
        self.assertEqual(shows, [])

    def test_guard_starts_before_file_picker_and_releases_on_cancel(self):
        window = self.window
        observed = []

        def choose(*_args):
            window.open_service_plan_dialog()
            observed.append((window._service_plan_open_active, window.isEnabled(), window.close()))
            return "", ""

        with patch.object(QFileDialog, "getOpenFileName", side_effect=choose) as picker:
            window.open_service_plan_dialog()
        self.assertEqual(picker.call_count, 1)
        self.assertEqual(observed, [(True, False, False)])
        self.assertFalse(window._service_plan_open_active)
        self.assertTrue(window.isEnabled())

    def test_slow_guest_open_remains_guarded_before_show_and_through_warning(self):
        window = self.window
        self.import_csv("Genesis 1:1")
        before = copy.deepcopy(window.queue)
        path = self.make_plan("Guest", foreign=True, bible_names=("GUEST",))
        release = threading.Event()
        observed = []
        paints = []
        warning_state = []
        started = perf_counter()
        original_paint = main.ServicePlanOpenProgressDialog.paintEvent

        def painted(dialog, event):
            if not paints:
                paints.append((perf_counter() - started, dialog.detail_label.text()))
            original_paint(dialog, event)

        def loader(*args, progress, **kwargs):
            progress({"phase": "media", "label": "Video", "bytes_done": 1024, "bytes_total": 4096,
                      "asset_index": 1, "asset_total": 1})
            if not release.wait(3):
                raise AssertionError("Qt did not release the worker")
            result = load_service_plan(*args, progress=progress, **kwargs)
            result["warnings"].append("Fixture warning")
            return result

        def try_conflicts():
            before_show = not window._service_plan_open_progress.isVisible()
            window._open_service_plan_path(path)
            window.open_service_plan_dialog()
            window.remove_queue_item()
            window.clear_queue()
            window.quick_add_next()
            window.add_text_next()
            window.close_guest_service_plan()
            window._change_workspace("use", self.root)
            window._restart_application()
            self.app.quit()
            observed.append((before_show, copy.deepcopy(window.queue), window.close()))

        def warning(*args):
            warning_state.append((window._service_plan_open_progress is None,
                                  window._service_plan_open_active, window.isEnabled()))
            window.open_service_plan_dialog()

        with (
            patch.object(main.ServicePlanOpenProgressDialog, "paintEvent", painted),
            patch.object(main, "read_service_plan", side_effect=loader) as read,
            patch.object(QFileDialog, "getOpenFileName") as picker,
            patch.object(QMessageBox, "warning", side_effect=warning),
            patch.object(QMessageBox, "critical") as critical,
            patch.object(window, "_apply_workspace_change") as switch,
            patch.object(window, "_restore_host_session_after_guest") as restore,
        ):
            QTimer.singleShot(100, try_conflicts)
            QTimer.singleShot(420, try_conflicts)
            QTimer.singleShot(550, release.set)
            self.open_foreign(path, "guest")
        read.assert_called_once()
        critical.assert_not_called()
        picker.assert_not_called()
        switch.assert_not_called()
        restore.assert_not_called()
        self.assertEqual(observed, [(True, before, False), (False, before, False)])
        self.assertTrue(paints)
        self.assertGreaterEqual(paints[0][0], 0.29)
        self.assertIn("Restoring Media 1 of 1", paints[0][1])
        self.assertEqual(warning_state, [(True, True, False)])
        self.assertEqual(window.guest_owner_workspace_id, "foreign")
        self.assertEqual(window._guest_host_session_snapshot["queue"], before)
        self.assertFalse(window._service_plan_open_active)
        self.assertIsNone(window._service_plan_load_thread)
        self.assertTrue(window.isEnabled())

    def test_failed_guest_staging_releases_guard_and_allows_retry(self):
        window = self.window
        self.import_csv("Genesis 1:1")
        before = copy.deepcopy(window.queue)
        plan = self.make_plan("Retry", foreign=True)
        seen = []

        def fail(*_args, **_kwargs):
            raise main.ServicePlanError("Fixture read failure")

        def error_box(_parent, title, detail):
            seen.append((title, detail, window._service_plan_open_active,
                         window._service_plan_open_progress, list(window._guest_sessions_root().glob("*"))))

        with patch.object(main, "read_service_plan", side_effect=fail), patch.object(QMessageBox, "critical", error_box):
            self.open_foreign(plan, "guest", "scripture")
        self.assertEqual(seen, [("Guest Plan Open Failed", "Fixture read failure", True, None, [])])
        self.assertEqual(window.queue, before)
        self.assertFalse(window._service_plan_open_active)
        self.assertIsNone(window._service_plan_load_thread)
        self.open_foreign(plan, "guest", "scripture")
        self.assertTrue(window._is_guest_plan())
        self.assertEqual(len(window.queue), 2)

    def test_local_bundle_uses_worker_connection_and_rolls_back_before_retry(self):
        window = self.window
        self.import_csv("Genesis 1:1")
        before = copy.deepcopy(window.queue)
        path = self.make_plan("Local", foreign=True, bible_names=("BASE", "EXTRA"))
        host = window.db
        original = BibleDatabase._store_translation
        attempts = []

        def store(database, *args, **kwargs):
            attempts.append((database is host, database.path, threading.get_ident()))
            if len(attempts) == 2:
                raise sqlite3.OperationalError("Fixture transaction failure")
            return original(database, *args, **kwargs)

        with patch.object(BibleDatabase, "_store_translation", store), patch.object(QMessageBox, "critical") as error:
            self.open_foreign(path, "local", "scripture", replace=True)
        self.assertEqual(len(attempts), 2)
        self.assertTrue(all(not gui_db and path == host.path and tid != threading.get_ident()
                            for gui_db, path, tid in attempts))
        self.assertEqual(error.call_args.args[1], "Service Plan Bible Install Failed")
        self.assertIn("Fixture transaction failure", error.call_args.args[2])
        self.assertEqual(window.queue, before)
        self.assertNotIn("EXTRA", {row["abbreviation"] for row in host.translations()})
        self.assertNotIn("BASE(1)", {row["abbreviation"] for row in host.translations()})
        self.assertFalse(window._service_plan_open_active)
        self.open_foreign(path, "local", "scripture", replace=True)
        self.assertEqual([item["translation"] for item in window.queue], ["BASE(1)", "EXTRA"])
        self.assertIn("Local", window.queue[0]["verses"][0]["text"])

    def test_later_local_failure_leaves_adopted_bible_and_previous_queue(self):
        window = self.window
        self.import_csv("Genesis 1:1")
        before = copy.deepcopy(window.queue)
        path = self.make_plan("Partial", foreign=True, bible_names=("PARTIAL",))
        failure = main.ServicePlanError("Fixture Hymn failure")
        with (
            patch.object(main, "adopt_packaged_hymns_for_local", side_effect=failure),
            patch.object(QMessageBox, "critical") as error,
        ):
            self.open_foreign(path, "local")
        self.assertIn("Fixture Hymn failure", error.call_args.args[2])
        self.assertEqual(window.queue, before)
        self.assertIn("PARTIAL", {row["abbreviation"] for row in window.db.translations()})
        self.assertFalse(window._service_plan_open_active)

    def test_guard_preserves_host_save_and_cancel(self):
        window = self.window
        current = self.make_plan("Current")
        replacement = self.make_plan("Replacement")
        window._open_service_plan_path(current)
        window.queue[0]["notes"] = "save while guarded"
        states = []

        def choose(button):
            def respond(box):
                states.append(window._service_plan_open_active)
                return button
            return respond

        with patch.object(QMessageBox, "exec", choose(QMessageBox.StandardButton.Cancel)):
            window._open_service_plan_path(replacement)
        self.assertEqual(window.current_service_plan_path, current)
        with patch.object(QMessageBox, "exec", choose(QMessageBox.StandardButton.Save)):
            window._open_service_plan_path(replacement)
        self.assertEqual(states, [True, True])
        self.assertEqual(window.current_service_plan_path, replacement)
        self.assertEqual(load_service_plan(current, media_library=None, restore_media=False)["queue"][0]["notes"],
                         "save while guarded")
        self.assertFalse(window._service_plan_open_active)

    def test_guest_save_as_and_pending_thumbnails_are_independent_of_open(self):
        window = self.window
        self.import_csv("Genesis 1:1")
        host_thumbnail = occurrence_thumbnail_path(window.workspace.paths.thumbnails, window.queue[0])
        host_image = make_preview(host_thumbnail, "#234567")
        window.queue_previews_enabled = True
        guest = self.make_plan("FirstGuest", foreign=True)
        replacement = self.make_plan("NextGuest", foreign=True)
        # Only the replacement capture is relevant to the pending-job assertion.
        with patch.object(window, "_schedule_queue_thumbnail"):
            self.open_foreign(guest, "guest")
        window.queue[-1]["notes"] = "save Guest copy while guarded"
        copy_path = self.root / "guest-copy.chirho"

        def save_and_continue(box):
            save_button = next(button for button in box.buttons()
                               if box.buttonRole(button) == QMessageBox.ButtonRole.AcceptRole)
            save_button.click()
            return int(box.result())

        with (
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(copy_path), "")),
            patch.object(QMessageBox, "exec", save_and_continue),
            patch.object(window.cef_custom_html, "enqueue_queue_thumbnail") as render,
        ):
            window.queue_previews_enabled = True
            self.open_foreign(replacement, "guest", "scripture", confirm=True)
            self.assertEqual(window.guest_service_plan_path, replacement)
            self.assertFalse(window._service_plan_open_active)
            render.assert_not_called()
            dispatch_events(25)
            render.assert_called_once()
        self.assertEqual(host_thumbnail.read_bytes(), host_image)
        loaded = load_service_plan(copy_path, media_library=None, restore_media=False)
        self.assertEqual(loaded["owner_workspace_id"], "foreign")
        self.assertEqual(loaded["queue"][-1]["notes"], "save Guest copy while guarded")


if __name__ == "__main__":
    import unittest
    unittest.main()
