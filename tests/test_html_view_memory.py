"""Live-view scoping, bounded handoffs and real preset/occurrence editors."""

import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget
from chi_rho_studio.html_view_state import (
    normalize_view_definition,
    normalize_view,
    view_definition,
    prepare_view_take,
    preset_default,
)
from chi_rho_studio.html_view_memory import HtmlViewMemory
from chi_rho_studio.html_view_widgets import HtmlViewChoice
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.settings_bake_status import evaluate_bake_status
from chi_rho_studio.service_plans import (
    _queue_without_runtime_state,
    save_service_plan,
    load_service_plan,
)
from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]
CAP = {"version": 1, "schema": "camera-v1"}


class Session(QObject):
    viewStateReady = Signal(dict)
    frameReady = Signal(object)

    def __init__(self):
        super().__init__()
        self.commands = []
        self._generation = 1
        self._current_url = "file:///map.html"
        self._suppress_frames = False
        self._reveal_after_load = False
        self._first_frame_seen = True
        self._view_bridge_version = 1

    def send_command(self, command):
        self.commands.append(command)


class Manager(QObject):
    def __init__(self):
        super().__init__()
        self.session = Session()
        self._live_source = ""
        self._live_content_revision = -1
        self.reveals = 0

    def _custom_first_frame_ready(self):
        self.reveals += 1


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.clock = patch(
            "chi_rho_studio.html_view_memory.time.monotonic", return_value=1000.0
        )
        self.time = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.manager = Manager()
        self.m = HtmlViewMemory(self.manager)
        self.addCleanup(self.m.shutdown)
        self.revision = 0
        self.current = {"view": "start"}

    def reply(
        self,
        view=None,
        *,
        ok=True,
        document=10,
        request=None,
        schema="camera-v1",
        after_frame=None,
    ):
        packet = self.m.pending
        self.assertIsNotNone(packet)
        self.manager.session.viewStateReady.emit(
            {
                "request": packet["request"] if request is None else request,
                "document": document,
                "after_frame": after_frame,
                "value": {
                    "ok": ok,
                    "schema": schema,
                    "view": self.current if view is None else view,
                },
            }
        )

    def go(self, key="a", enabled=True):
        self.revision += 1
        source = "/" + key + ".html"
        snapshot = {
            "html_view_key": key * 64,
            "html_view_schema": "camera-v1",
            "html_remember_last_view": enabled,
        }
        ready = self.m.before_navigation(snapshot, source, self.revision)
        if not ready:
            self.assertEqual(self.m.pending["purpose"], "final")
            self.reply()
            self.assertTrue(self.m.before_navigation(snapshot, source, self.revision))
        self.manager._live_source = source
        self.manager._live_content_revision = self.revision
        self.manager.session._current_url = "file://" + source
        self.m.before_navigation(snapshot, source, self.revision)
        return snapshot

    def test_first_take_captures_but_does_not_restore_or_hold(self):
        self.go()
        self.reply()
        self.assertEqual(self.m.cache["a" * 64], self.current)
        self.assertFalse(self.m.hold_frames)
        self.assertFalse(
            any(c.startswith("view-restore ") for c in self.manager.session.commands)
        )

    def test_resume_restores_once_and_reveals_only_after_ack_and_new_frame(self):
        self.go()
        self.reply()
        self.current = {"view": "explored"}
        self.go("b", False)
        self.current = {"view": "start"}
        self.go("a")
        self.assertTrue(self.m.hold_frames)
        self.reply()
        packet = json.loads(self.manager.session.commands[-1].partition(" ")[2])
        self.assertEqual(packet["view"], {"view": "explored"})
        self.assertEqual(packet["document"], 10)
        self.assertTrue(self.m.hold_frames)
        self.reply({"view": "explored"})
        self.assertTrue(self.m.hold_frames)
        self.manager.session.frameReady.emit(QImage())
        self.assertFalse(self.m.hold_frames)
        self.assertEqual(self.manager.reveals, 1)
        self.time.return_value += 0.3
        self.m.tick()
        self.reply({"view": "continued"})
        self.assertEqual(
            sum(c.startswith("view-restore ") for c in self.manager.session.commands), 1
        )

    def test_disabled_take_neither_restores_nor_overwrites_previous_memory(self):
        self.go()
        self.reply({"view": "saved"})
        self.current = {"view": "saved"}
        self.go("a", False)
        count = len(self.manager.session.commands)
        self.current = {"view": "disabled exploration"}
        self.m.tick()
        self.assertEqual(len(self.manager.session.commands), count)
        self.assertEqual(self.m.cache["a" * 64], {"view": "saved"})

    def test_presets_and_baked_revisions_have_separate_memory(self):
        self.go("a")
        self.reply({"view": "A"})
        self.current = {"view": "A"}
        self.go("b")
        self.reply({"view": "B"})
        self.assertEqual(self.m.cache["a" * 64], {"view": "A"})
        self.assertEqual(self.m.cache["b" * 64], {"view": "B"})
        self.assertFalse(
            any(c.startswith("view-restore ") for c in self.manager.session.commands)
        )

    def test_final_capture_has_a_150ms_bound_and_does_not_replay_late_reply(self):
        self.go()
        self.reply()
        snapshot = {
            "html_view_key": "b" * 64,
            "html_view_schema": "camera-v1",
            "html_remember_last_view": True,
        }
        self.assertFalse(self.m.before_navigation(snapshot, "/b.html", 2))
        pending = copy.deepcopy(self.m.pending)
        self.time.return_value += 0.16
        self.assertTrue(self.m.before_navigation(snapshot, "/b.html", 2))
        self.manager.session.viewStateReady.emit(
            {
                "request": pending["request"],
                "document": 10,
                "value": {
                    "ok": True,
                    "schema": "camera-v1",
                    "view": {"view": "too late"},
                },
            }
        )
        self.assertNotEqual(self.m.cache["a" * 64], {"view": "too late"})

    def test_initial_request_waits_for_matching_manager_and_fresh_frame(self):
        snapshot = {
            "html_view_key": "a" * 64,
            "html_view_schema": "camera-v1",
            "html_remember_last_view": True,
        }
        self.m.before_navigation(snapshot, "/a.html", 1)
        self.assertEqual(self.manager.session.commands, [])
        self.manager._live_source = "/a.html"
        self.manager._live_content_revision = 1
        self.manager.session._first_frame_seen = False
        self.m.tick()
        self.assertEqual(self.manager.session.commands, [])
        self.manager.session._first_frame_seen = True
        self.m.tick()
        self.assertEqual(len(self.manager.session.commands), 1)

    def test_wrong_request_schema_document_and_generation_do_not_poison_memory(self):
        for failure in ("request", "schema", "document", "generation"):
            with self.subTest(failure=failure):
                self.m.shutdown()
                self.m.take = None
                self.go()
                if failure == "request":
                    self.reply({"view": "bad"}, request=0)
                elif failure == "schema":
                    self.reply({"view": "bad"}, schema="other")
                elif failure == "document":
                    self.reply({"view": "bad"}, document=0)
                else:
                    self.manager.session._generation += 1
                    self.reply({"view": "bad"})
                self.assertNotIn("a" * 64, self.m.cache)

    def test_unresponsive_restore_falls_back_within_one_second(self):
        self.m.cache["a" * 64] = {"view": "saved"}
        self.go()
        self.assertTrue(self.m.hold_frames)
        self.time.return_value += 1.01
        self.m.tick()
        self.assertFalse(self.m.hold_frames)
        self.assertEqual(self.manager.reveals, 1)

    def test_restore_without_new_paint_has_bounded_reveal_fallback(self):
        self.m.cache["a" * 64] = {"view": "saved"}
        self.go()
        self.reply()
        self.reply({"view": "saved"})
        self.time.return_value += 0.26
        self.m.tick()
        self.assertFalse(self.m.hold_frames)

    def begin_fenced_restore(self):
        self.m.cache["a" * 64] = {"view": "saved"}
        self.go()
        self.reply()
        self.assertEqual(self.m.pending["purpose"], "restore")

    def paint(self, sequence):
        self.manager.session._last_frame_sequence = sequence
        self.manager.session.frameReady.emit(QImage())

    def test_restore_paint_before_ack_reveals_immediately_without_another_frame(self):
        self.begin_fenced_restore()
        self.paint(102)
        self.assertTrue(self.m.hold_frames)
        self.reply({"view": "saved"}, after_frame="100")
        self.assertFalse(self.m.hold_frames)
        self.assertEqual(self.manager.reveals, 1)
        self.assertEqual(self.time.return_value, 1000.0)

    def test_restore_ack_before_paint_waits_only_for_fenced_pixels(self):
        self.begin_fenced_restore()
        self.reply({"view": "saved"}, after_frame="100")
        self.paint(100)
        self.assertTrue(self.m.hold_frames)
        self.paint(102)
        self.assertFalse(self.m.hold_frames)
        self.assertEqual(self.manager.reveals, 1)

    def test_pre_restore_frame_does_not_satisfy_the_paint_fence(self):
        self.begin_fenced_restore()
        self.paint(98)
        self.reply({"view": "saved"}, after_frame="100")
        self.assertTrue(self.m.hold_frames)
        self.paint(100)
        self.assertTrue(self.m.hold_frames)
        self.paint(102)
        self.assertFalse(self.m.hold_frames)

    def test_failed_repaint_keeps_bounded_fallback(self):
        self.begin_fenced_restore()
        self.reply({"view": "saved"}, after_frame="100")
        self.paint(100)
        self.time.return_value += 0.26
        self.m.tick()
        self.assertFalse(self.m.hold_frames)

    def test_frame_fence_is_retired_when_navigating_away(self):
        self.begin_fenced_restore()
        self.reply({"view": "saved"}, after_frame="100")
        self.go("b", False)
        self.paint(102)
        self.assertEqual(self.manager.reveals, 0)
        self.assertIsNone(self.m._reveal_frame_sequence)

    def test_bad_or_legacy_frame_fence_uses_existing_fallback(self):
        for sequence in (
            None,
            100,
            True,
            "-2",
            "1",
            "1.0",
            "٢",
            "9" * 21,
            "18446744073709551616",
        ):
            with self.subTest(sequence=sequence):
                self.m.shutdown()
                self.m.take = None
                self.begin_fenced_restore()
                self.paint(102)
                self.reply({"view": "saved"}, after_frame=sequence)
                self.assertTrue(self.m.hold_frames)
                self.paint(104)
                self.assertFalse(self.m.hold_frames)

    def test_large_frame_sequence_keeps_full_integer_precision(self):
        self.begin_fenced_restore()
        sequence = 2**60
        self.paint(sequence)
        self.reply({"view": "saved"}, after_frame=str(sequence))
        self.assertTrue(self.m.hold_frames)
        self.paint(sequence + 2)
        self.assertFalse(self.m.hold_frames)

    def test_missing_or_old_helper_does_not_send_commands(self):
        self.manager.session._view_bridge_version = 0
        self.go()
        self.m.tick()
        self.assertEqual(self.manager.session.commands, [])

    def test_slow_load_does_not_expire_restore_hold_before_first_frame(self):
        self.m.cache["a" * 64] = {"view": "saved"}
        self.manager.session._first_frame_seen = False
        self.go()
        self.time.return_value += 3
        self.m.tick()
        self.assertTrue(self.m.hold_frames)
        self.manager.session._first_frame_seen = True
        self.m.tick()
        self.reply()
        self.reply({"view": "saved"})
        self.manager.session.frameReady.emit(QImage())
        self.assertFalse(self.m.hold_frames)

    def test_initial_package_state_can_settle_before_restore(self):
        self.m.cache["a" * 64] = {"view": "saved"}
        self.go()
        self.reply(ok=False)
        self.assertTrue(self.m.hold_frames)
        self.time.return_value += 0.11
        self.m.tick()
        self.reply()
        self.assertEqual(self.m.pending["purpose"], "restore")
        self.reply({"view": "saved"})
        self.manager.session.frameReady.emit(QImage())
        self.assertFalse(self.m.hold_frames)

    def test_failed_initial_discovery_does_not_restore_after_hold_deadline(self):
        self.m.cache["a" * 64] = {"view": "saved"}
        self.go()
        self.reply(ok=False)
        self.time.return_value += 1.1
        self.m.tick()
        self.reply({"view": "start"})
        self.assertFalse(self.m.hold_frames)
        self.assertFalse(
            any(c.startswith("view-restore ") for c in self.manager.session.commands)
        )

    def test_real_renderer_keeps_incoming_frame_hidden_until_restore_ack(self):
        from types import SimpleNamespace
        from chi_rho_studio.cef_custom_html import CefCustomHtmlManager

        self.m.cache["a" * 64] = {"view": "saved"}
        frames, mirrors = [], []
        self.manager._hosts = [
            SimpleNamespace(
                set_custom_active=lambda active: None, set_custom_frame=frames.append
            )
        ]
        self.manager._custom_visible = True
        self.manager._publish_output_mirror = lambda **kw: mirrors.append(kw)
        self.manager._custom_first_frame_ready = (
            lambda: CefCustomHtmlManager._custom_first_frame_ready(self.manager)
        )
        self.manager.view_memory = self.m
        image = QImage(8, 8, QImage.Format.Format_ARGB32)
        image.fill(0)
        self.manager.session.last_image = image
        self.go()
        CefCustomHtmlManager._distribute_custom_frame(self.manager, image)
        CefCustomHtmlManager._custom_first_frame_ready(self.manager)
        self.assertEqual(frames, [])
        self.assertEqual(mirrors, [])
        self.reply()
        self.reply({"view": "saved"})
        self.manager.session.frameReady.emit(image)
        self.assertEqual(len(frames), 1)
        self.assertEqual(mirrors, [{"ready": True}])

    def test_shutdown_clears_all_session_views(self):
        self.go()
        self.reply()
        self.m.shutdown()
        self.assertEqual(self.m.cache, {})
        self.assertIsNone(self.m.pending)

    def test_cache_is_bounded_and_same_url_retake_uses_new_document(self):
        for i in range(256):
            self.m.cache[str(i)] = {"view": str(i)}
        self.go()
        self.reply({"view": "saved"})
        self.assertEqual(len(self.m.cache), 256)
        self.assertNotIn("0", self.m.cache)
        self.current = {"view": "saved"}
        self.go("a")
        self.reply(document=20)
        packet = json.loads(self.manager.session.commands[-1].partition(" ")[2])
        self.assertEqual(packet["document"], 20)
        self.reply({"view": "saved"}, document=20)

    def test_same_url_manual_reload_retires_document_and_restores_saved_view(self):
        self.go()
        self.reply({"view": "explored"})
        self.manager.session._suppress_frames = True
        self.manager.session._first_frame_seen = False
        self.m.tick()
        self.assertTrue(self.m.hold_frames)
        self.assertIsNone(self.m.active["document"])
        self.manager.session._suppress_frames = False
        self.manager.session._first_frame_seen = True
        self.m.tick()
        self.reply({"view": "start"}, document=20)
        packet = json.loads(self.manager.session.commands[-1].partition(" ")[2])
        self.assertEqual(packet["document"], 20)
        self.assertEqual(packet["view"], {"view": "explored"})

    def test_self_reload_document_change_does_not_overwrite_saved_view(self):
        self.go()
        self.reply({"view": "explored"})
        self.time.return_value += 0.3
        self.m.tick()
        self.reply({"view": "start"}, document=20)
        self.assertEqual(self.m.pending["purpose"], "restore")
        self.assertEqual(self.m.cache["a" * 64], {"view": "explored"})

    def test_malformed_view_cannot_replace_last_good_capture(self):
        self.go()
        self.reply({"view": "good"})
        self.time.return_value += 0.3
        self.m.tick()
        self.reply({"view": float("nan")})
        self.assertEqual(self.m.cache["a" * 64], {"view": "good"})


class DefinitionTests(unittest.TestCase):
    def test_session_publishes_delivered_sequence_before_frame_callback(self):
        from types import SimpleNamespace
        from PySide6.QtCore import QProcess
        from chi_rho_studio.cef_custom_html import CefCustomHtmlSession

        session = CefCustomHtmlSession.__new__(CefCustomHtmlSession)
        QObject.__init__(session)
        image = QImage(2, 2, QImage.Format.Format_ARGB32)
        session.process = SimpleNamespace(state=lambda: QProcess.ProcessState.Running)
        session._reader = SimpleNamespace(read_new=lambda: image, sequence=102)
        session._suppress_frames = False
        session._first_frame_seen = True
        session._last_frame_sequence = 98
        seen = []
        session.frameReady.connect(lambda _: seen.append(session._last_frame_sequence))
        session._poll_frame()
        self.assertEqual(seen, [102])
        session._suppress_frames = True
        session._reader.sequence = 104
        session._poll_frame()
        self.assertEqual(session._last_frame_sequence, 102)
        self.assertEqual(seen, [102])

    def test_private_native_parser_recognizes_version_and_bounds_payload(self):
        from chi_rho_studio.cef_custom_html import CefCustomHtmlSession

        session = CefCustomHtmlSession.__new__(CefCustomHtmlSession)
        QObject.__init__(session)
        received = []
        session.viewStateReady.connect(received.append)
        session._handle_private_stdout_line("[CEF OSR] VIEW_BRIDGE 1")
        self.assertEqual(session._view_bridge_version, 1)
        session._handle_private_stdout_line('[CEF OSR] VIEW_STATE {"request":1}')
        session._handle_private_stdout_line("[CEF OSR] VIEW_STATE invalid")
        session._handle_private_stdout_line("[CEF OSR] VIEW_STATE " + ("x" * 65536))
        self.assertEqual(received, [{"request": 1}])

    def test_capability_and_opaque_json_validation(self):
        self.assertEqual(normalize_view_definition(CAP), CAP)
        value = {"camera": [1, 2.5, True, None], "label": "гора"}
        self.assertEqual(normalize_view(value), value)
        for bad in (
            {"version": True, "schema": "x"},
            {"version": 1, "schema": ""},
            {**CAP, "extra": 1},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_view_definition(bad)
        deep = {}
        cursor = deep
        for _ in range(12):
            cursor["child"] = {}
            cursor = cursor["child"]
        for bad in (
            [],
            {"x": float("nan")},
            {"x": float("inf")},
            {"x": "a" * 4097},
            {"constructor": {}},
            deep,
            {"x": [0] * 600},
            {"x": "\x00"},
        ):
            with self.subTest(bad=str(bad)[:40]), self.assertRaises(ValueError):
                normalize_view(bad)

    def test_service_plan_strips_runtime_keys_but_keeps_boolean_choice(self):
        queue = [
            {
                "html_remember_last_view": True,
                "html_view_key": "private",
                "html_view_schema": "schema",
                "_runtime_html_view": {"x": 1},
            }
        ]
        self.assertEqual(
            _queue_without_runtime_state(queue), [{"html_remember_last_view": True}]
        )
        self.assertIn("_runtime_html_view", queue[0])


class PresetViewTests(unittest.TestCase):
    def setUp(self):
        from test_named_bakes import NamedBakeTests

        self.case = NamedBakeTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.manifest["view_state"] = CAP
        path = self.case.root / "package" / "crs-scene.json"
        path.write_text(json.dumps(self.case.manifest))
        source = self.case.library.import_html(
            path.parent / "index.html", "View package"
        )
        self.case.sid = source["id"]
        self.library, self.sid = self.case.library, source["id"]
        source = self.case.named()
        self.identity = source["crs_named_selected_id"]
        self.record = self.case.bake()

    def save_default(self, value=True):
        source = self.library.get(self.sid)
        return self.library.save_named_draft(
            self.sid,
            "View 1",
            source.get("crs_scene_values", {}),
            entry_id=self.identity,
            remember_last_view=value,
        )

    def dialog(self):
        from test_preset_authoring import PresetAuthoringTests

        dialog = self.case.dialog()
        dialog._named_save_callback = PresetAuthoringTests.settings_save(self)
        return dialog

    def test_default_save_does_not_change_artifact_or_need_rebake(self):
        before = self.library.source_path(self.record).read_bytes()
        self.save_default()
        self.library.reload()
        self.assertTrue(preset_default(self.library, self.record))
        self.assertEqual(self.library.source_path(self.record).read_bytes(), before)
        self.assertEqual(evaluate_bake_status(self.case.status()), "current")
        self.assertNotIn("remember_last_view", self.library.get(self.record["id"]))

    def test_default_survives_rename_and_rebake_has_new_runtime_key(self):
        self.save_default()
        a = {}
        prepare_view_take(a, self.library, self.record)
        source = self.library.get(self.sid)
        self.library.save_named_draft(
            self.sid, "Renamed", source["crs_scene_values"], entry_id=self.identity
        )
        self.assertTrue(
            preset_default(self.library, self.library.get(self.record["id"]))
        )
        new = self.case.bake()
        b = copy.deepcopy(a)
        prepare_view_take(b, self.library, new)
        self.assertNotEqual(a["html_view_key"], b["html_view_key"])

    def test_details_checkbox_is_staged_and_save_persists_it(self):
        d = self.dialog()
        before = self.library.index_path.read_bytes()
        self.assertFalse(d.remember_view_default.isHidden())
        d.remember_view_default.setChecked(True)
        self.assertEqual(self.library.index_path.read_bytes(), before)
        d._finish(1)
        self.assertTrue(preset_default(self.library, self.record))

    def test_close_discards_default_and_switch_saves_outgoing_default(self):
        d = self.dialog()
        d.remember_view_default.setChecked(True)
        d.close()
        self.assertFalse(preset_default(self.library, self.record))
        other = self.case.save("Other", "B")
        self.library.select_named_bake(self.sid, self.identity)
        d = self.dialog()
        d.remember_view_default.setChecked(True)
        i = d.named_bake_combo.findData(other["crs_named_selected_id"])
        d.named_bake_combo.setCurrentIndex(i)
        d.named_bake_combo.activated.emit(i)
        self.assertTrue(preset_default(self.library, self.record))
        self.assertFalse(d.remember_view_default.isChecked())

    def test_front_override_snapshots_and_resets_without_changing_default(self):
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner.queue = []
        owner._media_queue_editor_row = -1
        owner._save_session = lambda: None
        self.addCleanup(owner.close)
        choice = HtmlViewChoice(owner)
        choice.load(self.record, self.library, "host")
        self.assertFalse(choice.isHidden())
        choice.setChecked(True)
        item = {}
        choice.snapshot(item)
        choice.reset_default()
        self.assertEqual(item, {"html_remember_last_view": True})
        self.assertFalse(choice.isChecked())
        self.assertFalse(preset_default(self.library, self.record))

    def test_front_bound_entry_edit_affects_only_that_queue_occurrence(self):
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner.queue = [
            {"media_id": self.record["id"], "html_remember_last_view": False},
            {"media_id": self.record["id"], "html_remember_last_view": False},
        ]
        owner._media_queue_editor_row = 0
        saved = []
        owner._save_session = lambda: saved.append(True)
        self.addCleanup(owner.close)
        choice = HtmlViewChoice(owner)
        choice.load(self.record, self.library, "host")
        choice.setChecked(True)
        self.assertTrue(owner.queue[0]["html_remember_last_view"])
        self.assertFalse(owner.queue[1]["html_remember_last_view"])
        self.assertEqual(saved, [True])
        self.assertFalse(preset_default(self.library, self.record))

    def test_post_add_reset_keeps_the_queued_choice_and_prepares_default(self):
        from chi_rho_studio.main_window import MainWindow

        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner.queue = [{"media_id": self.record["id"], "html_remember_last_view": True}]
        owner._media_queue_editor_row = 0
        owner._media_queue_editor_media_id = self.record["id"]
        owner._save_session = lambda: None
        self.addCleanup(owner.close)
        owner.html_view_choice = HtmlViewChoice(owner)
        owner.html_view_choice.load(self.record, self.library, "host")
        MainWindow._reset_front_view_choice(owner)
        self.assertFalse(owner.html_view_choice.isChecked())
        self.assertIsNone(owner.html_view_choice.bound)
        self.assertEqual(owner._media_queue_editor_row, -1)
        self.assertTrue(owner.queue[0]["html_remember_last_view"])

    def test_same_selected_queue_row_can_reopen_override_after_add_reset(self):
        from types import SimpleNamespace
        from chi_rho_studio.main_window import MainWindow

        calls = []
        owner = SimpleNamespace(
            queue=[{"media_id": self.record["id"]}],
            queue_list=SimpleNamespace(row=lambda item: 0),
            _media_queue_editor_row=-1,
            _front_media_library_for_source=lambda scope: self.library,
            _queue_selection_changed=calls.append,
        )
        MainWindow._queue_view_memory_clicked(owner, object())
        self.assertEqual(calls, [0])
        owner._media_queue_editor_row = 0
        MainWindow._queue_view_memory_clicked(owner, object())
        self.assertEqual(calls, [0])

    def test_blank_new_preset_starts_with_default_off_and_localized_label(self):
        self.save_default()
        d = self.dialog()
        d.named_bake_combo.setCurrentIndex(0)
        d.named_bake_combo.activated.emit(0)
        self.assertFalse(d.remember_view_default.isChecked())
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales", "ru-RU")
        self.addCleanup(owner.close)
        self.assertEqual(HtmlViewChoice(owner).text(), "Запоминать последний вид")

    def test_bad_manifest_capability_has_localized_diagnostic(self):
        from chi_rho_studio.html_scene_manifest import (
            load_html_scene_manifest,
            HtmlSceneManifestError,
        )
        from chi_rho_studio.package_messages import package_error_text

        path = self.case.root / "package" / "crs-scene.json"
        manifest = dict(self.case.manifest)
        manifest["view_state"] = {"version": 2, "schema": "x"}
        path.write_text(json.dumps(manifest))
        with self.assertRaises(HtmlSceneManifestError) as error:
            load_html_scene_manifest(path.parent)
        text = package_error_text(
            TranslationManager(ROOT / "locales", "ru-RU"), error.exception
        )
        self.assertIn("Поле view_state", text)

    def test_take_resolves_capability_and_scope_from_record_and_honors_override(self):
        self.save_default()
        default = {}
        prepare_view_take(default, self.library, self.record)
        self.assertTrue(default["html_remember_last_view"])
        override = {**default, "html_remember_last_view": False}
        prepare_view_take(override, self.library, self.record)
        self.assertFalse(override["html_remember_last_view"])
        self.assertEqual(default["html_view_key"], override["html_view_key"])
        guest = {**default, "_guest_media": True}
        prepare_view_take(guest, self.library, self.record)
        self.assertNotEqual(default["html_view_key"], guest["html_view_key"])
        untrusted = {
            "html_view_key": "forged",
            "html_view_schema": "forged",
            "html_remember_last_view": True,
        }
        prepare_view_take(untrusted, self.library, {"id": "ordinary", "kind": "html"})
        self.assertNotIn("html_view_key", untrusted)
        self.assertNotIn("html_remember_last_view", untrusted)

    def test_output_state_carries_only_choice_identity_and_schema(self):
        item = {"type": "media", "media_kind": "html", "html_url": "/map.html"}
        prepare_view_take(item, self.library, self.record)
        state = OutputState()
        state.show(item)
        snapshot = state.snapshot()
        self.assertEqual(snapshot["html_view_key"], item["html_view_key"])
        self.assertFalse(snapshot["html_remember_last_view"])
        self.assertNotIn("_runtime_html_view", snapshot)
        state.show({"type": "bible"})
        self.assertEqual(state.snapshot()["html_view_key"], "")

    def test_guest_plan_keeps_choice_capability_and_default_but_no_live_view(self):
        from chi_rho_studio.media_library import MediaLibrary

        self.save_default()
        item = {
            "type": "media",
            "media_kind": "html",
            "media_id": self.record["id"],
            "reference": "View 1",
            "source_snapshot": self.record["source"],
            "html_url": self.library.source_url(self.record),
            "html_remember_last_view": True,
            "_runtime_html_view": {"view": "private"},
        }
        plan = self.case.root / "views.chirho"
        save_service_plan(
            plan,
            name="Views",
            queue=[item],
            app_version="0.15.1jp",
            media_library=self.library,
        )
        destination = MediaLibrary(self.case.root / "guest")
        loaded = load_service_plan(plan, media_library=destination)
        restored = loaded["queue"][0]
        record = destination.get(restored["media_id"])
        self.assertTrue(restored["html_remember_last_view"])
        self.assertEqual(view_definition(record), CAP)
        self.assertNotIn("crs_named_bakes", record)
        self.assertNotIn("_runtime_html_view", restored)
        self.assertTrue(preset_default(destination, record))
        self.assertTrue(preset_default(self.library, self.record))

    def test_quick_recall_uses_default_without_a_queue_or_front_choice(self):
        from types import SimpleNamespace
        from chi_rho_studio.main_window import MainWindow

        self.save_default()
        owner = SimpleNamespace(
            media_library=self.library,
            _html_media_uses_audio_controls=lambda *args: False,
        )
        item = MainWindow._quick_recall_media_item(
            owner, self.library.named_recall_reference(self.record)
        )
        self.assertTrue(item["html_remember_last_view"])
        self.assertEqual(item["media_id"], self.record["id"])

    def test_old_queue_entry_stays_off_and_runtime_keys_are_not_trusted(self):
        from types import SimpleNamespace
        from chi_rho_studio.main_window import MainWindow

        self.save_default()
        owner = SimpleNamespace(media_library=self.library, guest_media_library=None)
        item = {
            "media_id": self.record["id"],
            "html_view_key": "forged",
            "html_view_schema": "forged",
        }
        resolved = MainWindow._resolve_queue_media(owner, item)
        self.assertFalse(resolved["html_remember_last_view"])
        self.assertNotEqual(resolved["html_view_key"], "forged")
        missing = MainWindow._resolve_queue_media(
            owner, {"media_id": "missing", "html_view_key": "forged"}
        )
        self.assertNotIn("html_view_key", missing)

    def test_unsupported_and_read_only_details_do_not_offer_default(self):
        d = self.case.dialog(read_only=True)
        self.assertTrue(d.remember_view_default.isHidden())
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner.queue = []
        self.addCleanup(owner.close)
        choice = HtmlViewChoice(owner)
        choice.load({"id": "video", "kind": "video"}, self.library, "host")
        self.assertTrue(choice.isHidden())

    def test_invalid_default_and_failed_save_leave_existing_preference_intact(self):
        before = self.library.index_path.read_bytes()
        from chi_rho_studio.media_library import MediaLibraryError

        with self.assertRaises(MediaLibraryError):
            self.save_default("true")
        with patch.object(self.library, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.save_default()
        self.assertEqual(self.library.index_path.read_bytes(), before)
        self.assertFalse(preset_default(self.library, self.record))


if __name__ == "__main__":
    unittest.main()
