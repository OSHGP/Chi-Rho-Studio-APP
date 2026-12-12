"""Portable baked-HTML defaults, real Details widgets and scoped recall takes.

No CEF/OBS or native desktop playback is started. The Settings save/navigation
callbacks are the production functions, with unrelated refresh services recorded.
"""

import ast
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialog, QWidget
from chi_rho_studio.html_view_state import preset_default, prepare_view_take
from chi_rho_studio.html_view_widgets import HtmlViewChoice
from chi_rho_studio.function_button_media import recall_media_reference
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MediaDetailsDialog, MainWindow
from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError
from chi_rho_studio.service_plans import load_service_plan, save_service_plan
import test_html_view_memory as fixtures
from test_quick_recall_media import RecallHarness

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])
TREE = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
SETTINGS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "SettingsDialog")
DETAILS = next(n for n in SETTINGS.body if isinstance(n, ast.FunctionDef) and n.name == "_settings_show_media_details")


class GuestViewDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PresetViewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.save_default()
        self.host, self.record = self.fixture.library, self.fixture.record
        self.root = self.fixture.case.root
        self.plan = self.root / "study.chirho"
        self.queue = [
            {"type": "media", "media_kind": "html", "media_id": self.record["id"],
             "reference": "Map View 1", "html_remember_last_view": flag,
             "queue_occurrence_id": str(i) * 32,
             "_runtime_html_view": {"private": i}}
            for i, flag in enumerate((False, True), 1)
        ]
        self.save(self.plan, self.host, self.queue)
        self.guest = MediaLibrary(self.root / "guest", url_prefix=".guest-session/study")
        self.loaded = load_service_plan(self.plan, media_library=self.guest)["queue"]
        self.guest_record = self.guest.get(self.loaded[0]["media_id"])
        self.tr = TranslationManager(ROOT / "locales", "en-US")

    def save(self, path, library, queue, guest=None):
        return save_service_plan(path, name="Study", app_version="0.15.1jp",
                                 media_library=library, guest_media_library=guest, queue=queue)

    def payload(self, record=None):
        record = record or self.guest.get(self.guest_record["id"])
        path = self.guest.source_path(record)
        return dict(media=record, kind_name="Guest HTML", managed_path="index.html",
                    absolute_path=str(path), file_status="Ready", can_previous=True, can_next=True)

    def dialog(self, *, read_only=False, navigate=None):
        dialog = MediaDetailsDialog(**self.payload(), translator=self.tr,
                                    read_only=read_only, navigation_callback=navigate)
        self.addCleanup(dialog.close)
        return dialog

    def save_callback(self, *, writable=True, visible=None, payload=None):
        owner = SimpleNamespace(
            _settings_media_source_writable=lambda source: writable,
            _refresh_settings_media_results=lambda *args, **kwargs: None,
            _refresh_settings_media_dependents=lambda *args: None,
            settings_media_status=SimpleNamespace(setText=lambda text: None),
            translator=self.tr,
        )
        state = {"index": 0, "media_id": self.guest_record["id"]}
        namespace = dict(
            self=owner, library=self.guest, source_key="guest", checked=set(),
            state=state, visible_ids=visible or [self.guest_record["id"]], read_only=not writable,
            payload_for=payload, preset_default=preset_default, MediaLibraryError=MediaLibraryError,
            QMessageBox=SimpleNamespace(warning=lambda *args: self.fail("Unexpected save error")),
            normalize_html_security_review=lambda review: None,
        )
        nodes = [n for n in DETAILS.body if isinstance(n, ast.FunctionDef)
                 and n.name in {"save_current", "navigate"}]
        module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), *nodes], type_ignores=[])
        exec(compile(ast.fix_missing_locations(module), "<production Guest Details callbacks>", "exec"), namespace)
        return namespace

    def test_portable_default_is_carried_separately_from_opposite_queue_overrides(self):
        self.assertTrue(preset_default(self.guest, self.guest_record))
        self.assertEqual([item["html_remember_last_view"] for item in self.loaded], [False, True])
        self.assertTrue(all("_runtime_html_view" not in item for item in self.loaded))
        self.assertNotIn("crs_scene_manifest", self.guest_record)
        self.assertNotIn("crs_named_bakes", self.guest_record)
        self.assertNotIn("html_remember_last_view_default", self.host.get(self.record["id"]))

    def test_details_shows_checkbox_without_preset_editor_and_stages_until_save(self):
        dialog = self.dialog()
        self.assertTrue(dialog.named_bake_widget.isHidden())
        self.assertFalse(dialog.media_view_default.isHidden())
        self.assertTrue(dialog.media_view_default.isChecked())
        self.assertEqual(dialog.media_view_default.text(), "Remember Last View")
        before = self.guest.index_path.read_bytes()
        dialog.media_view_default.setChecked(False)
        self.assertEqual(self.guest.index_path.read_bytes(), before)
        self.assertFalse(dialog.values()["remember_last_view_default"])
        dialog._finish(int(QDialog.Accepted))
        self.assertEqual(dialog.result(), QDialog.Accepted)
        callbacks = self.save_callback()
        self.assertTrue(callbacks["save_current"](self.guest_record["id"], dialog.values()))
        self.guest.reload()
        self.assertFalse(preset_default(self.guest, self.guest.get(self.guest_record["id"])))
        self.assertTrue(preset_default(self.host, self.record))

    def test_close_discards_the_default_edit(self):
        dialog = self.dialog()
        before = self.guest.index_path.read_bytes()
        dialog.media_view_default.setChecked(False)
        dialog.reject()
        self.assertEqual(dialog.result(), QDialog.Rejected)
        self.assertEqual(self.guest.index_path.read_bytes(), before)
        self.assertTrue(preset_default(self.guest, self.guest.get(self.guest_record["id"])))

    def test_prev_next_saves_outgoing_default_and_reloads_each_value(self):
        other = self.guest.import_packaged_html(self.host.source_path(self.record),
                                               metadata=self.guest_record, title="Other")
        # Importing identical bytes reuses the existing record. A second fixture
        # ID deliberately models independent carried media without changing HTML.
        other = copy.deepcopy(other)
        other["id"] = "other-standalone-map"
        self.guest._items[other["id"]] = other
        visible = [self.guest_record["id"], other["id"]]
        callbacks = self.save_callback(visible=visible,
            payload=lambda index: self.payload(self.guest.get(visible[index])) if 0 <= index < 2 else None)
        dialog = self.dialog(navigate=callbacks["navigate"])
        dialog.media_view_default.setChecked(False)
        dialog._navigate(1)
        self.assertEqual(callbacks["state"]["index"], 1)
        self.assertTrue(dialog.media_view_default.isChecked())
        dialog._navigate(-1)
        self.assertFalse(dialog.media_view_default.isChecked())

    def test_unsupported_media_hides_checkbox_and_does_not_emit_a_default(self):
        dialog = self.dialog()
        ordinary = copy.deepcopy(self.guest_record)
        ordinary.pop("html_view_state", None)
        dialog.load_media(**self.payload(ordinary))
        self.assertTrue(dialog.media_view_default.isHidden())
        self.assertNotIn("remember_last_view_default", dialog.values())
        source = self.root / "picture.png"
        source.write_bytes(b"not decoded in this test")
        image = self.guest.import_file(source, "image")
        dialog.media_view_default.load(image)
        self.assertTrue(dialog.media_view_default.isHidden())

    def test_read_only_checkbox_and_save_callback_preserve_host_protection(self):
        dialog = self.dialog(read_only=True)
        self.assertFalse(dialog.media_view_default.isHidden())
        self.assertFalse(dialog.media_view_default.isEnabled())
        before = self.guest.index_path.read_bytes()
        callbacks = self.save_callback(writable=False)
        self.assertFalse(callbacks["save_current"](self.guest_record["id"], {"remember_last_view_default": False}))
        self.assertEqual(self.guest.index_path.read_bytes(), before)

    def test_guest_f4_uses_default_owns_separate_position_and_honors_queue_overrides(self):
        recall = RecallHarness(self.host)
        recall.guest_media_library = self.guest
        ref = recall_media_reference(self.guest, self.guest_record, guest=True)
        first = recall._quick_recall_media_item(ref, view_slot=3)
        again = recall._quick_recall_media_item(ref, view_slot=3)
        second = recall._quick_recall_media_item(ref, view_slot=4)
        for item in (first, again, second):
            self.assertTrue(item["html_remember_last_view"])
            prepare_view_take(item, self.guest, self.guest_record)
        self.assertEqual(first["html_view_key"], again["html_view_key"])
        self.assertNotEqual(first["html_view_key"], second["html_view_key"])
        for queued in self.loaded:
            expected = queued["html_remember_last_view"]
            queued["_guest_media"] = True
            prepare_view_take(queued, self.guest, self.guest_record)
            self.assertEqual(queued["html_remember_last_view"], expected)
            self.assertNotEqual(first["html_view_key"], queued["html_view_key"])
        self.guest.update_html_view_default(self.guest_record["id"], False)
        self.assertFalse(recall._quick_recall_media_item(ref, view_slot=3)["html_remember_last_view"])

    def test_front_defaults_follow_media_but_existing_queued_choice_is_unchanged(self):
        owner = QWidget()
        self.addCleanup(owner.close)
        owner.i18n, owner.queue = self.tr, copy.deepcopy(self.loaded)
        owner._media_queue_editor_row = -1
        choice = HtmlViewChoice(owner)
        choice.load(self.guest_record, self.guest, "guest")
        self.assertTrue(choice.isChecked())
        self.guest.update_html_view_default(self.guest_record["id"], False)
        choice.load(self.guest.get(self.guest_record["id"]), self.guest, "guest")
        self.assertFalse(choice.isChecked())
        self.assertEqual([item["html_remember_last_view"] for item in owner.queue], [False, True])

    def test_guest_save_as_roundtrip_keeps_changed_default_and_exact_baked_bytes(self):
        host_bytes = self.host.index_path.read_bytes()
        html_bytes = self.guest.source_path(self.guest_record).read_bytes()
        self.guest.update_html_view_default(self.guest_record["id"], False)
        queue = [{**item, "_guest_media": True} for item in self.loaded]
        saved = self.root / "guest-copy.chirho"
        self.save(saved, self.host, queue, self.guest)
        destination = MediaLibrary(self.root / "next-guest")
        loaded = load_service_plan(saved, media_library=destination)["queue"]
        record = destination.get(loaded[0]["media_id"])
        self.assertIs(record["html_remember_last_view_default"], False)
        self.assertEqual([item["html_remember_last_view"] for item in loaded], [False, True])
        self.assertEqual(destination.source_path(record).read_bytes(), html_bytes)
        self.assertEqual(self.host.index_path.read_bytes(), host_bytes)
        with zipfile.ZipFile(saved) as archive:
            self.assertNotIn(b'"quick_output_slots"', archive.read("manifest.json"))
            self.assertNotIn(b'"_runtime_html_view"', archive.read("queue.json"))

    def test_legacy_standalone_without_default_starts_off_and_can_be_saved(self):
        record = copy.deepcopy(self.guest_record)
        record.pop("html_remember_last_view_default", None)
        self.guest._items[record["id"]] = record
        dialog = self.dialog()
        self.assertFalse(dialog.media_view_default.isHidden())
        self.assertFalse(dialog.media_view_default.isChecked())
        dialog.media_view_default.setChecked(True)
        callback = self.save_callback()["save_current"]
        self.assertTrue(callback(record["id"], dialog.values()))
        self.guest.reload()
        self.assertTrue(preset_default(self.guest, self.guest.get(record["id"])))

    def test_library_default_write_failure_rolls_back_and_invalid_values_are_refused(self):
        before = self.guest.get(self.guest_record["id"])
        with patch.object(self.guest, "save", side_effect=OSError("disk unavailable")):
            with self.assertRaises(OSError):
                self.guest.update_html_view_default(before["id"], False)
        self.assertEqual(self.guest.get(before["id"]), before)
        for value in (1, "true", None):
            with self.assertRaises(MediaLibraryError):
                self.guest.update_html_view_default(before["id"], value)
        with self.assertRaises(MediaLibraryError):
            self.host.update_html_view_default(self.record["id"], True)
        bad = {**before, "html_remember_last_view_default": "true"}
        self.assertFalse(preset_default(self.guest, bad))


if __name__ == "__main__":
    unittest.main()
