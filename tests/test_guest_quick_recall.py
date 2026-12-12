"""Guest Quick Recall ownership through real libraries, Qt targets and F4 paths.

Output and heavyweight Host restoration services are recorded stand-ins; no
CEF/OBS playback or native desktop focus is claimed.
"""

import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLabel
from chi_rho_studio.function_button_media import (
    recall_media_choices, recall_media_reference, resolve_recall_media,
)
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow, SettingsDialog
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.operator_controls import OperatorControlsPanel
from test_quick_recall_media import RecallHarness

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class GuestRecallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.host = MediaLibrary(self.root / "host")
        self.guest = MediaLibrary(self.root / "host/.guest-session/one",
                                  url_prefix=".guest-session/one")
        source = self.root / "source/index.html"
        source.parent.mkdir()
        source.write_text("<!doctype html><html><body>Study</body></html>")
        self.host_record = self.host.import_html(source, "Host map")
        self.guest_record = self.guest.import_html(source, "Guest study")
        self.ref = recall_media_reference(self.guest, self.guest_record, guest=True)
        self.tr = TranslationManager(ROOT / "locales", "en-US")
        self.recall = RecallHarness(self.host)
        self.recall.guest_media_library = self.guest
        self.recall.i18n = self.tr

    def select_guest(self):
        self.recall.assign({"id": self.ref})

    def test_initial_function_button_page_loads_guest_assignment_and_note(self):
        # Construct the real page without unrelated Bible/catalog/render services.
        dialog = SettingsDialog.__new__(SettingsDialog)
        QDialog.__init__(dialog)
        self.addCleanup(dialog.deleteLater)
        dialog.translator = self.tr
        dialog.media_library, dialog.guest_media_library = self.host, self.guest
        dialog.parent_window = SimpleNamespace(obs_client=SimpleNamespace(ready=False))
        dialog._obs_known_scenes, dialog._obs_known_transitions = [], []
        dialog._obs_scene_combos, dialog._obs_transition_fields = [], []
        dialog._button_shortcut_badges = {}
        dialog._shortcut_badge_text = lambda key: key
        self.select_guest()
        page = dialog._quick_output_page({"quick_output_slots": self.recall.quick_output_slots})
        self.addCleanup(page.deleteLater)
        combo = dialog.quick_output_recall_target_combos[3]
        self.assertEqual(combo.currentData(), "media:" + self.ref)
        self.assertIn("Guest study [Guest]", combo.currentText())
        self.assertTrue(any("Closing Guest restores" in label.text() for label in page.findChildren(QLabel)))
        self.assertEqual(combo.count(), 3)

    def test_targets_include_both_libraries_and_keep_guest_choice_on_refresh(self):
        combo = QComboBox()
        self.addCleanup(combo.close)
        combo.addItem("Selected guest", "media:" + self.ref)
        owner = SimpleNamespace(
            media_library=self.host, guest_media_library=self.guest,
            translator=self.tr, quick_output_recall_target_combos=[combo],
        )
        changes = []
        combo.currentIndexChanged.connect(changes.append)
        SettingsDialog._refresh_function_button_media_targets(owner)
        self.assertEqual(combo.currentData(), "media:" + self.ref)
        self.assertIn("Guest study [Guest]", combo.currentText())
        self.assertGreaterEqual(combo.findData("media:" + self.host_record["id"]), 0)
        self.assertEqual(changes, [])
        owner.guest_media_library = None
        SettingsDialog._refresh_function_button_media_targets(owner)
        self.assertEqual(combo.currentData(), "media:" + self.ref)
        self.assertEqual(combo.currentText(), "Unavailable preset")

    def test_guest_f4_take_and_return_do_not_change_queue_or_host_library(self):
        self.select_guest()
        queue = copy.deepcopy(self.recall.queue)
        host_bytes = self.host.index_path.read_bytes()
        self.recall._activate_quick_output_slot(3)
        taken = self.recall.shown[-1]
        self.assertTrue(taken["_guest_media"])
        self.assertEqual(taken["html_url"], self.guest.source_url(self.guest_record))
        self.assertEqual(taken["source_snapshot"], self.guest_record["source"])
        resolved = MainWindow._resolve_queue_media(self.recall, taken)
        self.assertEqual(resolved["html_url"], self.guest.source_url(self.guest_record))
        self.recall._activate_quick_output_slot(3)
        self.assertEqual(self.recall.shown[-1]["initial_active_verse_index"], 4)
        self.assertEqual(self.recall.queue, queue)
        self.assertEqual(self.host.index_path.read_bytes(), host_bytes)

    def test_mouse_recall_uses_guest_library_and_existing_preview_focus(self):
        self.select_guest()
        self.recall._activate_quick_output_slot_from_mouse(3)
        self.assertTrue(self.recall.shown[-1]["_guest_media"])
        self.assertEqual(self.recall.focused, 1)

    def test_same_id_never_crosses_host_guest_boundary(self):
        # Imported Guest plans can carry the same logical ID as Host media.
        guest = copy.deepcopy(self.guest_record)
        guest["id"] = self.host_record["id"]
        self.guest._items[guest["id"]] = guest
        ref = recall_media_reference(self.guest, guest, guest=True)
        self.assertEqual(resolve_recall_media(self.host, self.guest, ref)[1]["title"], "Guest study")
        host_item = self.recall._quick_recall_media_item(self.host_record["id"])
        guest_item = self.recall._quick_recall_media_item(ref)
        self.assertNotIn("_guest_media", host_item)
        self.assertTrue(guest_item["_guest_media"])
        self.assertNotEqual(host_item["html_url"], guest_item["html_url"])
        del self.guest._items[guest["id"]]
        self.assertIsNone(self.recall._quick_recall_media_item(ref))
        self.recall.guest_media_library = None
        self.assertIsNone(self.recall._quick_recall_media_item(ref))

    def test_old_guest_reference_does_not_follow_same_id_into_new_guest_session(self):
        another = MediaLibrary(self.root / "host/.guest-session/two",
                               url_prefix=".guest-session/two")
        another._items[self.guest_record["id"]] = copy.deepcopy(self.guest_record)
        self.assertIsNone(resolve_recall_media(self.host, another, self.ref))
        for reference in ("guest-media:", "guest-media:invalid:x", self.ref + ":extra"):
            self.assertIsNone(resolve_recall_media(self.host, self.guest, reference))

    def test_guest_image_and_video_take_use_their_own_urls_and_video_defaults(self):
        for kind, suffix in (("image", ".png"), ("video", ".mp4")):
            with self.subTest(kind=kind):
                source = self.root / (kind + suffix)
                source.write_bytes(b"fixture; no decoder started")
                record = self.guest.import_file(source, kind)
                if kind == "video":
                    self.guest._items[record["id"]]["playback_defaults"] = {
                        "muted": True, "loop": True, "output_volume": 43,
                    }
                ref = recall_media_reference(self.guest, record, guest=True)
                item = self.recall._quick_recall_media_item(ref)
                self.assertTrue(item["_guest_media"])
                self.assertEqual(item[kind + "_url"], self.guest.source_url(record))
                if kind == "video":
                    self.assertTrue(item["video_muted"])
                    self.assertTrue(item["video_loop"])
                    self.assertEqual(item["video_output_volume"], 43)

    def test_missing_guest_file_warns_and_never_takes_or_retargets(self):
        self.select_guest()
        panel = OperatorControlsPanel(self.tr)
        self.addCleanup(panel.close)
        owner = SimpleNamespace(
            media_library=self.host, guest_media_library=self.guest,
            quick_output_slots=self.recall.quick_output_slots, quick_output_slot_count=4,
            function_button_group_names=[], function_button_group_sizes=None,
            _active_quick_output_slot=-1, operator_controls=panel, i18n=self.tr,
            _opening_passage_index=lambda: -1, obs_client=SimpleNamespace(ready=False),
        )
        owner._can_exit_quick_recall = MainWindow._can_exit_quick_recall.__get__(owner)
        MainWindow._refresh_quick_recall_availability(owner)
        button = panel.quick_output_buttons[3]
        self.assertTrue(button.isEnabled())
        self.assertIn("Guest study [Guest]", button.toolTip())
        self.guest.source_path(self.guest_record).unlink()
        MainWindow._refresh_quick_recall_availability(owner)
        self.assertFalse(button.isEnabled())
        self.assertIn("Missing target", button.toolTip())
        self.recall._activate_quick_output_slot(3)
        self.assertEqual(self.recall.shown, [])
        self.assertEqual(self.recall.quick_output_slots[3]["recall_media_id"], self.ref)

    def test_guest_does_not_write_host_session_even_after_assignment(self):
        self.select_guest()
        session = self.root / "session.json"
        session.write_bytes(b"protected Host session")
        owner = SimpleNamespace(
            _loading_session=False, _is_guest_plan=lambda: True,
            _update_window_title=lambda: None, session_path=session,
            quick_output_slots=self.recall.quick_output_slots,
        )
        MainWindow._save_session(owner)
        self.assertEqual(session.read_bytes(), b"protected Host session")
        self.assertFalse(session.with_suffix(".tmp").exists())

    def test_host_restore_reinstates_function_buttons_before_guest_cleanup(self):
        restored, order = [], []
        host_slots = [{"button_type": "not_assigned"} for _ in range(4)]
        host_slots[3] = {"button_type": "quick_recall", "recall_target": "media",
                         "recall_media_id": self.host_record["id"], "label": "Host map"}
        guest_slots = copy.deepcopy(host_slots)
        guest_slots[3]["recall_media_id"] = self.ref
        owner = SimpleNamespace(
            _guest_host_session_snapshot={"settings": {"quick_output_slots": host_slots}, "queue": []},
            guest_session_root=self.guest.root, guest_media_library=self.guest,
            template_manager=SimpleNamespace(set_guest_root=lambda root: None),
            server=SimpleNamespace(set_guest_components_root=lambda root: None),
            _session_uses_startup_plan=lambda: False, _session_restores_queue=lambda: False,
            _clear_startup_session_queue=lambda: None,
            _retire_guest_media_thumbnails=lambda: None,
            _load_translations=lambda default, *, host_parallel=None: None, default_bible="KJV",
            _refresh_hymn_results=lambda: None, _apply_startup_output=lambda: order.append("output"),
            _sync_shared_queue_actions=lambda row: None,
            queue_list=SimpleNamespace(currentRow=lambda: -1),
            _refresh_queue_labels=lambda *args, **kwargs: None,
            _reconcile_detached_media=lambda: None,
            _refresh_service_plan_template_actions=lambda: None,
            _refresh_media_library=lambda key: None,
            _update_window_title=lambda: None, _save_session=lambda: order.append("saved"),
            _remove_guest_session_root=lambda root: order.append("files removed"),
            statusBar=lambda: SimpleNamespace(showMessage=lambda *args: None), i18n=self.tr,
            quick_output_slots=guest_slots,
        )
        def restore(settings):
            owner.quick_output_slots = copy.deepcopy(settings["quick_output_slots"])
            restored.append(settings)
            order.append("settings")
        def clear():
            self.assertEqual(owner.quick_output_slots, host_slots)
            owner.guest_media_library = None
            order.append("identity cleared")
        owner._set_settings, owner._clear_guest_plan_state = restore, clear
        with patch("chi_rho_studio.main_window.QTimer.singleShot", side_effect=lambda delay, callback: callback()):
            MainWindow._restore_host_session_after_guest(owner)
        self.assertEqual(len(restored), 1)
        self.assertEqual(owner.quick_output_slots, host_slots)
        self.assertLess(order.index("settings"), order.index("identity cleared"))
        self.assertLess(order.index("output"), order.index("files removed"))
        self.assertFalse(owner._loading_session)

    def test_guest_labels_are_localized_and_no_guest_choices_without_guest_library(self):
        choices = list(recall_media_choices(self.host, None))
        self.assertEqual([item[0] for item in choices], [self.host_record["id"]])
        from chi_rho_studio.function_button_media import recall_media_title
        tr = TranslationManager(ROOT / "locales", "ru-RU")
        title = recall_media_title(tr, self.guest_record, guest=True)
        self.assertEqual(title, tr.tr("media.guest_media_label", "{title} [Guest]", title="Guest study"))
        self.assertNotEqual(tr.tr("settings.function_buttons.guest_note", "MISSING"), "MISSING")


if __name__ == "__main__":
    unittest.main()
