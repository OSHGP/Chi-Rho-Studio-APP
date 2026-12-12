"""Real Settings target refresh retains logical presets through immutable Bakes."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QComboBox
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow, SettingsDialog
import test_html_view_memory as fixtures
from test_quick_recall_media import RecallHarness

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class Targets:
    _refresh_function_button_media_targets = (
        SettingsDialog._refresh_function_button_media_targets
    )
    _refresh_settings_media_dependents = (
        SettingsDialog._refresh_settings_media_dependents
    )

    def __init__(self, library):
        self.media_library = library
        self.translator = TranslationManager(ROOT / "locales", "en-US")
        self.quick_output_recall_target_combos = [QComboBox() for _ in range(12)]
        self.dependent_refreshes = []
        for combo in self.quick_output_recall_target_combos:
            combo.addItem("Opening Passage", "opening_passage")
        self._refresh_presentation_preview_media_combo = (
            lambda: self.dependent_refreshes.append("preview")
        )
        self._refresh_presentation_transparent_blank_images = (
            lambda value: self.dependent_refreshes.append(("blank", value))
        )

    def choose(self, index, value):
        combo = self.quick_output_recall_target_combos[index]
        if combo.findData(value) < 0:
            combo.addItem("Selected target", value)
        combo.setCurrentIndex(combo.findData(value))
        return combo

    def value(self, index):
        return self.quick_output_recall_target_combos[index].currentData()


class TargetRefreshTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PresetViewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.save_default()
        self.library, self.sid, self.entry = (
            self.fixture.library,
            self.fixture.sid,
            self.fixture.identity,
        )
        self.old = self.fixture.record
        self.reference = self.library.named_recall_reference(self.old)
        self.targets = Targets(self.library)
        for combo in self.targets.quick_output_recall_target_combos:
            self.addCleanup(combo.close)

    def rebake(self, value="Changed"):
        self.library.save_named_draft(
            self.sid, "View 1", {"place": value}, entry_id=self.entry
        )
        return self.fixture.case.bake()

    def test_unrelated_media_refresh_preserves_stable_preset_choice(self):
        self.targets.choose(3, "media:" + self.reference)
        self.targets._refresh_settings_media_dependents()
        self.assertEqual(self.targets.value(3), "media:" + self.reference)
        self.assertEqual(self.targets.dependent_refreshes, ["preview", ("blank", "")])

    def test_rebake_refresh_f4_follows_new_revision_and_queue_keeps_old_bytes(self):
        combo = self.targets.choose(3, "media:" + self.reference)
        original = self.library.source_path(self.old).read_bytes()
        queued = {
            "type": "media",
            "media_id": self.old["id"],
            "media_kind": "html",
            "queue_occurrence_id": "a" * 32,
            "html_remember_last_view": True,
        }
        new = self.rebake()
        self.targets._refresh_settings_media_dependents()
        self.assertEqual(combo.currentData(), "media:" + self.reference)
        recall = RecallHarness(self.library)
        recall.assign({"id": combo.currentData()[6:]})
        recall._activate_quick_output_slot(3)
        self.assertEqual(recall.shown[-1]["media_id"], new["id"])
        resolved = MainWindow._resolve_queue_media(
            SimpleNamespace(media_library=self.library, guest_media_library=None),
            queued,
        )
        self.assertEqual(resolved["media_id"], self.old["id"])
        self.assertEqual(self.library.source_path(self.old).read_bytes(), original)

    def test_pre_upgrade_artifact_id_is_canonicalized_after_repeated_bakes(self):
        self.targets.choose(3, "media:" + self.old["id"])
        self.rebake("First")
        new = self.rebake("Second")
        self.targets._refresh_function_button_media_targets()
        self.assertEqual(self.targets.value(3), "media:" + self.reference)
        self.assertEqual(
            self.library.resolve_recall_record(self.reference)["id"], new["id"]
        )

    def test_multiple_presets_remain_bound_independently_of_selected_draft(self):
        other = self.library.save_named_draft(self.sid, "Another", {"place": "Other"})
        other_entry = other["crs_named_selected_id"]
        other_bake = self.fixture.case.bake()
        other_ref = self.library.named_recall_reference(other_bake)
        self.targets.choose(3, "media:" + self.reference)
        self.targets.choose(4, "media:" + other_ref)
        for value in ("First", "Second"):
            self.rebake(value)
            self.library.select_named_bake(self.sid, other_entry)
            self.fixture.case.bake()
            self.targets._refresh_function_button_media_targets()
            self.assertEqual(self.targets.value(3), "media:" + self.reference)
            self.assertEqual(self.targets.value(4), "media:" + other_ref)

    def test_package_and_preset_rename_refresh_label_without_retargeting(self):
        combo = self.targets.choose(3, "media:" + self.reference)
        self.library.rename_logical_item(self.sid, "Renamed Map")
        self.library.save_named_draft(
            self.sid, "Main View", {"place": "Temple"}, entry_id=self.entry
        )
        self.targets._refresh_function_button_media_targets()
        self.assertEqual(combo.currentData(), "media:" + self.reference)
        self.assertIn("Renamed Map-Main View", combo.currentText())

    def test_removed_preset_remains_unavailable_without_falling_back_to_opening(self):
        combo = self.targets.choose(3, "media:" + self.reference)
        self.library.remove_named_bake(self.sid, self.entry)
        self.targets._refresh_function_button_media_targets()
        self.assertEqual(combo.currentData(), "media:" + self.reference)
        self.assertEqual(combo.currentText(), "Unavailable preset")
        self.assertIsNone(self.library.resolve_recall_record(self.reference))

    def test_recreated_same_name_is_a_new_preset_not_an_implicit_target_repair(self):
        combo = self.targets.choose(3, "media:" + self.reference)
        self.library.remove_named_bake(self.sid, self.entry)
        self.library.save_named_draft(self.sid, "View 1", {"place": "New"})
        new = self.fixture.case.bake()
        self.assertNotEqual(self.library.named_recall_reference(new), self.reference)
        self.targets._refresh_function_button_media_targets()
        self.assertEqual(combo.currentData(), "media:" + self.reference)
        self.assertEqual(combo.currentText(), "Unavailable preset")

    def test_ordinary_media_and_opening_targets_are_preserved(self):
        for index, (kind, suffix) in enumerate(
            (("image", ".png"), ("video", ".mp4")), 1
        ):
            source = self.fixture.case.root / (kind + suffix)
            source.write_bytes(b"fixture; no decoder started")
            record = self.library.import_file(source, kind)
            self.targets.choose(index, "media:" + record["id"])
        before = [self.targets.value(i) for i in range(12)]
        self.targets._refresh_function_button_media_targets()
        self.assertEqual([self.targets.value(i) for i in range(12)], before)

    def test_missing_target_and_existing_signal_block_state_are_preserved(self):
        combo = self.targets.choose(3, "media:missing")
        changes = []
        combo.currentIndexChanged.connect(changes.append)
        self.targets.quick_output_recall_target_combos[4].blockSignals(True)
        self.targets._refresh_function_button_media_targets()
        self.assertEqual(combo.currentData(), "media:missing")
        self.assertEqual(changes, [])
        self.assertFalse(combo.signalsBlocked())
        self.assertTrue(
            self.targets.quick_output_recall_target_combos[4].signalsBlocked()
        )

    def test_serialized_binding_still_resolves_after_reload_and_another_bake(self):
        self.targets.choose(3, "media:" + self.reference)
        self.rebake()
        self.targets._refresh_function_button_media_targets()
        slots = [{"button_type": "not_assigned"} for _ in range(4)]
        slots[3] = {
            "button_type": "quick_recall",
            "recall_target": "media",
            "recall_media_id": self.targets.value(3)[6:],
        }
        loaded = MainWindow._normalize_quick_output_slots(json.loads(json.dumps(slots)))
        self.library.reload()
        new = self.rebake("After restart")
        self.assertEqual(loaded[3]["recall_media_id"], self.reference)
        self.assertEqual(
            self.library.resolve_recall_record(loaded[3]["recall_media_id"])["id"],
            new["id"],
        )

    def test_retained_function_target_uses_fresh_view_scope_after_rebake(self):
        self.targets.choose(3, "media:" + self.reference)
        recall = RecallHarness(self.library)
        first = recall._quick_recall_media_item(self.reference, view_slot=3)
        old_item = MainWindow._resolve_queue_media(
            SimpleNamespace(media_library=self.library, guest_media_library=None), first
        )
        new = self.rebake()
        self.targets._refresh_function_button_media_targets()
        second = recall._quick_recall_media_item(self.targets.value(3)[6:], view_slot=3)
        new_item = MainWindow._resolve_queue_media(
            SimpleNamespace(media_library=self.library, guest_media_library=None),
            second,
        )
        self.assertEqual(first["queue_occurrence_id"], second["queue_occurrence_id"])
        self.assertEqual(second["media_id"], new["id"])
        self.assertNotEqual(old_item["html_view_key"], new_item["html_view_key"])


if __name__ == "__main__":
    unittest.main()
