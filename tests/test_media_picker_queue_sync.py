"""Exercise queue-driven editor synchronization with the actual Qt picker."""

from contextlib import closing
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from chi_rho_studio.html_scene_manifest import CRS_SCENE_SCHEMA, CRS_SCENE_VERSION
from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.output_server_settings import save_output_server_settings
from chi_rho_studio.workspace import WorkspaceManager


class MediaPickerQueueSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.manager = WorkspaceManager(self.root)
        paths = self.manager.open()
        with closing(socket.socket()) as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        save_output_server_settings(paths.root, {"port": port, "auto_select_port": True})

        with patch.dict("os.environ", {"CRS_CEF_HELPER": ""}):
            self.window = MainWindow(self.manager)
        self.addCleanup(self.close_window)
        self.app.processEvents()
        self.library = self.window.media_library
        self.image_path = self.root / "image.png"
        image = QImage(16, 9, QImage.Format.Format_RGB32)
        image.fill(0xFF335577)
        self.assertTrue(image.save(str(self.image_path)))
        self.image = self.library.import_file(self.image_path, "image", "Host Image")

    def close_window(self):
        self.app.processEvents()
        self.window._restart_in_progress = True
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def media(self, record, reference, *, library=None, **overrides):
        library = library or self.library
        kind = record["kind"]
        url = library.source_url(record)
        return {
            "type": "media", "media_kind": kind, "media_id": record["id"],
            "reference": reference, "source_snapshot": record["source"],
            "media_url": url, f"{kind}_url": url, "verses": [], **overrides,
        }

    def picker_data(self):
        row = self.window.media_list.currentItem()
        return row.data(Qt.UserRole) if row is not None else None

    def assert_live(self, row, reference):
        self.assertEqual(self.window.current_queue_index, row)
        self.assertEqual(self.window.state.snapshot()["reference"], reference)

    def assert_editor(self, row, picker_id, source="host"):
        self.assertEqual(self.window.queue_list.currentRow(), row)
        self.assertEqual(self.window._media_queue_editor_row, row)
        self.assertEqual(self.picker_data(), {"media_id": picker_id, "media_source": source})

    def setup_recall(self, record, index=3, exit_mode="return_marked"):
        self.window.quick_output_slot_count = 12
        self.window.quick_output_slots[index].update(
            button_type="quick_recall", recall_target="media",
            recall_media_id=self.library.named_recall_reference(record), recall_exit=exit_mode,
        )

    def test_nonadjacent_selection_and_show_selected_keep_picker_rows(self):
        window = self.window
        window._refresh_media_library()
        window._replace_queue_contents([
            self.media(self.image, "Live"),
            {"type": "divider"},
            self.media(self.image, "Selected"),
        ])
        window.show_selected_queue_item()
        picker_row = window.media_list.currentItem()

        with patch.object(window, "_refresh_media_library", wraps=window._refresh_media_library) as refresh:
            window.queue_list.setCurrentRow(2)
            self.assert_live(0, "Live")
            self.assert_editor(2, self.image["id"])
            window.show_selected_queue_item()
            self.assert_live(2, "Selected")
            self.assertIs(window.media_list.currentItem(), picker_row)
            refresh.assert_not_called()

    def test_recall_return_next_and_space_use_live_anchor_instead_of_editor_row(self):
        window = self.window
        window._refresh_media_library()
        window._replace_queue_contents([
            self.media(self.image, "Marked"),
            {"type": "divider"},
            self.media(self.image, "Next"),
            self.media(self.image, "Nonadjacent"),
        ])
        self.setup_recall(self.image)

        def start_recall():
            window.queue_list.setCurrentRow(0)
            window.show_selected_queue_item()
            window.queue_list.setCurrentRow(3)
            window._activate_quick_output_slot(3)
            self.assertEqual(window.current_queue_index, 0)
            self.assert_editor(3, self.image["id"])

        with patch.object(window, "_refresh_media_library", wraps=window._refresh_media_library) as refresh:
            start_recall()
            window._activate_quick_output_slot(3)
            self.assert_live(0, "Marked")
            self.assert_editor(0, self.image["id"])
            for advance in (window.take_next, window._operator_shortcut_callback("take_next")):
                start_recall()
                advance()
                self.assert_live(2, "Next")
                self.assert_editor(2, self.image["id"])
                self.assertEqual(window._quick_recall_slot, -1)
            window.quick_output_slots[3]["recall_exit"] = "take_next"
            start_recall()
            window._activate_quick_output_slot(3)
            self.assert_live(2, "Next")
            self.assert_editor(2, self.image["id"])
            refresh.assert_not_called()

    def test_shared_named_bake_keeps_two_saved_view_choices_and_recall_identity(self):
        window = self.window
        package = self.root / "package"
        package.mkdir()
        entry = package / "index.html"
        entry.write_text("<p>View fixture</p>", encoding="utf-8")
        (package / "crs-scene.json").write_text(json.dumps({
            "schema": CRS_SCENE_SCHEMA, "version": CRS_SCENE_VERSION, "uses": [],
            "package_id": "org.example.queue-view", "package_version": "1.0.0",
            "controls": [{"id": "label", "type": "text", "default": "Original"}],
            "view_state": {"version": 1, "schema": "test.queue-view"},
        }), encoding="utf-8")
        source = self.library.import_html(entry, "Scene")
        named = self.library.ensure_named_bakes(source["id"])
        preset = named["crs_named_selected_id"]
        self.library.save_named_draft(
            source["id"], "View 1", {}, entry_id=preset, remember_last_view=True,
        )
        saved = bake_html_scene_media(self.library, source["id"], user_assets_dir=window.user_assets_dir)
        self.library.save_named_draft(source["id"], "View 1", {"label": "Later"}, entry_id=preset)
        current = bake_html_scene_media(self.library, source["id"], user_assets_dir=window.user_assets_dir)
        self.assertNotEqual(saved["id"], current["id"])

        queue = [
            self.media(saved, "Remember", html_remember_last_view=True),
            self.media(saved, "Start fresh", html_remember_last_view=False),
        ]
        window._refresh_media_library()
        window._replace_queue_contents(queue)
        self.setup_recall(current)

        with patch.object(window, "_refresh_media_library", wraps=window._refresh_media_library) as refresh:
            keys = set()
            for row, remember in enumerate((True, False)):
                window.queue_list.setCurrentRow(row)
                self.assert_editor(row, source["id"])
                self.assertEqual(window._selected_media_record()["id"], saved["id"])
                self.assertIs(window.html_view_choice.bound, queue[row])
                self.assertEqual(window.html_view_choice.isChecked(), remember)
                window.show_selected_queue_item()
                snapshot = window.state.snapshot()
                self.assertEqual(snapshot["html_url"], self.library.source_url(saved))
                self.assertEqual(snapshot["html_remember_last_view"], remember)
                keys.add(snapshot["html_view_key"])
            window._activate_quick_output_slot(3)
            snapshot = window.state.snapshot()
            self.assertEqual(snapshot["html_url"], self.library.source_url(current))
            self.assertIs(window.html_view_choice.bound, queue[1])
            self.assertFalse(window.html_view_choice.isChecked())
            keys.add(snapshot["html_view_key"])
            self.assertEqual(len(keys), 3)
            self.assertNotIn("", keys)
            window._activate_quick_output_slot(3)
            self.assert_live(1, "Start fresh")
            self.assertIs(window.html_view_choice.bound, queue[1])
            refresh.assert_not_called()

    def test_filtered_occurrence_requires_explicit_replacement(self):
        window = self.window
        picker_filter = window.media_type_filter_combo
        picker_filter.setCurrentIndex(picker_filter.findData("blank"))
        queued = self.media(self.image, "Filtered")
        window._replace_queue_contents([queued])
        self.assertEqual(picker_filter.currentData(), "blank")
        self.assertIsNone(window.media_list.currentItem())
        self.assertEqual(window._media_queue_editor_row, 0)
        with self.assertRaises(ValueError):
            window._prepared_media_queue_update_item()
        window.show_selected_queue_item()
        self.assert_live(0, "Filtered")

        window.media_list.setCurrentRow(0)
        self.assertEqual(window._media_queue_editor_row, -1)
        self.assertEqual(window._prepared_media_queue_update_item()["type"], "transparent_blank")
        self.assertIs(window.queue[0], queued)

    def test_refresh_binds_newly_restored_row_in_owning_library(self):
        window = self.window
        window._refresh_media_library()
        guest_root = window.user_assets_dir / ".guest-session" / "picker-test"
        guest = MediaLibrary(guest_root, url_prefix=".guest-session/picker-test")
        restored = guest.import_packaged_file(
            self.image_path, kind="image", preferred_id=self.image["id"], title="Guest Image",
        )
        self.assertEqual(restored["id"], self.image["id"])
        window.guest_media_library = guest
        try:
            window._replace_queue_contents([
                self.media(restored, "Guest", library=guest, _guest_media=True),
                self.media(self.image, "Host"),
            ])
            self.assertIsNone(window.media_list.currentItem())
            window._refresh_media_library()
            self.assert_editor(0, restored["id"], "guest")
            window.queue_list.setCurrentRow(1)
            self.assert_editor(1, self.image["id"])
            window.queue_list.setCurrentRow(0)
            self.assert_editor(0, restored["id"], "guest")
        finally:
            window.guest_media_library = None

    def test_startup_loads_picker_before_syncing_restored_occurrence(self):
        self.window._refresh_media_library()
        self.window._replace_queue_contents([self.media(self.image, "Restored")])
        self.close_window()

        with patch.dict("os.environ", {"CRS_CEF_HELPER": ""}):
            self.window = MainWindow(self.manager)
        self.assert_editor(0, self.image["id"])

    def test_missing_file_tooltip_updates_on_selected_row_without_rebuilding(self):
        window = self.window
        window._refresh_media_library()
        window._replace_queue_contents([self.media(self.image, "Image")])
        picker_row = window.media_list.currentItem()
        path = self.library.source_path(self.image)
        parked = path.with_suffix(".parked")
        path.rename(parked)
        with patch.object(window, "_refresh_media_library", wraps=window._refresh_media_library) as refresh:
            try:
                window._load_media_queue_item_into_editor(window.queue[0])
                self.assertIs(window.media_list.currentItem(), picker_row)
                self.assertIn(window.i18n.tr("media.missing_tooltip"), picker_row.toolTip())
                with self.assertRaises(ValueError):
                    window._selected_media_queue_item()
            finally:
                parked.rename(path)
            window._load_media_queue_item_into_editor(window.queue[0])
            self.assertEqual(picker_row.toolTip(), "")
            refresh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
