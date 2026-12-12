"""Media Quick Recall uses real library records and the production button path.

Only rendering, focus and status widgets are replaced by recording stand-ins;
no CEF, OBS or native multimedia playback is started by these tests.
"""
import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from chi_rho_studio.function_button_media import recall_media_reference
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow, _function_button_shortcut_id
from chi_rho_studio.operator_controls import OperatorControlsPanel
from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError
from chi_rho_studio.html_scene_bake import build_html_scene_bake_snapshot
from chi_rho_studio.html_scene_artifact import build_html_scene_baked_tree


class RecallHarness:
    _quick_recall_media_item = MainWindow._quick_recall_media_item
    _activate_quick_output_slot = MainWindow._activate_quick_output_slot
    _activate_quick_output_slot_from_mouse = MainWindow._activate_quick_output_slot_from_mouse
    _activate_quick_recall_slot = MainWindow._activate_quick_recall_slot
    _can_exit_quick_recall = MainWindow._can_exit_quick_recall
    _capture_quick_recall_mark = MainWindow._capture_quick_recall_mark
    _restore_quick_recall_mark = MainWindow._restore_quick_recall_mark
    _clear_quick_recall = MainWindow._clear_quick_recall
    _set_active_quick_output_slot = MainWindow._set_active_quick_output_slot
    _clear_quick_output_toggle = MainWindow._clear_quick_output_toggle
    _playable_queue_index = MainWindow._playable_queue_index
    _remember_opening_passage_live_position = MainWindow._remember_opening_passage_live_position
    _html_media_uses_audio_controls = classmethod(MainWindow._html_media_uses_audio_controls.__func__)
    _html_scene_manifest_declares_audio = staticmethod(MainWindow._html_scene_manifest_declares_audio)

    def __init__(self, library):
        self.media_library = library
        self.guest_media_library = None
        self.quick_output_slot_count = 4
        self.quick_output_slots = [{"button_type": "not_assigned"} for _ in range(4)]
        self._active_quick_output_slot = -1
        self._quick_recall_slot = -1
        self._quick_recall_mark = None
        self._quick_recall_target_queue_index = -1
        self.current_queue_index = 0
        self.queue = [{"type": "bible", "reference": "Opening", "verses": [],
                       "initial_active_verse_index": 1}]
        self.state = SimpleNamespace(snapshot=lambda: {"active_verse_index": 4})
        self.queue_list = SimpleNamespace(setCurrentRow=lambda row: self.rows.append(row))
        self.i18n = SimpleNamespace(tr=lambda key, default: default)
        self.rows, self.shown, self.messages = [], [], []
        self.saved = self.refreshed = self.focused = 0

    def assign(self, record):
        self.quick_output_slots[3] = {
            "button_type": "quick_recall", "recall_target": "media",
            "recall_media_id": record["id"], "recall_exit": "return_marked",
        }

    def _show_item(self, item):
        self.shown.append(copy.deepcopy(item))
        # The real scene take clears the legacy Quick Action toggle.
        self._clear_quick_output_toggle()

    def _opening_passage_index(self):
        return -1

    def _remember_text_progress(self):
        pass

    def _refresh_queue_labels(self, **kwargs):
        pass

    def _save_session(self):
        self.saved += 1

    def _refresh_quick_recall_availability(self):
        self.refreshed += 1

    def _focus_output_preview(self):
        self.focused += 1

    def statusBar(self):
        return SimpleNamespace(showMessage=lambda message, timeout: self.messages.append(message))


class MediaQuickRecallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.library = MediaLibrary(self.root / "library", url_prefix="media")
        self.window = RecallHarness(self.library)
        self.counter = 0

    def html(self, controls=None):
        self.counter += 1
        source = self.root / f"html-{self.counter}"
        source.mkdir()
        (source / "index.html").write_text("<!doctype html><html><body>Map</body></html>")
        if controls is not None:
            manifest = {"schema": "chi-rho-studio.scene", "version": 1,
                        "uses": [], "controls": controls}
            (source / "crs-scene.json").write_text(json.dumps(manifest))
        return self.library.import_html(source / "index.html", "Bible Map")

    def test_ordinary_html_recall_builds_item_without_granting_audio(self):
        record = self.html()
        item = self.window._quick_recall_media_item(" " + record["id"] + " ")
        self.assertEqual(item["html_url"], self.library.source_url(record))
        self.assertEqual(item["media_id"], record["id"])
        self.assertEqual(item["reference"], "Bible Map")
        self.assertFalse(item["html_audio_allowed"])
        self.assertEqual(item["source_snapshot"], record["source"])

    def test_editable_html_keeps_manifest_audio_capability(self):
        for controls, expected in (([], False),
                                   ([{"id": "music", "type": "audio", "label": "Music"}], True)):
            with self.subTest(audio=expected):
                record = self.html(controls)
                self.assertEqual(self.window._html_media_uses_audio_controls(record, self.library), expected)
                self.assertIsNone(self.window._quick_recall_media_item(record["id"]))

    def test_published_bake_can_be_recalled_with_its_audio_capability(self):
        for controls, expected in (([], False),
                                   ([{"id": "music", "type": "audio", "label": "Music"}], True)):
            with self.subTest(audio=expected):
                record = self.html(controls)
                source = self.library.source_path(record).parent
                snapshot = build_html_scene_bake_snapshot(
                    package_checksum_sha256=record["package_checksum_sha256"],
                    entry_point="index.html")
                artifact = self.root / f"bake-{self.counter}"
                build_html_scene_baked_tree(source, snapshot, user_assets_dir=self.root,
                                           artifact_root=artifact)
                baked = self.library.publish_html_scene_bake(record["id"], artifact, snapshot)
                self.assertNotIn("crs_scene_manifest", baked)
                item = self.window._quick_recall_media_item(baked["id"])
                self.assertEqual(item["media_id"], baked["id"])
                self.assertEqual(item["html_url"], self.library.source_url(baked))
                self.assertEqual(item["html_audio_allowed"], expected)

    def test_image_and_video_keep_their_existing_fields(self):
        for kind, extension in (("image", ".png"), ("video", ".mp4")):
            with self.subTest(kind=kind):
                source = self.root / (kind + extension)
                source.write_bytes(b"test fixture; no decoder is started")
                record = self.library.import_file(source, kind)
                item = self.window._quick_recall_media_item(record["id"])
                self.assertEqual(item[kind + "_url"], self.library.source_url(record))
                self.assertNotIn("html_audio_allowed", item)
                if kind == "video":
                    self.assertFalse(item["video_muted"])
                    self.assertFalse(item["video_loop"])
                    self.assertEqual(item["video_output_volume"], 100)

    def test_missing_or_unresolvable_media_is_unavailable(self):
        self.assertIsNone(self.window._quick_recall_media_item("missing"))
        record = self.html()
        with patch.object(self.library, "source_path", side_effect=MediaLibraryError("Unavailable")):
            self.assertIsNone(self.window._quick_recall_media_item(record["id"]))
        self.library.source_path(record).unlink()
        self.assertIsNone(self.window._quick_recall_media_item(record["id"]))

    def test_f4_dispatch_takes_html_and_returns_to_marked_passage_position(self):
        record = self.html()
        self.window.assign(record)
        original_queue = copy.deepcopy(self.window.queue)
        self.window._activate_quick_output_slot(3)
        self.assertEqual(self.window.shown[-1]["media_id"], record["id"])
        self.assertEqual(self.window._quick_recall_mark,
                         {"queue_index": 0, "active_verse_index": 4})
        self.assertEqual(self.window._active_quick_output_slot, 3)
        self.assertEqual(self.window.current_queue_index, 0)
        self.window._activate_quick_output_slot(3)
        self.assertEqual(self.window.shown[-1]["reference"], "Opening")
        self.assertEqual(self.window.shown[-1]["initial_active_verse_index"], 4)
        self.assertEqual(self.window.queue, original_queue)
        self.assertIsNone(self.window._quick_recall_mark)
        self.assertEqual(self.window._active_quick_output_slot, -1)
        self.assertEqual(self.window.rows, [0])
        self.assertEqual(self.window.saved, 1)

    def test_mouse_dispatch_takes_html_and_returns_focus_to_preview(self):
        record = self.html()
        self.window.assign(record)
        self.window._activate_quick_output_slot_from_mouse(3)
        self.assertEqual(self.window.shown[-1]["media_id"], record["id"])
        self.assertEqual(self.window.focused, 1)

    def test_image_and_video_dispatch_and_return_to_marked_passage(self):
        for kind, extension in (("image", ".png"), ("video", ".mp4")):
            with self.subTest(kind=kind):
                source = self.root / (kind + extension)
                source.write_bytes(b"test fixture; no decoder is started")
                record = self.library.import_file(source, kind)
                window = RecallHarness(self.library)
                window.assign(record)
                window._activate_quick_output_slot(3)
                self.assertEqual(window.shown[-1]["media_kind"], kind)
                self.assertEqual(window._active_quick_output_slot, 3)
                window._activate_quick_output_slot(3)
                self.assertEqual(window.shown[-1]["initial_active_verse_index"], 4)
                self.assertIsNone(window._quick_recall_mark)

    def test_html_recall_take_next_skips_divider_after_marked_item(self):
        record = self.html()
        self.window.assign(record)
        self.window.quick_output_slots[3]["recall_exit"] = "take_next"
        self.window.queue.extend([{"type": "divider"},
                                  {"type": "bible", "reference": "Next Passage"}])
        self.window._activate_quick_output_slot(3)
        self.window._activate_quick_output_slot(3)
        self.assertEqual(self.window.current_queue_index, 2)
        self.assertEqual(self.window.shown[-1]["reference"], "Next Passage")
        self.assertEqual(self.window.rows, [2])
        self.assertIsNone(self.window._quick_recall_mark)
        self.assertEqual(self.window._active_quick_output_slot, -1)

    def test_missing_target_reports_unavailable_without_starting_recall(self):
        self.window.assign({"id": "missing"})
        self.window._activate_quick_output_slot(3)
        self.assertEqual(self.window.shown, [])
        self.assertIsNone(self.window._quick_recall_mark)
        self.assertEqual(self.window._active_quick_output_slot, -1)
        self.assertEqual(self.window.refreshed, 1)
        self.assertEqual(len(self.window.messages), 1)


    def reviewable_html(self, library=None):
        library = self.library if library is None else library
        self.counter += 1
        entry = self.root / f"review-{self.counter}" / "index.html"
        entry.parent.mkdir()
        # Exercise review metadata only. No renderer or external request.
        entry.write_text('<iframe src="https://example.invalid/embed"></iframe>', encoding="utf-8")
        return library.import_packaged_html(entry, preferred_id="reviewable")

    def approve_embed(self, library, media_id, approved):
        record = library.get(media_id)
        review = record["html_security_review"]
        review["approvals"]["external_embeds"] = approved
        library.update_html_security_review(media_id, review)

    def attach_rail(self, window):
        app = QApplication.instance() or QApplication([])
        self.addCleanup(app.processEvents)
        window.i18n = TranslationManager(Path(__file__).resolve().parents[1] / "locales")
        window.operator_controls = OperatorControlsPanel(window.i18n)
        self.addCleanup(window.operator_controls.close)
        window.function_button_group_names = []
        window.function_button_group_sizes = None
        window._refresh_quick_recall_availability = (
            lambda: MainWindow._refresh_quick_recall_availability(window, available_scenes=[])
        )
        for index, button in enumerate(window.operator_controls.quick_output_buttons):
            button.clicked.connect(
                lambda _checked=False, index=index: window._activate_quick_output_slot_from_mouse(index)
            )
        return window.operator_controls

    def shortcut(self, window, slot):
        # The real callback map is evaluated for all operator shortcuts.
        # These are the unrelated controls outside this test's fixture.
        for name in (
            "take_next", "show_selected_queue_item", "quick_live", "_focus_bible_quick_add",
            "remove_queue_item", "navigate_to_top", "_refresh_pending_output_settings",
        ):
            setattr(window, name, Mock())
        MainWindow._operator_shortcut_callback(window, _function_button_shortcut_id(slot))()

    def test_saved_unavailable_assignment_survives_session_and_review_recovery(self):
        reviewed = self.reviewable_html()
        self.window.assign(reviewed)
        rail = self.attach_rail(self.window)
        self.window.quick_output_slots[1] = copy.deepcopy(self.window.quick_output_slots[3])
        with (
            patch.object(self.library, "list_presentation_items", side_effect=AssertionError("full projection")),
            patch.object(self.library, "_named_presentation_revisions",
                         wraps=self.library._named_presentation_revisions) as named_index,
        ):
            self.window._refresh_quick_recall_availability()
            named_index.assert_called_once_with()
            self.assertFalse(rail.quick_output_buttons[1].isEnabled())
            self.assertFalse(rail.quick_output_buttons[3].isEnabled())
            self.shortcut(self.window, 3)
            self.assertEqual(self.window.shown, [])

        session_path = self.root / "session.json"
        writer = SimpleNamespace(
            _legacy_workspace_language={},
            _loading_session=False, _is_guest_plan=lambda: False, queue=[],
            current_queue_index=-1, _detached_media={}, _restart_in_progress=False,
            _settings_snapshot=lambda: {"quick_output_slots": self.window.quick_output_slots},
            session_path=session_path, _update_window_title=lambda: None,
        )
        MainWindow._save_session(writer)
        original_bytes = session_path.read_bytes()
        window = RecallHarness(MediaLibrary(self.library.root, url_prefix="media"))
        saved_slots = json.loads(original_bytes)["settings"]["quick_output_slots"]
        window.quick_output_slots = MainWindow._normalize_quick_output_slots(saved_slots)
        window.quick_output_slot_count = 12
        restarted_rail = self.attach_rail(window)
        window._refresh_quick_recall_availability()
        self.assertFalse(restarted_rail.quick_output_buttons[3].isEnabled())
        self.assertEqual(window.quick_output_slots[3]["recall_media_id"], reviewed["id"])

        self.approve_embed(window.media_library, reviewed["id"], True)
        window._refresh_quick_recall_availability()
        self.assertTrue(restarted_rail.quick_output_buttons[3].isEnabled())
        self.shortcut(window, 3)
        self.assertEqual(window.shown[-1]["media_id"], reviewed["id"])
        self.assertEqual(session_path.read_bytes(), original_bytes)

    def test_denied_take_preserves_another_active_recall_or_quick_action(self):
        valid = self.html()
        denied = self.reviewable_html()
        for active_kind in ("recall", "toggle"):
            with self.subTest(active=active_kind):
                window = RecallHarness(self.library)
                window.assign(valid)
                if active_kind == "recall":
                    self.shortcut(window, 3)
                else:
                    window._active_quick_output_slot = 3
                    window._quick_output_restore_state = {"presentation_idle": True}
                window.quick_output_slots[1] = {
                    "button_type": "quick_recall", "recall_target": "media",
                    "recall_media_id": denied["id"],
                }
                fields = ("queue", "rows", "shown", "saved", "current_queue_index",
                          "_active_quick_output_slot", "_quick_recall_mark",
                          "_quick_recall_slot", "_quick_output_restore_state")
                before = {key: copy.deepcopy(getattr(window, key)) for key in fields}
                self.shortcut(window, 1)
                self.assertGreater(window.refreshed, 0)
                self.assertEqual({key: getattr(window, key) for key in fields}, before)

    def test_ineligible_active_target_can_exit_through_keyboard_and_both_rail_buttons(self):
        reviewed = self.reviewable_html()
        for exit_mode, next_index in (("return_marked", 0), ("take_next", 2)):
            for entry in ("keyboard", "full", "compact"):
                with self.subTest(exit_mode=exit_mode, entry=entry):
                    self.approve_embed(self.library, reviewed["id"], True)
                    window = RecallHarness(self.library)
                    window.assign(reviewed)
                    window.quick_output_slots[3]["recall_exit"] = exit_mode
                    window.queue.extend([
                        {"type": "divider"}, {"type": "bible", "reference": "Next Passage"},
                    ])
                    rail = self.attach_rail(window)
                    window._refresh_quick_recall_availability()
                    self.shortcut(window, 3)
                    self.assertEqual(window.shown[-1]["media_id"], reviewed["id"])

                    self.approve_embed(self.library, reviewed["id"], False)
                    window._refresh_quick_recall_availability()
                    self.assertFalse(rail.quickOutputSlot(3)["recall_available"])
                    full = rail.quick_output_buttons[3]
                    compact = rail.quick_output_icon_buttons[3]
                    self.assertTrue(full.isEnabled())
                    self.assertTrue(compact.isEnabled())
                    if entry == "keyboard":
                        self.shortcut(window, 3)
                    else:
                        (full if entry == "full" else compact).click()
                    self.assertEqual(window.rows, [next_index])
                    self.assertEqual(window.current_queue_index, next_index)
                    self.assertEqual(window.shown[-1]["reference"], window.queue[next_index]["reference"])
                    self.assertEqual(window.saved, 1)
                    self.assertIsNone(window._quick_recall_mark)
                    self.assertFalse(full.isEnabled())
                    self.assertFalse(compact.isEnabled())
                    self.assertEqual(window.quick_output_slots[3]["recall_media_id"], reviewed["id"])

    def test_restored_media_recovers_both_rail_controls_without_reassignment(self):
        source = self.root / "recall.png"
        image = QImage(1, 1, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.blue)
        self.assertTrue(image.save(str(source)))
        record = self.library.import_file(source, "image")
        media_path = self.library.source_path(record)
        missing_path = media_path.with_suffix(".held")
        app = QApplication.instance() or QApplication([])
        slot_index = 3
        for exit_mode, expected_row in (("return_marked", 0), ("take_next", 2)):
            for entry in ("keyboard", "full", "compact"):
                with self.subTest(exit_mode=exit_mode, entry=entry):
                    window = RecallHarness(self.library)
                    window.assign(record)
                    window.quick_output_slots[slot_index].update(
                        recall_exit=exit_mode, icon="map", icon_color="#42AABC",
                    )
                    window.queue.extend([
                        {"type": "divider"}, {"type": "bible", "reference": "Next Passage"},
                    ])
                    original_queue = copy.deepcopy(window.queue)
                    original_slots = copy.deepcopy(window.quick_output_slots)
                    rail = self.attach_rail(window)
                    rail.setMode("side")
                    rail.setCollapsed(entry == "compact")
                    full = rail.quick_output_buttons[slot_index]
                    compact = rail.quick_output_icon_buttons[slot_index]
                    buttons = (full, compact)
                    window._raise_active_modal_dialog = Mock()
                    reactivate = MainWindow._recover_modal_dialog_after_activation.__get__(window)
                    signal = app.applicationStateChanged
                    signal.connect(reactivate)
                    try:
                        window._refresh_quick_recall_availability()
                        normal_icon = full.icon().pixmap(20, 20).toImage()
                        normal_tooltip = full.toolTip()
                        media_path.rename(missing_path)
                        try:
                            self.shortcut(window, slot_index)
                            self.assertFalse(rail.quickOutputSlot(slot_index)["recall_available"])
                            warning = window.i18n.tr(
                                "controls.function_button_missing_target", "Missing target",
                            )
                            warning_icon = full.icon().pixmap(20, 20).toImage()
                            self.assertNotEqual(warning_icon, normal_icon)
                            for button in buttons:
                                self.assertFalse(button.isEnabled())
                                self.assertIn(warning, button.toolTip())
                                self.assertEqual(button.icon().pixmap(20, 20).toImage(), warning_icon)
                        finally:
                            missing_path.rename(media_path)

                        signal.emit(Qt.ApplicationState.ApplicationInactive)
                        for button in buttons:
                            button.click()
                        self.assertEqual(window.shown, [])
                        self.assertEqual(window.saved, 0)

                        if entry == "keyboard":
                            self.shortcut(window, slot_index)
                        else:
                            signal.emit(Qt.ApplicationState.ApplicationActive)
                            app.processEvents()
                            window._raise_active_modal_dialog.assert_called_once_with()
                            self.assertEqual(window.shown, [])
                            self.assertIsNone(window._quick_recall_mark)
                            self.assertEqual(window.rows, [])
                            self.assertEqual(window.queue, original_queue)
                            self.assertEqual(window.saved, 0)
                            self.assertTrue(full.isEnabled())
                            self.assertTrue(compact.isEnabled())
                            (full if entry == "full" else compact).click()

                        self.assertEqual(window.shown[-1]["media_id"], record["id"])
                        self.assertTrue(rail.quickOutputSlot(slot_index)["recall_available"])
                        self.assertEqual(window._quick_recall_mark,
                                         {"queue_index": 0, "active_verse_index": 4})
                        self.assertEqual(window.queue, original_queue)
                        self.assertEqual(window.saved, 0)
                        for button in buttons:
                            self.assertTrue(button.isEnabled())
                            self.assertTrue(button.isChecked())
                            self.assertEqual(button.toolTip(), normal_tooltip)
                            self.assertEqual(button.icon().pixmap(20, 20).toImage(), normal_icon)

                        if entry == "keyboard":
                            self.shortcut(window, slot_index)
                        else:
                            (full if entry == "full" else compact).click()
                        self.assertEqual(window.rows, [expected_row])
                        self.assertEqual(window.shown[-1]["reference"], window.queue[expected_row]["reference"])
                        self.assertEqual(window.saved, 1)
                        self.assertIsNone(window._quick_recall_mark)
                        self.assertEqual(window.quick_output_slots, original_slots)
                        for button in buttons:
                            self.assertTrue(button.isEnabled())
                            self.assertFalse(button.isChecked())
                    finally:
                        signal.disconnect(reactivate)

    def test_blocked_stale_and_editable_records_are_unavailable(self):
        entry = self.root / "blocked" / "index.html"
        entry.parent.mkdir()
        entry.write_text('<img src="https://example.invalid/photo.png">', encoding="utf-8")
        blocked = self.library.import_packaged_html(entry)
        reviewed = self.reviewable_html()
        self.approve_embed(self.library, reviewed["id"], True)
        stale = self.library.get(reviewed["id"])
        stale["package_checksum_sha256"] = "00" * 32
        for record in (blocked, stale, self.html([])):
            with self.subTest(media_id=record["id"]):
                self.window.assign(record)
                rail = self.attach_rail(self.window)
                with patch.object(self.library, "resolve_recall_record", return_value=record):
                    self.window._refresh_quick_recall_availability()
                    self.assertFalse(rail.quick_output_buttons[3].isEnabled())
                    self.assertIsNone(self.window._quick_recall_media_item(record["id"]))

    def test_guest_review_does_not_fall_back_to_same_host_id(self):
        guest = MediaLibrary(self.root / "guest", url_prefix=".guest-session/guest")
        host_record, guest_record = self.reviewable_html(), self.reviewable_html(guest)
        self.assertEqual(host_record["id"], guest_record["id"])
        self.approve_embed(self.library, host_record["id"], True)
        window = self.window
        window.guest_media_library = guest
        guest_ref = recall_media_reference(guest, guest_record, guest=True)
        window.assign({"id": guest_ref})
        rail = self.attach_rail(window)
        window._refresh_quick_recall_availability()
        self.assertFalse(rail.quick_output_buttons[3].isEnabled())
        self.assertIsNone(window._quick_recall_media_item(guest_ref))
        self.assertEqual(window._quick_recall_media_item(host_record["id"])["html_url"],
                         self.library.source_url(host_record))

        self.approve_embed(guest, guest_record["id"], True)
        window._refresh_quick_recall_availability()
        self.assertTrue(rail.quick_output_buttons[3].isEnabled())
        item = window._quick_recall_media_item(guest_ref)
        self.assertTrue(item["_guest_media"])
        self.assertEqual(item["html_url"], guest.source_url(guest_record))
        window.guest_media_library = None
        window._refresh_quick_recall_availability()
        self.assertFalse(rail.quick_output_buttons[3].isEnabled())
        self.assertEqual(window.quick_output_slots[3]["recall_media_id"], guest_ref)

    def test_named_recall_uses_current_revision_without_rebinding_queue(self):
        scene = self.html([{"id": "place", "type": "text", "default": "Overview"}])
        self.library.save_named_draft(scene["id"], "First", {"place": "A"})
        previous = bake_html_scene_media(self.library, scene["id"], user_assets_dir=self.root)
        reference = self.library.named_recall_reference(previous)
        before = self.window._quick_recall_media_item(reference)
        self.library.save_named_draft(scene["id"], "First", {"place": "B"})
        current = bake_html_scene_media(self.library, scene["id"], user_assets_dir=self.root)
        self.library.save_named_draft(scene["id"], "Other", {"place": "C"})
        bake_html_scene_media(self.library, scene["id"], user_assets_dir=self.root)

        self.assertNotEqual(previous["id"], current["id"])
        self.assertFalse(self.library.is_presentation_eligible(previous))
        for target in (reference, previous["id"]):
            self.assertEqual(self.window._quick_recall_media_item(target)["media_id"], current["id"])
        self.assertEqual(MainWindow._resolve_queue_media(self.window, before)["media_id"], previous["id"])
        self.assertEqual(before["media_id"], previous["id"])

        snapshot = previous["crs_scene_bake"]
        imported = MediaLibrary(self.root / "adopted")
        standalone = imported.import_packaged_html(
            self.library.source_path(previous), metadata={"crs_scene_bake": snapshot},
        )
        self.assertEqual(RecallHarness(imported)._quick_recall_media_item(standalone["id"])["media_id"],
                         standalone["id"])


if __name__ == "__main__":
    unittest.main()
