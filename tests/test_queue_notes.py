"""Exercise occurrence Notes with the operator window and Service Plans."""

import copy
import json
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from chi_rho_studio import application_settings
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.i18n import ApplicationLanguage
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.output_server_settings import save_output_server_settings
from chi_rho_studio.queue_thumbnails import occurrence_id
from chi_rho_studio.service_plans import load_service_plan, queue_digest, save_service_plan
from chi_rho_studio.workspace import WorkspaceManager
from test_bible_queue_followup import BibleQueueFixture, install


class QueueNotesTests(BibleQueueFixture):
    def test_panel_collapses_below_queue_controls_and_restores_resized_height(self):
        w = self.window
        w.resize(1100, 650)
        w.show()
        self.app.processEvents()
        splitter = w._queue_notes_splitter
        toggle = w._queue_notes_toggle
        editor = w.queue_notes_editor
        collapsed = splitter.sizes()

        self.assertEqual(splitter.orientation(), Qt.Orientation.Vertical)
        self.assertTrue(splitter.widget(0).isAncestorOf(w.queue_list))
        self.assertTrue(splitter.widget(1).isAncestorOf(editor))
        self.assertTrue(toggle.isVisible())
        self.assertFalse(toggle.isChecked())
        self.assertFalse(editor.isVisible())
        self.assertFalse(editor.isEnabled())

        toggle.click()
        self.app.processEvents()
        self.assertTrue(editor.isVisible())
        self.assertTrue(splitter.handle(1).isEnabled())
        before = splitter.sizes()
        splitter.moveSplitter(before[0] - 45, 1)
        resized = splitter.sizes()
        self.assertGreater(resized[1], before[1])

        toggle.click()
        self.app.processEvents()
        self.assertEqual(splitter.sizes(), collapsed)
        self.assertFalse(splitter.handle(1).isEnabled())
        toggle.click()
        self.app.processEvents()
        self.assertEqual(splitter.sizes(), resized)

    def test_layout_survives_restart_and_workspace_switch(self):
        def show_on_screen(window, screen_height):
            with patch.object(
                window, "_startup_screen_available_geometry", return_value=QRect(0, 0, 1600, screen_height),
            ):
                window.show_restored()
            self.app.processEvents()

        def notes_capacity(splitter):
            # Ask Qt for the smallest legal queue pane at this geometry.
            first_position, _ = splitter.getRange(1)
            return splitter.contentsRect().bottom() + 1 - first_position - splitter.handle(1).height()

        def restart(*, change_workspace=False, screen_height=820):
            self.close_window()
            manager = WorkspaceManager(application_root)
            if change_workspace:
                manager.activate(manager.create_empty(self.root / "second-workspace"))
                manager = WorkspaceManager(application_root)
            paths = manager.open()
            save_output_server_settings(paths.root, {"auto_select_port": True})
            with patch.dict(os.environ, {"CRS_CEF_HELPER": ""}):
                self.window = MainWindow(manager, ApplicationLanguage(application_root))
            show_on_screen(self.window, screen_height)
            return self.window

        w = self.window
        application_root = w.workspace.application_root
        old_workspace = w.workspace.root
        w._queue_notes_toggle.click()
        # The application's minimum can exceed the simulated screen budget.
        # Measure the actual startup layout before creating a taller preference.
        show_on_screen(w, 820)
        splitter = w._queue_notes_splitter
        small_capacity = notes_capacity(splitter)
        w.resize(w.width(), w.height() + 160)
        self.app.processEvents()
        roomy_size = w.size()
        splitter.moveSplitter(0, 1)
        expected_height = splitter.sizes()[1]
        self.assertGreater(expected_height, small_capacity, "The fixture must save a height that requires clamping")
        self.assertTrue(w._queue_notes_layout_save_timer.isActive())
        self.assertFalse(w._service_plan_is_dirty())

        w = restart()
        self.assertEqual(application_settings.read_queue_notes_layout(application_root), (True, expected_height))
        self.assertTrue(w.queue_notes_editor.isVisible())
        self.assertLess(w.height(), roomy_size.height())
        splitter = w._queue_notes_splitter
        startup_capacity = notes_capacity(splitter)
        self.assertLess(startup_capacity, expected_height, "The restored window must still require clamping")
        self.assertEqual(splitter.sizes()[1], startup_capacity)
        w.resize(roomy_size)
        self.app.processEvents()
        self.assertEqual(splitter.sizes()[1], expected_height)
        w._queue_notes_toggle.click()
        w = restart(change_workspace=True, screen_height=1250)
        self.assertNotEqual(w.workspace.root, old_workspace)
        self.assertEqual(application_settings.read_queue_notes_layout(application_root), (False, expected_height))
        self.assertFalse(w.queue_notes_editor.isVisible())
        w.resize(roomy_size)
        self.app.processEvents()
        w._queue_notes_toggle.click()
        self.assertEqual(w._queue_notes_splitter.sizes()[1], expected_height)
        self.assertFalse(w._service_plan_is_dirty())

    def test_smaller_window_clamps_height_without_changing_preference_or_queue_width(self):
        w = self.window
        w.resize(1500, 1100)
        w.show()
        self.app.processEvents()
        horizontal = w._operator_workspace_splitter
        horizontal.moveSplitter(360, 1)
        original_width = horizontal.sizes()[0]
        self.assertGreater(original_width, 280)
        w._queue_notes_layout_save_timer.setInterval(25)
        w._queue_notes_toggle.click()
        splitter = w._queue_notes_splitter
        splitter.moveSplitter(splitter.sizes()[0] - 420, 1)
        expected_height = splitter.sizes()[1]
        QTest.qWait(100)

        w.resize(1500, 760)
        self.app.processEvents()
        self.assertLess(splitter.sizes()[1], expected_height)
        self.assertGreaterEqual(splitter.sizes()[0], splitter.widget(0).minimumSizeHint().height())
        self.assertEqual(horizontal.sizes()[0], original_width)
        self.assertFalse(w._queue_notes_layout_save_timer.isActive())
        w._queue_notes_toggle.click()
        QTest.qWait(100)
        self.assertEqual(
            application_settings.read_queue_notes_layout(w.workspace.application_root), (False, expected_height),
        )
        w._queue_notes_toggle.click()
        w.resize(1500, 1100)
        self.app.processEvents()
        self.assertEqual(splitter.sizes()[1], expected_height)
        self.assertEqual(horizontal.sizes()[0], original_width)
        QTest.qWait(100)
        self.assertEqual(
            application_settings.read_queue_notes_layout(w.workspace.application_root), (True, expected_height),
        )
        self.assertFalse(w._service_plan_is_dirty())

    def test_selection_and_reorder_keep_notes_on_each_occurrence(self):
        w = self.window
        bible = self.db.select_passage(self.base_id, "JHN", "1:1")
        queue = [
            dict(bible),
            {"type": "hymn", "reference": "Hymn"},
            {"type": "media", "media_kind": "image", "reference": "Media"},
            {"type": "text", "reference": "Text", "text_body": "Sample"},
            {"type": "transparent_blank", "reference": "Blank"},
            {"type": "divider", "reference": "Section"},
        ]
        for item in queue:
            item["notes"] = f"{item['type']} cue\r\nSecond line"
        w._replace_queue_contents(queue)
        w._saved_plan_queue_digest = queue_digest(queue)
        editor = w.queue_notes_editor
        for row, item in enumerate(w.queue):
            with self.subTest(item=item["type"]):
                w.queue_list.setCurrentRow(row)
                self.assertTrue(editor.isEnabled())
                self.assertEqual(editor.toPlainText(), item["notes"].replace("\r\n", "\n"))
                self.assertIn("\r\n", item["notes"])
        self.assertFalse(w._service_plan_is_dirty())
        self.assertFalse(w._queue_notes_save_timer.isActive())

        divider_id = occurrence_id(w.queue[-1])
        editor.setPlainText("Revised section cue")
        w.move_queue(-1)
        self.assertEqual(occurrence_id(w.queue[4]), divider_id)
        self.assertEqual(editor.toPlainText(), "Revised section cue")
        w.queue_list.clearSelection()
        self.assertFalse(editor.isEnabled())
        self.assertEqual(editor.toPlainText(), "")
        w.queue_list.setCurrentRow(4)
        self.assertEqual(editor.toPlainText(), "Revised section cue")
        w.remove_queue_item()
        self.assertFalse(editor.isEnabled())
        self.assertEqual(editor.toPlainText(), "")

    def test_typing_is_operator_only_and_does_not_rebuild_previews(self):
        w = self.window
        self.import_csv("John 1:1", "John 1:2")
        w.queue_list.setCurrentRow(0)
        w.show_selected_queue_item()
        w.queue_list.setCurrentRow(1)
        w.show()
        w.activateWindow()
        w._queue_notes_toggle.click()
        editor = w.queue_notes_editor
        editor.setFocus()
        self.app.processEvents()
        self.assertIs(self.app.focusWidget(), editor)

        # Menu actions can have custom bare keys as well as the default
        # operator shortcuts managed by the existing text-entry focus rules.
        w.keyboard_shortcuts["presentation"] = "P"
        w._refresh_application_action_shortcuts()
        presentation_triggers = []
        w.open_presentation_action.triggered.connect(presentation_triggers.append)
        snapshot = w.state.snapshot()
        with (
            patch.object(w, "_schedule_queue_thumbnail") as thumbnail,
            patch.object(w, "_show_item") as take,
        ):
            QTest.keyClicks(editor, "pause now")
            QTest.keyClick(editor, Qt.Key.Key_Return)
            QTest.keyClicks(editor, "second line")
            QTest.keyClick(editor, Qt.Key.Key_Home)
            QTest.keyClick(editor, Qt.Key.Key_Delete)
            QTest.keyClick(editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(editor.toPlainText().splitlines()[:2], ["pause now", "econd line"])
        self.assertEqual(w.queue[1]["notes"], editor.toPlainText())
        self.assertNotIn("notes", w.queue[0])
        self.assertEqual(w.current_queue_index, 0)
        self.assertEqual(w.queue_list.currentRow(), 1)
        self.assertEqual(len(w.queue), 2)
        self.assertEqual(w.state.snapshot()["revision"], snapshot["revision"])
        self.assertNotIn("notes", w.state.snapshot())
        self.assertEqual(presentation_triggers, [])
        thumbnail.assert_not_called()
        take.assert_not_called()

    def test_update_selected_and_update_and_take_keep_the_notes(self):
        w = self.window
        self.import_csv("John 1:1")
        w.queue_list.setCurrentRow(0)
        item_id = occurrence_id(w.queue[0])
        w.queue_notes_editor.setPlainText("Keep this note")
        w.reference_search.setText("John 1:2")
        w.quick_update_selected()
        self.assertEqual(w.queue[0]["reference"], "John 1:2")
        self.assertEqual(w.queue[0]["notes"], "Keep this note")
        w.reference_search.setText("John 1:3")
        w._update_and_take_prepared_selection()
        self.assertEqual(w.state.snapshot()["reference"], "John 1:3")
        self.assertEqual(w.queue[0]["notes"], "Keep this note")
        self.assertEqual(occurrence_id(w.queue[0]), item_id)
        self.assertEqual(w.queue_notes_editor.toPlainText(), "Keep this note")

    def test_debounce_and_host_plan_reopen(self):
        w = self.window
        self.import_csv("John 1:1")
        w.queue_list.setCurrentRow(0)
        w._saved_plan_queue_digest = queue_digest(w.queue)
        timer = w._queue_notes_save_timer
        timer.setInterval(25)
        before = w.session_path.read_bytes()
        with patch.object(w, "_save_session", wraps=w._save_session) as save:
            w.queue_notes_editor.setPlainText("First draft")
            w.queue_notes_editor.setPlainText("Read slowly\nPause after verse")
            self.assertTrue(w._service_plan_is_dirty())
            self.assertEqual(w.session_path.read_bytes(), before)
            QTest.qWait(100)
            save.assert_called_once()
        self.assertEqual(json.loads(w.session_path.read_bytes())["queue"][0]["notes"], w.queue[0]["notes"])
        path = self.root / "host.chirho"
        self.assertTrue(w._write_current_service_plan(path))
        self.assertFalse(w._service_plan_is_dirty())
        w.queue_notes_editor.setPlainText("")
        self.assertNotIn("notes", w.queue[0])
        w._queue_notes_toggle.click()
        w._open_service_plan_path(path, confirm_change=False)
        self.assertTrue(w._queue_notes_toggle.isChecked())
        self.assertEqual(w.queue_notes_editor.toPlainText(), "Read slowly\nPause after verse")
        self.assertFalse(w._service_plan_is_dirty())
        self.assertFalse(timer.isActive())
        self.assertNotIn("queue_notes_layout", json.loads(w.session_path.read_bytes())["settings"])

    def test_open_replacement_workspace_and_shutdown_retire_pending_save(self):
        w = self.window
        self.import_csv("John 1:1")
        w.queue_list.setCurrentRow(0)
        timer = w._queue_notes_save_timer
        w.queue_notes_editor.setPlainText("Before Open")
        with w._guard_service_plan_open() as opened:
            self.assertTrue(opened)
            self.assertFalse(timer.isActive())
            self.assertEqual(json.loads(w.session_path.read_bytes())["queue"][0]["notes"], "Before Open")

        w.queue_notes_editor.setPlainText("Replaced")
        w._replace_queue_contents([{"type": "divider", "reference": "Other", "notes": "Other note"}])
        self.assertFalse(timer.isActive())
        with patch.object(w, "_save_session") as save:
            w._save_pending_queue_notes()
            save.assert_not_called()
        self.assertEqual(w.queue_notes_editor.toPlainText(), "Other note")

        host_path = w.session_path
        w.queue_notes_editor.setPlainText("Before switch")
        other_paths = replace(w.workspace.paths, session=self.root / "other-session.json")
        with patch.object(w.workspace, "paths", other_paths):
            w._save_pending_queue_notes()
            self.assertFalse(w.session_path.exists())
        self.assertEqual(json.loads(host_path.read_bytes())["queue"][0]["notes"], "Other note")
        self.assertFalse(timer.isActive())

        w.queue_notes_editor.setPlainText("Before shutdown")
        self.assertTrue(timer.isActive())
        w._restart_in_progress = True
        self.assertTrue(w.close())
        self.assertFalse(timer.isActive())
        self.assertEqual(json.loads(host_path.read_bytes())["queue"][0]["notes"], "Before shutdown")

    def test_guest_note_save_and_discard_do_not_touch_host(self):
        w = self.window
        self.import_csv("John 1:1")
        w.queue_list.setCurrentRow(0)
        w.queue_notes_editor.setPlainText("Pending Host note")
        host_plan = copy.deepcopy(w.queue)
        library = BibleDatabase(self.root / "foreign.sqlite")
        bible = library.select_passage(install(library, "GUEST"), "JHN", "1:2")
        bible["notes"] = "Guest note"
        source = self.root / "foreign.chirho"
        save_service_plan(
            source, name="Foreign", queue=[bible], app_version="probe",
            media_library=None, bible_database=library, owner_workspace_id="foreign-owner",
        )
        for mode, role in (
            ("full", QMessageBox.ButtonRole.AcceptRole),
            ("scripture", QMessageBox.ButtonRole.DestructiveRole),
        ):
            with self.subTest(mode=mode), patch.object(QMessageBox, "warning"):
                w._open_guest_service_plan_path(source, mode=mode, confirm_change=False, ignore_visuals=True)
                host_bytes = w.session_path.read_bytes()
                self.assertEqual(json.loads(host_bytes)["queue"][0]["notes"], "Pending Host note")
                self.assertFalse(w._service_plan_is_dirty())
                self.assertFalse(w._queue_notes_save_timer.isActive())
                was_expanded = w._queue_notes_toggle.isChecked()
                w._queue_notes_toggle.click()
                self.assertFalse(w._service_plan_is_dirty())
                w.queue_list.setCurrentRow(0)
                expected = "Guest note" if mode == "full" else "Pending Host note"
                self.assertEqual(w.queue_notes_editor.toPlainText(), expected)
                w.queue_notes_editor.setPlainText("Edited during Guest")
                self.assertTrue(w._service_plan_is_dirty())
                self.assertTrue(w._queue_notes_save_timer.isActive())
                self.assertEqual(w.session_path.read_bytes(), host_bytes)

                destination = self.root / f"copy-{mode}.chirho"

                class GuestCloseDialog(QMessageBox):
                    def exec(self):
                        button = next(button for button in self.buttons() if self.buttonRole(button) == role)
                        button.click()
                        return 0

                with (
                    patch("chi_rho_studio.main_window.QMessageBox", GuestCloseDialog),
                    patch.object(QFileDialog, "getSaveFileName", return_value=(str(destination), "")),
                ):
                    self.assertTrue(w._confirm_guest_plan_close())
                self.assertEqual(w.queue, host_plan)
                self.assertEqual(w._queue_notes_toggle.isChecked(), not was_expanded)
                self.assertFalse(w._queue_notes_save_timer.isActive())
                if mode == "full":
                    saved = load_service_plan(destination, media_library=None, restore_media=False)
                    self.assertEqual(saved["queue"][0]["notes"], "Edited during Guest")
                    self.assertEqual(saved["owner_workspace_id"], "foreign-owner")
                else:
                    self.assertFalse(destination.exists())


class QueueNotesRussianTests(BibleQueueFixture):
    locale = "ru-RU"

    def test_notes_label_is_localized(self):
        self.assertEqual(self.window._queue_notes_toggle.accessibleName(), "Заметки")
        self.assertEqual(self.window.queue_notes_editor.accessibleName(), "Заметки")


if __name__ == "__main__":
    unittest.main()
