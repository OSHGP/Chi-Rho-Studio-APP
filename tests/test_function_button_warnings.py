"""Unavailable Function Buttons warn without losing their configured identity."""

import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.operator_controls import OperatorControlsPanel, _operator_icon

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


def pixels(icon, mode=QIcon.Mode.Normal):
    return icon.pixmap(24, 24, mode).toImage()


class FunctionWarningTests(unittest.TestCase):
    def setUp(self):
        self.tr = TranslationManager(ROOT / "locales", "en-US")
        self.panel = OperatorControlsPanel(self.tr)
        self.addCleanup(self.panel.close)
        self.slots = [{"button_type": "not_assigned"} for _ in range(4)]

    def configure(self, slot, scenes=()):
        self.slots[3] = copy.deepcopy(slot)
        self.panel.configureQuickOutputSlots(self.slots, 4, list(scenes))
        return self.panel.quick_output_buttons[3]

    def test_deleted_media_warning_and_reassignment_use_real_availability_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = MediaLibrary(root)
            source = root / "image.png"
            source.write_bytes(b"fixture; no decoder started")
            record = library.import_file(source, "image")
            slot = {
                "button_type": "quick_recall",
                "recall_target": "media",
                "recall_media_id": record["id"],
                "label": "Maps",
                "icon": "map",
                "icon_color": "#42AABC",
            }
            self.slots[3] = slot
            owner = SimpleNamespace(
                operator_controls=self.panel,
                media_library=library,
                quick_output_slots=self.slots,
                quick_output_slot_count=4,
                function_button_group_names=[],
                function_button_group_sizes=None,
                _active_quick_output_slot=-1,
                i18n=self.tr,
                _opening_passage_index=lambda: -1,
                obs_client=SimpleNamespace(ready=False),
            )
            owner._can_exit_quick_recall = MainWindow._can_exit_quick_recall.__get__(owner)
            refresh = lambda: MainWindow._refresh_quick_recall_availability(owner)
            refresh()
            button = self.panel.quick_output_buttons[3]
            original = pixels(button.icon())
            library.remove(record["id"])
            refresh()
            self.assertFalse(button.isEnabled())
            self.assertIn("Missing target", button.toolTip())
            self.assertIn("Please check Function Button 4.", button.toolTip())
            self.assertNotEqual(pixels(button.icon()), original)
            self.assertEqual(slot["recall_media_id"], record["id"])
            replacement = library.import_file(source, "image")
            slot["recall_media_id"] = replacement["id"]
            refresh()
            self.assertTrue(button.isEnabled())
            self.assertEqual(pixels(button.icon()), original)
            self.assertNotIn("Please check", button.toolTip())
            self.assertEqual(self.panel.quickOutputSlot(3)["icon"], "map")

    def test_missing_action_warns_in_both_layouts_and_stays_amber_when_disabled(self):
        button = self.configure(
            {
                "button_type": "quick_action",
                "icon": "media",
                "presentation_action": "keep",
            }
        )
        compact = self.panel.quick_output_icon_buttons[3]
        self.assertIn("No action assigned", button.toolTip())
        self.assertEqual(button.toolTip(), compact.toolTip())
        self.assertFalse(button.isEnabled())
        self.assertEqual(
            pixels(button.icon()), pixels(button.icon(), QIcon.Mode.Disabled)
        )
        for collapsed in (True, False):
            self.panel.setCollapsed(collapsed)
            self.assertEqual(pixels(button.icon()), pixels(compact.icon()))
            self.assertIn("Function Button 4", compact.toolTip())

    def test_obs_disconnect_is_not_missing_but_deleted_scene_is_and_recovers(self):
        slot = {
            "button_type": "obs_scene",
            "obs_scene": "Media",
            "icon": "media",
            "icon_color": "#42AABC",
        }
        button = self.configure(slot)
        self.assertNotIn("Please check", button.toolTip())
        self.panel.setConnectionState("connected")
        self.assertIn("Missing target", button.toolTip())
        self.configure(slot, ["Media"])
        self.assertTrue(button.isEnabled())
        self.assertNotIn("Please check", button.toolTip())
        self.assertEqual(
            pixels(button.icon()), pixels(_operator_icon("media", "#42AABC"))
        )
        self.panel.setConnectionState("disconnected")
        self.assertNotIn("Please check", button.toolTip())

    def test_partial_quick_action_warns_but_its_valid_presentation_action_still_works(
        self,
    ):
        self.panel.setConnectionState("connected")
        button = self.configure(
            {
                "button_type": "quick_action",
                "presentation_action": "idle",
                "obs_scene": "Deleted",
                "icon": "idle",
            }
        )
        self.assertTrue(button.isEnabled())
        self.assertIn("Missing target", button.toolTip())
        clicks = []
        button.clicked.connect(lambda: clicks.append(True))
        button.click()
        self.assertEqual(clicks, [True])
        self.configure({"button_type": "quick_action", "presentation_action": "idle"})
        self.assertNotIn("Please check", button.toolTip())

    def test_unassigned_is_not_a_warning_and_unavailable_opening_passage_is(self):
        button = self.configure({"button_type": "not_assigned"})
        self.assertNotIn("Please check", button.toolTip())
        self.configure(
            {
                "button_type": "quick_recall",
                "recall_target": "opening_passage",
                "recall_available": False,
                "recall_label": "Opening Passage",
            }
        )
        self.assertIn("Missing target", button.toolTip())
        self.configure(
            {
                "button_type": "quick_recall",
                "recall_target": "opening_passage",
                "recall_available": True,
                "recall_label": "Opening Passage",
            }
        )
        self.assertTrue(button.isEnabled())
        self.assertNotIn("Please check", button.toolTip())

    def test_russian_warning_has_the_correct_button_number_and_no_english_fallback(
        self,
    ):
        self.panel.translator = TranslationManager(ROOT / "locales", "ru-RU")
        button = self.configure(
            {
                "button_type": "quick_recall",
                "recall_available": False,
                "label": "Карта",
                "icon": "map",
            }
        )
        self.assertEqual(
            button.toolTip(),
            "Карта\nЦель недоступна\nПроверьте функциональную кнопку 4.",
        )


if __name__ == "__main__":
    unittest.main()
