"""Actual OBS Qt signals must not erase native Quick Recall availability.

Libraries/panel/OBS signals and event handlers are real. No network connection,
CEF/OBS playback, queue takes or native desktop startup are initiated.
"""

import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from chi_rho_studio.function_button_media import recall_media_reference
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.obs_control import ObsWebSocketClient
from chi_rho_studio.operator_controls import OperatorControlsPanel

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])


class ButtonHost:
    _configure_obs_client = MainWindow._configure_obs_client
    _obs_connection_state_changed = MainWindow._obs_connection_state_changed
    _obs_scenes_changed = MainWindow._obs_scenes_changed
    _reset_obsolete_obs_scene_mappings = MainWindow._reset_obsolete_obs_scene_mappings
    _refresh_quick_recall_availability = MainWindow._refresh_quick_recall_availability
    _can_exit_quick_recall = MainWindow._can_exit_quick_recall
    _opening_passage_index = MainWindow._opening_passage_index

    def __init__(self, library, record):
        self.media_library, self.guest_media_library = library, None
        self.i18n = TranslationManager(ROOT / "locales", "en-US")
        self.operator_controls = OperatorControlsPanel(self.i18n)
        self.obs_client = ObsWebSocketClient()
        self.obs_client.connectionStateChanged.connect(self._obs_connection_state_changed)
        self.obs_client.scenesChanged.connect(self._obs_scenes_changed)
        slots = [{"button_type": "not_assigned"} for _ in range(12)]
        slots[0] = {"button_type": "quick_action", "presentation_action": "transparent"}
        slots[1] = {"button_type": "quick_action", "presentation_action": "idle"}
        slots[2] = {"button_type": "quick_recall", "recall_target": "opening_passage", "icon": "scripture"}
        slots[3] = {"button_type": "quick_recall", "recall_target": "media",
                    "recall_media_id": record["id"], "label": "Maps", "icon": "map", "icon_color": "#42AABC"}
        slots[4] = {"button_type": "obs_scene", "obs_scene": "Media", "icon": "media"}
        # Model session persistence: runtime availability/labels are not saved.
        self.quick_output_slots = MainWindow._normalize_quick_output_slots(json.loads(json.dumps(slots)))
        self.quick_output_slot_count = 12
        self.function_button_group_names, self.function_button_group_sizes = [], None
        self._active_quick_output_slot = -1
        self.obs_scene_slots, self.obs_scene_slot_count = [], 0
        self.obs_enabled = True
        self.obs_host, self.obs_port, self.obs_password = "127.0.0.1", 4455, ""
        self.obs_transparent_scene = self.obs_idle_scene = ""
        self.scene_styles = {}
        self._active_settings_dialog, self._loading_session = None, False
        self.queue = [{"type": "bible", "opening_passage": True, "reference": "Genesis 1:1"}]
        self.messages, self.connection_states = [], []
        self.saves = 0

    def _set_obs_connection_state(self, state, message=""):
        self.connection_states.append(state)
        self.operator_controls.setConnectionState(state, message)

    def _refresh_obs_mapping_warning(self):
        pass

    def _save_session(self):
        self.saves += 1

    def statusBar(self):
        return SimpleNamespace(showMessage=lambda *args: self.messages.append(args))


class StartupButtonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.library = MediaLibrary(self.root / "library")
        source = self.root / "source/index.html"
        source.parent.mkdir()
        source.write_text("<!doctype html><html><body>Map</body></html>")
        self.record = self.library.import_html(source, "Bible Map")
        self.owner = ButtonHost(self.library, self.record)
        self.addCleanup(self.owner.obs_client.deleteLater)
        self.addCleanup(self.owner.operator_controls.close)

    def assert_recall_ready(self):
        panel = self.owner.operator_controls
        for index in (2, 3):
            for buttons in (panel.quick_output_buttons, panel.quick_output_icon_buttons):
                self.assertTrue(buttons[index].isEnabled())
                self.assertNotIn("Please check", buttons[index].toolTip())
            self.assertTrue(panel.quickOutputSlot(index)["recall_available"])
        self.assertEqual(panel.quickOutputSlot(2)["recall_label"], "Opening Passage")
        self.assertEqual(panel.quickOutputSlot(3)["recall_label"], "Bible Map")

    def test_late_startup_connecting_error_disconnect_does_not_erase_valid_targets(self):
        owner = self.owner
        before_queue, before_slots = copy.deepcopy(owner.queue), copy.deepcopy(owner.quick_output_slots)
        for enabled in (False, True):
            with self.subTest(obs_enabled=enabled):
                owner.obs_enabled = enabled
                owner._configure_obs_client()
                self.assert_recall_ready()
                icons = [button.icon().pixmap(24, 24).toImage() for button in owner.operator_controls.quick_output_buttons[2:4]]
                for state in ("connecting", "error", "disconnected", "disabled"):
                    owner.obs_client.connectionStateChanged.emit(state, "Startup state")
                    self.assert_recall_ready()
                    for index, icon in zip((2, 3), icons):
                        self.assertEqual(owner.operator_controls.quick_output_buttons[index].icon().pixmap(24, 24).toImage(), icon)
                self.assertEqual(owner.queue, before_queue)
                self.assertEqual(owner.quick_output_slots, before_slots)
                self.assertEqual(owner.saves, 0)

    def test_empty_and_populated_scene_events_keep_recall_independent_of_obs_buttons(self):
        owner = self.owner
        owner._configure_obs_client()
        owner.obs_client.scenesChanged.emit([])
        self.assert_recall_ready()
        self.assertFalse(owner.operator_controls.quick_output_buttons[4].isEnabled())
        owner.obs_client._ready = True
        owner.obs_client.connectionStateChanged.emit("connected", "Connected")
        # Use event data even if the client's stored scene list has not updated.
        owner.obs_client.scenesChanged.emit(["Media", "Media", " "])
        self.assert_recall_ready()
        self.assertTrue(owner.operator_controls.quick_output_buttons[4].isEnabled())
        owner.obs_client.scenesChanged.emit([])
        self.assert_recall_ready()
        self.assertFalse(owner.operator_controls.quick_output_buttons[4].isEnabled())
        self.assertIn("Missing target", owner.operator_controls.quick_output_buttons[4].toolTip())

    def test_real_missing_target_stays_warned_and_recovers_without_a_queue_take(self):
        owner = self.owner
        owner.queue = []
        path = self.library.source_path(self.record)
        data = path.read_bytes()
        path.unlink()
        owner._configure_obs_client()
        owner.obs_client.connectionStateChanged.emit("error", "Offline")
        for index in (2, 3):
            button = owner.operator_controls.quick_output_buttons[index]
            self.assertFalse(button.isEnabled())
            self.assertIn("Missing target", button.toolTip())
        path.write_bytes(data)
        owner.obs_client.connectionStateChanged.emit("disconnected", "Disconnected")
        self.assertTrue(owner.operator_controls.quick_output_buttons[3].isEnabled())
        self.assertFalse(owner.operator_controls.quick_output_buttons[2].isEnabled())
        owner.queue = [{"type": "bible", "opening_passage": True}]
        owner.obs_client.scenesChanged.emit([])
        self.assert_recall_ready()

    def test_guest_target_remains_ready_on_obs_error_but_not_after_guest_unmount(self):
        owner = self.owner
        guest = MediaLibrary(self.root / "guest", url_prefix=".guest-session/test")
        record = guest.import_html(self.root / "source/index.html", "Guest map")
        owner.guest_media_library = guest
        owner.quick_output_slots[3]["recall_media_id"] = recall_media_reference(guest, record, guest=True)
        owner._configure_obs_client()
        owner.obs_client.connectionStateChanged.emit("error", "Offline")
        self.assertTrue(owner.operator_controls.quick_output_buttons[3].isEnabled())
        self.assertIn("Guest map [Guest]", owner.operator_controls.quick_output_buttons[3].toolTip())
        owner.guest_media_library = None
        owner.obs_client.connectionStateChanged.emit("disconnected", "Disconnected")
        self.assertFalse(owner.operator_controls.quick_output_buttons[3].isEnabled())
        self.assertIn("Missing target", owner.operator_controls.quick_output_buttons[3].toolTip())
        self.assertTrue(owner.operator_controls.quick_output_buttons[2].isEnabled())

    def test_compact_rail_and_active_recall_marker_survive_late_status_events(self):
        owner = self.owner
        owner._configure_obs_client()
        owner._active_quick_output_slot = 3
        for collapsed in (False, True):
            owner.operator_controls.setCollapsed(collapsed)
            owner.obs_client.connectionStateChanged.emit("error", "Offline")
            self.assert_recall_ready()
            for buttons in (owner.operator_controls.quick_output_buttons,
                            owner.operator_controls.quick_output_icon_buttons):
                self.assertTrue(buttons[3].isChecked())
            self.assertEqual(owner._active_quick_output_slot, 3)


if __name__ == "__main__":
    unittest.main()
