"""Exercise queue and template closure with real session persistence and plan decisions."""
import ast
from contextlib import closing
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.bible_source_texts import original_text_candidates, resolve_original_text_sources
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.queue_thumbnails import (
    assign_new_occurrence_id, delete_occurrence_thumbnail, delete_queue_thumbnails,
    ensure_unique_occurrence_ids, occurrence_id,
    restore_queue_thumbnails,
)
from chi_rho_studio.state import OutputState


SESSION_MODES = ("restore_prompt", "restore_quiet", "empty_prompt", "plan_prompt", "plan_quiet")
BIBLE_SELECTOR_METHODS = (
    "_load_translations", "_all_bible_selection_rows", "_installed_translation_abbreviations",
    "_current_bible_key", "_current_parallel_key", "_bible_key_parts", "_bible_key_exists",
    "_bible_database_for_source", "_translation_key_for_abbreviation", "_guest_bible_label",
    "_first_parallel_key", "_set_combo_data", "_bible_abbreviation_for_key",
    "_parallel_selection_changed", "_refresh_display_mode_availability",
    "_set_combo_item_enabled", "_refresh_display_mode_controls", "_refresh_parallel_book_notice",
)


class BibleSelector:
    """The selector state needed by the Bible reload methods."""

    def __init__(self, values=()):
        self.clear()
        for value in values:
            self.addItem(value, value)

    def clear(self):
        self.items = []
        self.index = -1

    def addItem(self, _label, data):
        self.items.append(data)
        if self.index == -1:
            self.index = 0

    def count(self):
        return len(self.items)

    def itemData(self, index):
        return self.items[index]

    def currentData(self, role=None):
        if self.index >= 0 and role is None:
            return self.itemData(self.index)
        return None

    def setCurrentIndex(self, index):
        self.index = index

    def model(self):
        return SimpleNamespace(item=lambda _index: None)

    def setItemData(self, *_):
        pass

    def setToolTip(self, *_):
        pass

    def setVisible(self, *_):
        pass

    def property(self, _name):
        return None


def method_scope():
    # Load these methods without building a Qt window or launching output workers.
    scope = dict(_guarded_service_plan_open=lambda method: method, copy=copy, hashlib=hashlib, json=json, os=os, Path=Path, re=re,
                 tempfile=tempfile, restore_queue_thumbnails=restore_queue_thumbnails,
                 assign_new_occurrence_id=assign_new_occurrence_id,
                 delete_occurrence_thumbnail=delete_occurrence_thumbnail,
                 delete_queue_thumbnails=delete_queue_thumbnails,
                 original_text_candidates=original_text_candidates,
                 resolve_original_text_sources=resolve_original_text_sources,
                 ensure_unique_occurrence_ids=ensure_unique_occurrence_ids, occurrence_id=occurrence_id)
    digest_names = {"_canonical_json_bytes", "_queue_without_runtime_state", "queue_digest",
                    "normalized_plan_path", "suggested_plan_filename"}
    plan_file = ROOT / "chi_rho_studio/service_plans.py"
    plans = ast.parse(plan_file.read_text(encoding="utf-8"))
    names = [node for node in plans.body if isinstance(node, ast.FunctionDef) and node.name in digest_names]
    scope.update(SERVICE_PLAN_EXTENSION=".chirho", ServicePlanError=ValueError)
    exec(compile(ast.Module(body=names, type_ignores=[]), str(plan_file), "exec"), scope)

    window_file = ROOT / "chi_rho_studio/main_window.py"
    window = next(node for node in ast.parse(window_file.read_text(encoding="utf-8")).body
                  if isinstance(node, ast.ClassDef) and node.name == "MainWindow")
    methods = {node.name: node for node in window.body if isinstance(node, ast.FunctionDef)}
    selected = [
        "clear_queue", "_clear_queue_contents", "_confirm_clear_queue",
        "_detach_empty_host_service_plan",
        "remove_queue_item", "_add_queue_divider",
        "_queue_thumbnail_directory", "_delete_active_queue_thumbnails",
        "_save_session", "_load_session", "_restore_queue_from_session_payload",
        "_backup_template_edit_session", "_show_template_session_recovery", "_clear_startup_session_queue",
        "_load_startup_service_plan_into_session", "_defer_for_download_shutdown", "_resume_confirmed_close",
        "_change_workspace", "_restart_application", "_finish_application_restart", "closeEvent",
        "_service_plan_is_dirty", "_open_requires_save_confirmation", "_confirm_service_plan_change",
        "_session_restores_queue", "_session_uses_startup_plan", "_session_prompts_on_exit_or_restart",
        "_recent_entry_for_path", "_resolve_recent_service_plan", "_same_service_plan_path",
        "save_current_service_plan", "save_service_plan_as", "_open_service_plan_path",
        "_dispatch_service_plan_open", "_finish_service_plan_open_progress", "_service_plan_open_warnings",
        "new_service_plan_template", "close_service_plan_template", "_is_editing_template",
        "_is_guest_plan", "_capture_host_session_for_guest", "_clear_guest_plan_state",
        "_confirm_guest_plan_close", "save_guest_service_plan_as", "_restore_host_session_after_guest",
    ]

    # Keep the Plan and startup fields from the real settings methods. Other
    # fields require a fully constructed MainWindow and are unrelated here.
    fields = {"active_service_plan", "active_service_plan_name", "template_edit_plan",
              "template_session_recovery",
              "saved_plan_queue_digest", "unsaved_local_service_plan", "startup_service_plan",
              "session_queue_mode"}
    snapshot = methods["_settings_snapshot"]
    settings = next(node for node in snapshot.body if isinstance(node, ast.Return))
    settings.value.keys, settings.value.values = map(list, zip(*[
        (key, value) for key, value in zip(settings.value.keys, settings.value.values)
        if key.value in fields
    ]))
    snapshot.body = [settings]

    restore = methods["_set_settings"]
    markers = [ast.unparse(node) for node in restore.body]
    start_identity = next(i for i, code in enumerate(markers) if code.startswith("active_plan ="))
    end_identity = next(i for i, code in enumerate(markers) if code.startswith("self.scroll_mode ="))
    start_policy = next(i for i, code in enumerate(markers) if code.startswith("session_queue_mode ="))
    end_policy = next(i for i, code in enumerate(markers) if code.startswith("self.default_bible ="))
    restore.body = restore.body[start_identity:end_identity] + restore.body[start_policy:end_policy]
    future = ast.parse("from __future__ import annotations").body[0]
    nodes = [methods[name] for name in (*selected, *BIBLE_SELECTOR_METHODS)]
    module = ast.Module(body=[future, *nodes, snapshot, restore], type_ignores=[])
    exec(compile(module, str(window_file), "exec"), scope)
    return scope, [*selected, "_settings_snapshot", "_set_settings"]


class ClearQueueServicePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scope, cls.methods = method_scope()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.saved_plan = self.root / "Sunday.chirho"
        self.saved_plan.write_bytes(b"original saved plan")
        self.scope.update(QMessageBox=Mock(), QFileDialog=Mock(), QListWidgetItem=lambda text: text,
                          QTimer=Mock(), read_service_plan_info=Mock(return_value={"owner_workspace_id": "host", "name": "Test plan"}),
                          ServicePlanOpenProgressDialog=Mock(),
                          QDateTime=Mock(), QApplication=Mock(), super=Mock(),
                          cancel_download_workers=Mock(return_value=True))
        self.scope["QApplication"].instance.return_value = None
        self.scope["QMessageBox"].StandardButton = SimpleNamespace(Save=1, Discard=2, Cancel=4)
        self.scope["QDateTime"].currentDateTime.return_value.date.return_value.toString.return_value = "2026-11-25"
        self.make_prompt("cancel")

    def make_prompt(self, choice):
        dialog = self.scope["QMessageBox"].return_value
        buttons = {key: object() for key in ("save", "discard", "cancel")}
        dialog.exec.return_value = getattr(self.scope["QMessageBox"].StandardButton, choice.title())
        dialog.addButton.side_effect = lambda label, *_: buttons[
            "save" if str(label).startswith("Save") else "discard" if str(label).startswith("Discard") else "cancel"
        ]
        dialog.button.return_value = buttons["discard"]
        dialog.clickedButton.return_value = buttons[choice]

    def make_clear_prompt(self, choice):
        box = self.scope["QMessageBox"].return_value = Mock()
        ok, cancel = object(), object()
        box.addButton.side_effect = [ok, cancel]
        box.clickedButton.return_value = {
            "ok": ok, "cancel": cancel, "escape": cancel, "close": None,
        }[choice]
        return box, cancel

    def host(self, *, named=True):
        h = Mock()
        for name in self.methods:
            method = self.scope[name]
            setattr(h, name, method.__func__ if isinstance(method, staticmethod) else MethodType(method, h))
        h.i18n.tr.side_effect = lambda _key, fallback, **fields: fallback.format(**fields)
        h.guest_session_root = None
        h._guest_bulk_thumbnail_ids = set()
        h.workspace = SimpleNamespace(workspace_id="host", paths=SimpleNamespace(
            root=self.root, thumbnails=self.root, service_plans=self.root,
        ))
        h.session_path = self.root / "session.json"
        h._legacy_workspace_language = {}
        h._loading_session = h._restart_in_progress = h._unsaved_local_service_plan = False
        h._service_plan_open_active = False
        h._service_plan_open_progress = None
        h._download_shutdown_pending = False
        h._download_close_confirmed = h._close_prompt_active = False
        h.isEnabled.return_value = True
        h._template_session_recovery = None
        h._guest_host_session_snapshot = h.guest_service_plan_path = h.template_edit_path = None
        h.session_queue_mode = "restore_prompt"
        h.startup_service_plan_path = self.saved_plan
        h._detached_media_from_session_payload.return_value = {}
        h._detached_media = {}
        h._selected_media_id = ""
        h._media_queue_editor_row = -1
        h.queue = [{"type": "text", "reference": "Sunday"}] if named else []
        ensure_unique_occurrence_ids(h.queue)
        h.current_queue_index = 0 if named else -1
        h.queue_list.currentRow.return_value = h.current_queue_index
        h.queue_list.clear.side_effect = lambda: setattr(h.queue_list.currentRow, "return_value", -1)
        h.current_service_plan_path = self.saved_plan if named else None
        h.current_service_plan_name = self.saved_plan.stem if named else "Untitled Service Plan"
        h._saved_plan_queue_digest = self.scope["queue_digest"](h.queue)
        h.state = OutputState()
        if named:
            h.state.show(h.queue[0])
        h._replace_queue_contents.side_effect = lambda queue, **_: setattr(h, "queue", queue)
        h._write_current_service_plan.return_value = True
        h.db.translations.return_value = []
        return h

    def assert_clean_untitled(self, window):
        self.assertEqual(window.queue, [])
        self.assertEqual(window.current_queue_index, -1)
        self.assertIsNone(window.current_service_plan_path)
        self.assertIsNone(window.template_edit_path)
        self.assertFalse(window._unsaved_local_service_plan)
        self.assertEqual(window.current_service_plan_name, "Untitled Service Plan")
        self.assertFalse(window._service_plan_is_dirty())

    def test_clear_close_restart_then_open_needs_no_save(self):
        window = self.host()
        window.template_edit_path = self.saved_plan
        window.clear_queue()
        self.assert_restart_and_open_needs_no_save(window)

    def assert_restart_and_open_needs_no_save(self, window):
        self.assert_clean_untitled(window)
        self.assertTrue(window.session_path.is_file())
        self.assertTrue(window._confirm_service_plan_change(context="exit"))
        window._save_session()  # The same persistence used for normal close.
        restarted = self.host()
        restarted.startup_service_plan_path = None
        restarted._load_session()
        self.assert_clean_untitled(restarted)
        self.assertEqual(restarted.startup_service_plan_path, self.saved_plan)
        replacement = self.root / "Evening.chirho"
        replacement.write_bytes(b"other saved plan")
        restarted._read_service_plan_in_background.return_value = (
            {"queue": [{"type": "text", "reference": "Evening"}]}, ""
        )
        restarted._open_service_plan_path(replacement)
        self.assertEqual(restarted.current_service_plan_path, replacement)
        self.scope["QMessageBox"].assert_not_called()
        self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_clear_clean_empty_queue_repeatedly_needs_no_save(self):
        window = self.host(named=False)
        window.clear_queue()
        window.clear_queue()
        self.assert_clean_untitled(window)
        self.scope["QMessageBox"].assert_not_called()
        window._write_current_service_plan.assert_not_called()

    def test_add_after_clear_marks_dirty_and_save_asks_for_a_new_file(self):
        self.assert_add_after_empty_queue_requires_save_as("clear_queue")

    def test_add_after_final_removal_marks_dirty_and_requires_save_as(self):
        self.assert_add_after_empty_queue_requires_save_as("remove_queue_item")

    def assert_add_after_empty_queue_requires_save_as(self, empty_queue):
        window = self.host()
        getattr(window, empty_queue)()
        window.queue_divider_name.text.return_value = "New service"
        window._add_queue_divider()
        self.assertTrue(window._service_plan_is_dirty())
        saved_as = self.root / "New service.chirho"
        window._write_current_service_plan.side_effect = lambda path: bool(path.write_bytes(b"new plan"))
        picker = self.scope["QFileDialog"].getSaveFileName
        picker.return_value = (str(saved_as), "")
        self.assertTrue(window.save_current_service_plan())
        picker.assert_called_once()
        window._write_current_service_plan.assert_called_once_with(saved_as)
        self.assertEqual(saved_as.read_bytes(), b"new plan")
        self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_ok_clears_modified_or_populated_untitled_plan_without_saving(self):
        for case in ("edited saved plan", "unchanged template copy"):
            with self.subTest(case=case):
                window = self.host()
                if case == "edited saved plan":
                    window.queue[0]["reference"] = "Edited"
                else:
                    window.current_service_plan_path = None
                    window.current_service_plan_name = "Untitled Service Plan"
                    self.assertFalse(window._service_plan_is_dirty())
                box, cancel = self.make_clear_prompt("ok")
                window.clear_queue()
                box.exec.assert_called_once()
                box.setWindowTitle.assert_called_once_with("Clear Queue")
                box.setText.assert_called_once_with("Are you sure you would like to clear the queue?")
                box.setInformativeText.assert_called_once_with("This cannot be undone.")
                roles = self.scope["QMessageBox"].ButtonRole
                self.assertEqual(box.addButton.call_args_list, [
                    call("OK", roles.AcceptRole), call("Cancel", roles.RejectRole),
                ])
                box.setDefaultButton.assert_called_once_with(cancel)
                box.setEscapeButton.assert_called_once_with(cancel)
                self.assert_clean_untitled(window)
                window._write_current_service_plan.assert_not_called()
                self.scope["QFileDialog"].getSaveFileName.assert_not_called()
                self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_session_autosave_and_restore_leave_untitled_contents_unsaved(self):
        window = self.host(named=False)
        window.queue_divider_name.text.return_value = "Unsaved service"
        window._add_queue_divider()
        self.assertTrue(window.session_path.is_file())
        restarted = self.host(named=False)
        restarted._load_session()
        self.assertEqual(restarted.queue, window.queue)
        self.assertIsNone(restarted.current_service_plan_path)
        box, _ = self.make_clear_prompt("ok")
        restarted.clear_queue()
        box.exec.assert_called_once()
        self.assert_clean_untitled(restarted)
        restarted._write_current_service_plan.assert_not_called()

    def test_cancel_escape_or_close_preserves_queue_plan_visuals_and_live_output(self):
        def live_output(window):
            snapshot = window.state.snapshot()
            return {key: snapshot[key] for key in (
                "revision", "content_revision", "idle", "content_type", "reference",
                "verses", "video_url", "announcement_playback_state",
            )}

        for case in ("cancel", "escape", "close"):
            with self.subTest(case=case):
                window = self.host()
                window.template_edit_path = self.saved_plan
                window.queue[0]["reference"] = "Unsaved edit"
                window._front_scene_image_selections = {"hymn": {"card": "card_image:working"}}
                visuals = copy.deepcopy(window._front_scene_image_selections)
                box, _ = self.make_clear_prompt(case)
                before = (window._settings_snapshot(), copy.deepcopy(window.queue),
                          window.current_queue_index, live_output(window))
                window.clear_queue()
                box.exec.assert_called_once()
                self.assertEqual((window._settings_snapshot(), window.queue,
                                  window.current_queue_index, live_output(window)), before)
                self.assertEqual(window._front_scene_image_selections, visuals)
                self.assertTrue(window._service_plan_is_dirty())
                window._media_queue_settings_changed.assert_not_called()
                window._cancel_quick_recall_for_manual_queue_take.assert_not_called()
                window._reset_live_outputs_to_idle.assert_not_called()
                window._cancel_all_queue_thumbnail_jobs.assert_not_called()
                window._refresh_front_scene_image_controls_for_queue_selection.assert_not_called()
                window._write_current_service_plan.assert_not_called()
                self.assertFalse(window.session_path.exists())
                self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_removing_nonfinal_item_still_protects_named_plan_on_open(self):
        window = self.host()
        window.template_edit_path = self.saved_plan
        window.queue.append({"type": "text", "reference": "Next section"})
        ensure_unique_occurrence_ids(window.queue)
        window._saved_plan_queue_digest = self.scope["queue_digest"](window.queue)
        remaining = window.queue[1]
        window.remove_queue_item()
        self.assertEqual(window.queue, [remaining])
        self.assertEqual(window.current_service_plan_path, self.saved_plan)
        self.assertEqual(window.template_edit_path, self.saved_plan)
        self.assertEqual(window.current_service_plan_name, self.saved_plan.stem)
        self.assertTrue(window._service_plan_is_dirty())
        window._restart_in_progress = True
        window._save_session()
        restarted = self.host()
        restarted._load_session()
        self.assertEqual(restarted.queue, [remaining])
        self.assertEqual(restarted.current_service_plan_path, self.saved_plan)
        self.assertEqual(restarted.template_edit_path, self.saved_plan)
        self.assertTrue(restarted._service_plan_is_dirty())
        self.make_prompt("cancel")
        other = self.root / "Other.chirho"
        other.write_bytes(b"other saved plan")
        window._open_service_plan_path(other)
        self.scope["QMessageBox"].assert_called_once_with(window)
        window._read_service_plan_in_background.assert_not_called()
        window._write_current_service_plan.assert_not_called()
        self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_removing_final_content_or_divider_detaches_and_persists(self):
        for kind in ("text", "divider"):
            with self.subTest(kind=kind):
                window = self.host()
                window.queue[0]["type"] = kind
                window._saved_plan_queue_digest = self.scope["queue_digest"](window.queue)
                window.template_edit_path = self.saved_plan
                window.remove_queue_item()
                window._write_current_service_plan.assert_not_called()
                self.assert_restart_and_open_needs_no_save(window)

    def test_opening_empty_plan_keeps_its_identity_for_save_and_restart(self):
        window = self.host(named=False)
        empty_plan = self.root / "Empty.chirho"
        empty_plan.write_bytes(b"empty plan fixture")
        window._read_service_plan_in_background.return_value = ({"queue": []}, "")
        window._open_service_plan_path(empty_plan)
        self.assertTrue(window.save_current_service_plan())
        window._write_current_service_plan.assert_called_once_with(empty_plan)
        restarted = self.host(named=False)
        restarted._load_session()
        self.assertEqual(restarted.queue, [])
        self.assertEqual(restarted.current_service_plan_path, empty_plan)
        self.assertEqual(restarted.current_service_plan_name, empty_plan.stem)
        self.assertFalse(restarted._service_plan_is_dirty())
        self.scope["QMessageBox"].assert_not_called()
        self.scope["QFileDialog"].getSaveFileName.assert_not_called()

    def test_saving_untitled_empty_plan_as_uses_selected_path(self):
        window = self.host(named=False)
        target = self.root / "Empty.chirho"
        self.scope["QFileDialog"].getSaveFileName.return_value = (str(target), "")
        self.assertTrue(window.save_current_service_plan())
        window._write_current_service_plan.assert_called_once_with(target)
        self.assertEqual(window.queue, [])

    def test_new_template_saves_empty_plan_and_retains_edit_mode(self):
        window = self.host()
        target = self.root / "New Template.chirho"
        self.scope["QFileDialog"].getSaveFileName.return_value = (str(target), "")

        def write_template(path):
            self.assertEqual(path, target)
            self.assertEqual(window.queue, [])
            self.assertEqual(window.current_service_plan_path, target)
            self.assertEqual(window.template_edit_path, target)
            return bool(path.write_bytes(b"empty template fixture"))

        window._write_current_service_plan.side_effect = write_template
        window.new_service_plan_template()
        window._write_current_service_plan.assert_called_once_with(target)
        self.assertEqual(target.read_bytes(), b"empty template fixture")
        window._restart_in_progress = True
        window._save_session()
        restarted = self.host(named=False)
        restarted._load_session()
        self.assertEqual(restarted.current_service_plan_path, target)
        self.assertEqual(restarted.template_edit_path, target)
        self.assertEqual(restarted.startup_service_plan_path, self.saved_plan)
        self.assertEqual(restarted.queue, [])
        self.assertFalse(restarted._service_plan_is_dirty())
        self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def editing_template(self, *, populated=True):
        window = self.host(named=populated)
        window.current_service_plan_path = window.template_edit_path = self.saved_plan
        window.current_service_plan_name = self.saved_plan.stem
        return window

    def prepare_template_exit(self, mode):
        window = self.editing_template()
        window.session_queue_mode = mode
        window._shutdown_in_progress = False
        window.presentation_windows = []
        return window

    def fresh_launch(self):
        window = self.host(named=False)
        window._normalize_loaded_queue_item.return_value = False
        window._read_service_plan_in_background.return_value = (
            {"queue": [{"type": "text", "reference": "Configured startup rows"}]}, "",
        )
        window._load_session()
        return window

    def assert_fresh_launch_obeys_mode(self, mode):
        window = self.fresh_launch()
        self.assertEqual(window.session_queue_mode, mode)
        self.assertEqual(window.startup_service_plan_path, self.saved_plan)
        if mode in ("plan_prompt", "plan_quiet"):
            self.assertEqual([item["reference"] for item in window.queue], ["Configured startup rows"])
            self.assertFalse(window._is_editing_template())
            self.assertIsNone(window.current_service_plan_path)
            self.assertFalse(window._service_plan_is_dirty())
            window._read_service_plan_in_background.assert_called_once_with(self.saved_plan)
        else:
            self.assert_clean_untitled(window)
            window._read_service_plan_in_background.assert_not_called()

    def test_exit_from_template_edit_in_all_start_exit_modes(self):
        for mode in SESSION_MODES:
            for decision in ("unchanged", "save", "discard", "cancel", "failed save"):
                with self.subTest(mode=mode, decision=decision):
                    window = self.prepare_template_exit(mode)
                    idle = window._reset_live_outputs_to_idle
                    idle.side_effect = lambda: window.state.set_idle(True)
                    dialog = self.scope["QMessageBox"]
                    dialog.reset_mock()
                    if decision != "unchanged":
                        window.queue[0]["reference"] = "Modified template"
                        self.make_prompt("save" if decision == "failed save" else decision)
                    self.saved_plan.write_bytes(b"original saved plan")
                    window._save_session()
                    session_before = window.session_path.read_bytes()
                    settings_before = window._settings_snapshot()
                    queue_before = copy.deepcopy(window.queue)
                    live_before = window.state.snapshot()

                    def write_template(path):
                        self.assertTrue(window._is_editing_template())
                        self.assertEqual(window.queue, queue_before)
                        idle.assert_not_called()
                        if decision == "failed save":
                            return False
                        path.write_text(window.queue[0]["reference"], encoding="utf-8")
                        return True

                    window._write_current_service_plan.side_effect = write_template
                    event = Mock()
                    window.closeEvent(event)

                    if decision == "unchanged":
                        dialog.assert_not_called()
                    else:
                        dialog.assert_called_once_with(window)
                        dialog.return_value.exec.assert_called_once()
                    if decision in ("save", "failed save"):
                        window._write_current_service_plan.assert_called_once_with(self.saved_plan)
                    else:
                        window._write_current_service_plan.assert_not_called()
                    expected_file = b"Modified template" if decision == "save" else b"original saved plan"
                    self.assertEqual(self.saved_plan.read_bytes(), expected_file)

                    if decision in ("cancel", "failed save"):
                        event.ignore.assert_called_once()
                        window.server.stop.assert_not_called()
                        self.assertFalse(window._shutdown_in_progress)
                        self.assertEqual(window._settings_snapshot(), settings_before)
                        self.assertEqual(window.queue, queue_before)
                        self.assertTrue(window._service_plan_is_dirty())
                        self.assertEqual(window.session_path.read_bytes(), session_before)
                        self.assertEqual(window.state.snapshot()["revision"], live_before["revision"])
                        self.assertEqual(window.state.snapshot()["reference"], live_before["reference"])
                        self.assertFalse(window.state.is_idle())
                        idle.assert_not_called()
                    else:
                        event.ignore.assert_not_called()
                        window.server.stop.assert_called_once()
                        self.assertTrue(window._shutdown_in_progress)
                        idle.assert_called_once()
                        self.assertTrue(window.state.is_idle())
                        self.assert_clean_untitled(window)
                        persisted = json.loads(window.session_path.read_bytes())
                        self.assertEqual(persisted["queue"], [])
                        self.assertIsNone(persisted["settings"]["template_edit_plan"])
                        self.assert_fresh_launch_obeys_mode(mode)

    def test_intentional_restart_keeps_dirty_template_for_one_launch(self):
        window = self.prepare_template_exit("plan_quiet")
        window.queue[0]["reference"] = "Resume template edit"
        self.assertTrue(window._confirm_service_plan_change(context="restart"))
        window._restart_in_progress = True
        window.closeEvent(Mock())
        self.scope["QMessageBox"].assert_not_called()
        self.assertTrue(window._is_editing_template())
        window._reset_live_outputs_to_idle.assert_not_called()

        restarted = self.fresh_launch()
        self.assertEqual(restarted.queue, window.queue)
        self.assertEqual(restarted.template_edit_path, self.saved_plan)
        self.assertTrue(restarted._service_plan_is_dirty())
        self.assertFalse(json.loads(window.session_path.read_bytes())["resume_session_once"])
        restarted._read_service_plan_in_background.assert_not_called()
        self.assertEqual(list(self.root.glob("session-template-recovery-*.json")), [])

    def test_fresh_launch_backs_up_and_detaches_older_template_sessions(self):
        for mode in SESSION_MODES:
            with self.subTest(mode=mode):
                window = self.prepare_template_exit(mode)
                window.queue[0]["reference"] = "Recoverable template edits"
                window._save_session()
                original = window.session_path.read_bytes()
                existing_backups = set(self.root.glob("session-template-recovery-*.json"))
                restarted = self.fresh_launch()
                self.assertEqual(restarted.queue, window.queue)
                self.assertFalse(restarted._is_editing_template())
                self.assertIsNone(restarted.current_service_plan_path)
                self.assertEqual(restarted.current_service_plan_name, "Untitled Service Plan")
                self.assertTrue(restarted._service_plan_is_dirty())
                self.assertEqual(restarted.session_queue_mode, mode)
                self.assertEqual(restarted.startup_service_plan_path, self.saved_plan)
                restarted._read_service_plan_in_background.assert_not_called()
                backup, = set(self.root.glob("session-template-recovery-*.json")) - existing_backups
                self.assertEqual(backup.read_bytes(), original)
                self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")
                saved = json.loads(window.session_path.read_bytes())
                self.assertIsNone(saved["settings"]["template_edit_plan"])
                self.assertIsNone(saved["settings"]["active_service_plan"])
                self.assertIsNotNone(saved["settings"]["template_session_recovery"])
                _, warn = self.scope["QTimer"].singleShot.call_args.args
                warn()
                message = self.scope["QMessageBox"].warning.call_args.args[-1]
                self.assertIn("Use Save As", message)
                self.assertIn(str(backup), message)

    def test_recovery_requires_an_exit_decision_even_in_quiet_modes(self):
        for mode in ("restore_quiet", "plan_quiet"):
            for decision in ("cancel", "discard", "save", "failed save"):
                with self.subTest(mode=mode, decision=decision):
                    legacy = self.prepare_template_exit(mode)
                    legacy.queue[0]["reference"] = "Recovered content"
                    legacy._save_session()
                    window = self.fresh_launch()
                    window._shutdown_in_progress = False
                    window.presentation_windows = []
                    queue_before = copy.deepcopy(window.queue)
                    session_before = window.session_path.read_bytes()
                    path = self.root / "Recovered.chirho"
                    self.scope["QFileDialog"].getSaveFileName.return_value = (str(path), "")
                    dialog = self.scope["QMessageBox"]
                    dialog.reset_mock()
                    self.make_prompt("save" if decision == "failed save" else decision)

                    def write_recovered(target):
                        self.assertEqual(target, path)
                        self.assertEqual(window.queue, queue_before)
                        if decision == "failed save":
                            return False
                        target.write_text(json.dumps(window.queue), encoding="utf-8")
                        # Mirror the writer's successful promotion.
                        window.current_service_plan_path = target
                        window.current_service_plan_name = target.stem
                        window._saved_plan_queue_digest = self.scope["queue_digest"](window.queue)
                        window._template_session_recovery = None
                        return True

                    window._write_current_service_plan.side_effect = write_recovered
                    event = Mock()
                    window.closeEvent(event)
                    dialog.assert_called_once_with(window)
                    dialog.return_value.exec.assert_called_once()
                    self.assertIn("choose a different file", dialog.return_value.setInformativeText.call_args.args[0])
                    self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")
                    if decision in ("cancel", "failed save"):
                        event.ignore.assert_called_once()
                        window.server.stop.assert_not_called()
                        self.assertEqual(window.session_path.read_bytes(), session_before)
                        self.assertEqual(window.queue, queue_before)
                        self.assertIsNotNone(window._template_session_recovery)
                        self.assertEqual(self.fresh_launch().queue, queue_before)
                    else:
                        window.server.stop.assert_called_once()
                        self.assertIsNone(window._template_session_recovery)
                        if decision == "save":
                            self.assertEqual(json.loads(path.read_bytes()), queue_before)
                            if mode == "restore_quiet":
                                restarted = self.fresh_launch()
                                self.assertEqual(restarted.current_service_plan_path, path)
                                self.assertEqual(restarted.queue, queue_before)
                                continue
                        self.assert_fresh_launch_obeys_mode(mode)

    def test_recovery_save_as_refuses_to_overwrite_the_original_template(self):
        legacy = self.prepare_template_exit("plan_quiet")
        original = self.root / "Edited.chirho"
        original.write_bytes(b"original edited template file")
        legacy.template_edit_path = legacy.current_service_plan_path = original
        legacy._save_session()
        window = self.fresh_launch()
        self.scope["QFileDialog"].getSaveFileName.return_value = (str(original.with_suffix("")), "")
        self.assertFalse(window.save_service_plan_as())
        self.scope["QMessageBox"].warning.assert_called_once()
        window._write_current_service_plan.assert_not_called()
        self.assertEqual(original.read_bytes(), b"original edited template file")
        self.assertIsNotNone(window._template_session_recovery)

    def test_language_restart_keeps_pending_recovery_without_prompting(self):
        legacy = self.prepare_template_exit("plan_quiet")
        legacy._save_session()
        window = self.fresh_launch()
        window._shutdown_in_progress = False
        window.presentation_windows = []
        self.assertTrue(window._confirm_service_plan_change(context="restart"))
        window._restart_in_progress = True
        window.closeEvent(Mock())
        restarted = self.fresh_launch()
        self.scope["QMessageBox"].assert_not_called()
        self.assertEqual(restarted.queue, window.queue)
        self.assertIsNone(restarted.current_service_plan_path)
        self.assertFalse(restarted._is_editing_template())
        self.assertIsNotNone(restarted._template_session_recovery)
        self.assertFalse(json.loads(window.session_path.read_bytes())["resume_session_once"])

    def test_recovered_queue_retains_workspace_resources_during_cleanup(self):
        from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError
        from chi_rho_studio.workspace_storage import audit_workspace_storage, apply_workspace_cleanup_plan

        names = {
            "_detached_media_from_session_payload", "_validated_detached_media_records",
            "_detached_media_dependency_reasons", "_reconcile_detached_media",
            "_migrate_queue_media_item", "_normalize_loaded_queue_item",
        }
        source = ROOT / "chi_rho_studio/main_window.py"
        methods = [node for node in ast.walk(ast.parse(source.read_bytes()))
                   if isinstance(node, ast.FunctionDef) and node.name in names]
        scope = dict(self.scope, MediaLibraryError=MediaLibraryError)
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(source), "exec"), scope)

        for mode in ("empty_prompt", "plan_prompt", "plan_quiet"):
            with self.subTest(mode=mode):
                workspace = self.root / mode
                library = MediaLibrary(workspace / "media")
                video = self.root / "clip.mp4"
                video.write_bytes(b"recovered video")
                video_record = library.import_file(video, kind="video")
                scene_dir = self.root / "scene"
                scene_dir.mkdir(exist_ok=True)
                scene = scene_dir / "index.html"
                scene.write_text("<p>Recovered scene</p>", encoding="utf-8")
                scene_record = library.import_html(scene)
                video_id, scene_id = video_record["id"], scene_record["id"]
                for media_id in (video_id, scene_id):
                    self.assertTrue(library.remove_logical_item(media_id, delete_files=False))
                    self.assertIsNone(library.get(media_id))
                managed_video = library.items_root / video_id / Path(video_record["source"]["path"]).name
                managed_scene = library.items_root / scene_id
                scene_asset = library.root / "html-scene-assets" / scene_id / "saved-image.png"
                scene_asset.parent.mkdir(parents=True)
                scene_asset.write_bytes(b"recovered scene asset")
                orphan = library.items_root / "unrelated"
                orphan.mkdir()
                (orphan / "old.png").write_bytes(b"eligible for cleanup")
                unused_asset = scene_asset.parent.parent / "unrelated" / "old.png"
                unused_asset.parent.mkdir()
                unused_asset.write_bytes(b"eligible HTML asset")

                legacy = self.prepare_template_exit(mode)
                legacy.session_path = workspace / "session.json"
                legacy.queue = [{
                    "type": "media", "media_id": record["id"], "media_kind": record["kind"],
                    "media_url": library.source_url(record), "source_snapshot": record["source"],
                } for record in (video_record, scene_record)]
                legacy._detached_media = {video_id: {"records": {video_id: video_record}}}
                legacy._save_session()

                window = self.host(named=False)
                window.session_path = legacy.session_path
                window.media_library = library
                window.scene_styles = {}
                window._pending_internal_output_item = None
                for name in names - {"_reconcile_detached_media"}:
                    setattr(window, name, MethodType(scope[name], window))
                window._load_session()
                self.assertEqual([row["media_id"] for row in window.queue], [video_id, scene_id])
                self.assertEqual(scope["_reconcile_detached_media"](window), set())
                runtime = {
                    "queue_items": window.queue, "live_output_snapshot": window.state.snapshot(),
                    "pending_output_item": None, "runtime_state_complete": True,
                }
                plan = audit_workspace_storage(workspace, **runtime).cleanup_plan
                self.assertTrue(plan.classification_complete)
                self.assertEqual({entry.path for entry in plan.media_roots}, {"media/items/unrelated"})
                self.assertEqual({entry.path for entry in plan.html_assets},
                                 {"media/html-scene-assets/unrelated/old.png"})
                self.assertTrue(apply_workspace_cleanup_plan(workspace, plan, **runtime))
                self.assertFalse(orphan.exists())
                self.assertFalse(unused_asset.exists())
                self.assertEqual(managed_video.read_bytes(), b"recovered video")
                self.assertEqual((managed_scene / "index.html").read_text(encoding="utf-8"),
                                 "<p>Recovered scene</p>")
                self.assertEqual(scene_asset.read_bytes(), b"recovered scene asset")

    def test_failed_legacy_backup_recovers_queue_as_untitled(self):
        window = self.prepare_template_exit("plan_quiet")
        window.queue[0]["reference"] = "Keep these edits"
        window._save_session()
        with patch.object(tempfile, "NamedTemporaryFile", side_effect=OSError):
            restarted = self.fresh_launch()
        self.assertEqual(restarted.queue, window.queue)
        self.assertIsNone(restarted.current_service_plan_path)
        self.assertFalse(restarted._is_editing_template())
        self.assertTrue(restarted._service_plan_is_dirty())
        restarted._read_service_plan_in_background.assert_not_called()
        _, warn = self.scope["QTimer"].singleShot.call_args.args
        warn()
        self.scope["QMessageBox"].warning.assert_called_once()
        self.assertIn("Use Save As", self.scope["QMessageBox"].warning.call_args.args[-1])

    def test_close_defers_session_save_and_teardown_while_downloads_are_active(self):
        window = self.prepare_template_exit("restore_quiet")
        window.template_edit_path = None
        window.session_queue_mode = "restore_prompt"
        window.queue[0]["reference"] = "Modified queue"
        self.make_prompt("save")
        event = Mock()
        cancel_workers = self.scope["cancel_download_workers"]
        cancel_workers.return_value = False
        prompt = self.scope["QMessageBox"].return_value

        def save(_path):
            cancel_workers.assert_not_called()
            return True

        window._write_current_service_plan.side_effect = save
        window.closeEvent(event)
        event.ignore.assert_called_once()
        self.assertFalse(window._shutdown_in_progress)
        self.assertFalse(window.session_path.exists())
        window.server.stop.assert_not_called()
        prompt.exec.assert_called_once()
        window.setEnabled.assert_called_once_with(False)
        window.closeEvent(Mock())
        prompt.exec.assert_called_once()

        _, retry = self.scope["QTimer"].singleShot.call_args.args
        retry()
        prompt.exec.assert_called_once()
        window.server.stop.assert_not_called()
        self.scope["cancel_download_workers"].return_value = True
        window.close.side_effect = lambda: window.closeEvent(Mock())
        retry()
        self.assertTrue(window._shutdown_in_progress)
        self.assertTrue(window.session_path.exists())
        window.server.stop.assert_called_once()
        prompt.exec.assert_called_once()
        window._write_current_service_plan.assert_called_once_with(self.saved_plan)
        window.setEnabled.assert_has_calls([call(False), call(True)])

    def test_cancel_or_failed_save_does_not_request_download_cancellation(self):
        for choice in ("cancel", "save"):
            with self.subTest(choice=choice):
                window = self.prepare_template_exit("restore_prompt")
                window.queue[0]["reference"] = "Keep editing"
                window._write_current_service_plan.return_value = False
                self.make_prompt(choice)
                cancel_workers = self.scope["cancel_download_workers"]
                cancel_workers.return_value = False
                event = Mock()

                window.closeEvent(event)

                event.ignore.assert_called_once()
                cancel_workers.assert_not_called()
                self.scope["QTimer"].singleShot.assert_not_called()
                self.assertEqual(window.template_edit_path, self.saved_plan)
                self.assertEqual(window.queue[0]["reference"], "Keep editing")
                window.server.stop.assert_not_called()
                if choice == "save":
                    window._write_current_service_plan.assert_called_once_with(self.saved_plan)

    def test_intentional_restart_waits_after_the_restart_policy_has_run(self):
        window = self.prepare_template_exit("plan_quiet")
        window.queue[0]["reference"] = "Preserve the edit on restart"
        application = self.scope["QApplication"].instance.return_value = Mock()
        cancel_workers = self.scope["cancel_download_workers"]
        cancel_workers.return_value = False
        confirm = Mock(wraps=window._confirm_service_plan_change)
        window._confirm_service_plan_change = confirm

        def close():
            window.closeEvent(Mock())
            return window._shutdown_in_progress

        window.close.side_effect = close
        window._restart_application()
        confirm.assert_called_once_with(context="restart")
        cancel_workers.assert_called_once()
        self.scope["QMessageBox"].assert_not_called()
        application.exit.assert_not_called()
        self.assertFalse(window._restart_in_progress)
        self.assertFalse(window.session_path.exists())

        cancel_workers.return_value = True
        _, retry = self.scope["QTimer"].singleShot.call_args.args
        retry()

        confirm.assert_called_once_with(context="restart")
        self.scope["QMessageBox"].assert_not_called()
        application.setProperty.assert_called_once_with("chiRhoRestartRequested", True)
        application.exit.assert_called_once_with(0)
        self.assertEqual(window.template_edit_path, self.saved_plan)
        payload = json.loads(window.session_path.read_bytes())
        self.assertTrue(payload["resume_session_once"])
        self.assertEqual(payload["queue"][0]["reference"], "Preserve the edit on restart")

    def test_workspace_change_waits_only_after_confirmation(self):
        window = self.prepare_template_exit("restore_prompt")
        target = self.root / "new-workspace"
        window._confirm_service_plan_change = Mock(return_value=False)
        cancel_workers = self.scope["cancel_download_workers"]
        cancel_workers.return_value = False

        window._change_workspace("use", target)
        cancel_workers.assert_not_called()
        window._apply_workspace_change.assert_not_called()

        window._confirm_service_plan_change.reset_mock()
        window._confirm_service_plan_change.return_value = True
        window._change_workspace("use", target)
        window._confirm_service_plan_change.assert_called_once_with()
        cancel_workers.assert_called_once_with()
        window._apply_workspace_change.assert_not_called()

        cancel_workers.return_value = True
        _, retry = self.scope["QTimer"].singleShot.call_args.args
        retry()
        window._confirm_service_plan_change.assert_called_once_with()
        window._apply_workspace_change.assert_called_once_with("use", target)

    def test_ordinary_and_guest_exit_still_use_existing_confirmation(self):
        for guest in (False, True):
            with self.subTest(guest=guest):
                window = self.prepare_template_exit("restore_quiet")
                if guest:
                    window.guest_service_plan_path = self.root / "Guest.chirho"
                else:
                    window.template_edit_path = None
                window._confirm_service_plan_change = Mock(return_value=False)
                event = Mock()
                window.closeEvent(event)
                window._confirm_service_plan_change.assert_called_once_with(context="exit")
                event.ignore.assert_called_once()
                window.server.stop.assert_not_called()

    def assert_closed_template(self, window):
        self.assert_clean_untitled(window)
        self.assertEqual(window.startup_service_plan_path, self.saved_plan)
        window._reset_live_outputs_to_idle.assert_called_once()
        window._refresh_front_scene_image_controls_for_queue_selection.assert_called_once_with(
            use_defaults=True,
        )
        restarted = self.host()
        restarted.startup_service_plan_path = None
        restarted._load_session()
        self.assert_clean_untitled(restarted)
        self.assertEqual(restarted.startup_service_plan_path, self.saved_plan)

    def test_unchanged_populated_or_empty_template_closes_without_prompt(self):
        for populated in (True, False):
            with self.subTest(populated=populated):
                window = self.editing_template(populated=populated)
                window._save_session()
                window.close_service_plan_template()
                self.scope["QMessageBox"].assert_not_called()
                window._write_current_service_plan.assert_not_called()
                self.assert_closed_template(window)
                self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_close_template_save_writes_edits_before_clearing(self):
        window = self.editing_template()
        window.queue[0]["reference"] = "Edited template"
        edited_queue = copy.deepcopy(window.queue)

        def write_template(path):
            self.assertEqual(window.template_edit_path, path)
            window._reset_live_outputs_to_idle.assert_not_called()
            self.assertEqual(window.queue, edited_queue)
            path.write_text(json.dumps(window.queue), encoding="utf-8")
            return True

        window._write_current_service_plan.side_effect = write_template
        self.make_prompt("save")
        window.close_service_plan_template()
        self.scope["QMessageBox"].assert_called_once_with(window)
        self.scope["QMessageBox"].return_value.exec.assert_called_once()
        window._write_current_service_plan.assert_called_once_with(self.saved_plan)
        self.assertEqual(json.loads(self.saved_plan.read_text(encoding="utf-8")), edited_queue)
        self.assert_closed_template(window)

    def test_close_template_discard_closes_without_writing_template(self):
        window = self.editing_template()
        window.queue[0]["reference"] = "Discarded edit"
        self.make_prompt("discard")
        window.close_service_plan_template()
        self.scope["QMessageBox"].assert_called_once_with(window)
        self.scope["QMessageBox"].return_value.exec.assert_called_once()
        window._write_current_service_plan.assert_not_called()
        self.assert_closed_template(window)
        self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")

    def test_close_template_cancel_or_failed_save_preserves_editing_session(self):
        for choice in ("cancel", "save"):
            with self.subTest(choice=choice):
                window = self.editing_template()
                window.queue[0]["reference"] = "Unsaved edit"
                window.state.show({
                    "type": "announcement", "media_kind": "video", "video_url": "/playing.mp4",
                })
                window._front_scene_image_selections = {"hymn": {"card": "card_image:working"}}
                window._save_session()
                settings = window._settings_snapshot()
                queue = copy.deepcopy(window.queue)
                visuals = copy.deepcopy(window._front_scene_image_selections)
                session_bytes = window.session_path.read_bytes()
                live = window.state.snapshot()
                window._write_current_service_plan.return_value = False
                dialog = self.scope["QMessageBox"]
                dialog.reset_mock()
                self.make_prompt(choice)

                window.close_service_plan_template()

                dialog.assert_called_once_with(window)
                dialog.return_value.exec.assert_called_once()
                if choice == "save":
                    window._write_current_service_plan.assert_called_once_with(self.saved_plan)
                else:
                    window._write_current_service_plan.assert_not_called()
                self.assertTrue(window._is_editing_template())
                self.assertTrue(window._service_plan_is_dirty())
                self.assertEqual(window._settings_snapshot(), settings)
                self.assertEqual(window.queue, queue)
                self.assertEqual(window._front_scene_image_selections, visuals)
                self.assertEqual(window.current_queue_index, 0)
                self.assertEqual(window.queue_list.currentRow(), 0)
                self.assertEqual(window.session_path.read_bytes(), session_bytes)
                self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")
                after = window.state.snapshot()
                for key in ("revision", "content_revision", "idle", "video_url",
                            "announcement_playback_state"):
                    self.assertEqual(after[key], live[key])
                window._reset_live_outputs_to_idle.assert_not_called()
                window._cancel_quick_recall_for_manual_queue_take.assert_not_called()
                window._cancel_all_queue_thumbnail_jobs.assert_not_called()

    def test_close_template_is_inert_outside_host_template_edit_mode(self):
        for guest in (False, True):
            with self.subTest(guest=guest):
                window = self.host()
                if guest:
                    # Even a stale edit path must not trigger Guest Close.
                    window.guest_service_plan_path = self.root / "Guest.chirho"
                    window.template_edit_path = self.saved_plan
                window.queue[0]["reference"] = "Unsaved edit"
                settings = window._settings_snapshot()
                queue = copy.deepcopy(window.queue)
                guest_path = window.guest_service_plan_path

                window.close_service_plan_template()

                self.scope["QMessageBox"].assert_not_called()
                self.assertEqual(window.queue, queue)
                self.assertEqual(window._settings_snapshot(), settings)
                self.assertEqual(window.guest_service_plan_path, guest_path)
                self.assertFalse(window.session_path.exists())
                window._write_current_service_plan.assert_not_called()
                window._reset_live_outputs_to_idle.assert_not_called()

    def test_guest_clear_preserves_host_session_and_guest_ownership_until_close(self):
        self.assert_guest_empty_queue_preserves_host_and_ownership("clear_queue")

    def test_guest_final_removal_preserves_host_session_and_guest_ownership_until_close(self):
        self.assert_guest_empty_queue_preserves_host_and_ownership("remove_queue_item")

    def test_guest_close_restores_captured_parallel_source(self):
        for mode in ("parallel", "single"):
            for source in ("host", "guest"):
                for guest_mode in ("full", "scripture"):
                    with self.subTest(mode=mode, source=source, guest_mode=guest_mode):
                        self.check_guest_parallel_restore(
                            mode, "ASV", "ASV", source=source, guest_mode=guest_mode,
                            guest_primary="ASV" if source == "host" else None,
                        )

    def test_guest_close_restores_parallel_when_host_queue_has_content(self):
        self.check_guest_parallel_restore("parallel", "ASV", "ASV", populated=True)

    def test_guest_close_restores_parallel_even_if_it_is_the_default_bible(self):
        self.check_guest_parallel_restore(
            "parallel", "ASV", "ASV", host_default="ASV", guest_primary="ASV",
        )

    def test_guest_close_preserves_no_parallel_selection_in_single_mode(self):
        for host_bibles in (("KJV",), ("KJV", "ASV", "WEB")):
            with self.subTest(host_bibles=host_bibles):
                self.check_guest_parallel_restore(
                    "single", "", "", source="guest", host_bibles=host_bibles,
                )

    def test_guest_close_uses_existing_parallel_fallbacks(self):
        self.check_guest_parallel_restore("parallel", "", "ASV", source="guest")
        self.check_guest_parallel_restore(
            "parallel", "", "", source="guest", host_bibles=("KJV",), restored_mode="single",
        )

    def check_guest_parallel_restore(
        self, mode, captured, expected, *, source="host", host_bibles=("KJV", "ASV", "WEB"),
        guest_mode="full", guest_primary=None, populated=False, restored_mode=None,
        host_default="KJV",
    ):
        window = self.host(named=populated)
        self.scope["Qt"] = SimpleNamespace(ItemDataRole=SimpleNamespace(ToolTipRole=1))
        for name in BIBLE_SELECTOR_METHODS:
            method = self.scope[name]
            setattr(window, name, method.__func__ if isinstance(method, staticmethod) else MethodType(method, window))

        # Real independent translation IDs and persistent session bytes.
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            window.db = BibleDatabase(Path(folder) / "host.sqlite")
            guest_bibles = BibleDatabase(Path(folder) / "guest.sqlite")
            for database, abbreviations in ((window.db, host_bibles), (guest_bibles, ("GUEST",))):
                with closing(database.connect()) as db, db:
                    db.executemany(
                        "INSERT INTO translations (abbreviation, name, language) VALUES (?, ?, 'English')",
                        [(abbr, abbr) for abbr in abbreviations],
                    )

            window.guest_bible_db = window.guest_media_library = window.guest_session_root = None
            window.default_bible, window.parallel_translation = host_default, captured
            window.display_mode, window.parallel_layout = mode, "stacked"
            window.original_text_enabled = False
            window.translation_combo = BibleSelector()
            window.parallel_translation_combo = BibleSelector()
            window.parallel_layout_combo = BibleSelector(("stacked", "side_by_side"))
            window.display_mode_combo = BibleSelector(("single", "parallel", "original"))
            window._load_translations(window.default_bible)
            if captured and captured == host_default:
                window._set_combo_data(window.translation_combo, ("host", window.db.translation_id("KJV")))
                window._set_combo_data(window.parallel_translation_combo, ("host", window.db.translation_id(captured)))
                window._parallel_selection_changed()
            # An empty configuration must be represented by no selected item.
            if not captured:
                window.parallel_translation_combo.setCurrentIndex(-1)
                window._parallel_selection_changed()
                window.display_mode = mode

            snapshot, restore = window._settings_snapshot, window._set_settings
            fields = ("parallel_translation", "display_mode", "parallel_layout")
            window._settings_snapshot = lambda: {
                **snapshot(), **{key: getattr(window, key) for key in fields},
            }

            def apply_settings(settings):
                restore(settings)
                for key in fields:
                    setattr(window, key, settings[key])

            window._set_settings = apply_settings
            window._capture_host_session_for_guest()
            before = window.session_path.read_bytes()
            self.assertEqual(json.loads(before)["settings"]["parallel_translation"], captured)
            self.assertEqual(json.loads(before)["settings"]["display_mode"], mode)
            host_queue = copy.deepcopy(window.queue)
            window.guest_service_plan_path = self.root / "Guest.chirho"
            window.guest_open_mode = guest_mode
            window.guest_bible_db = guest_bibles
            window.queue = [{"type": "text", "reference": "Guest"}]
            window._load_translations(window.default_bible)
            if guest_primary:
                window._set_combo_data(window.translation_combo, ("host", window.db.translation_id(guest_primary)))
            guest_key = ("guest", guest_bibles.translation_id("GUEST"))
            selected = ("host", window.db.translation_id("WEB")) if source == "host" else guest_key
            self.assertTrue(window._set_combo_data(window.parallel_translation_combo, selected))
            window._parallel_selection_changed()
            self.assertEqual(window._current_parallel_key(), selected)
            self.assertEqual(window.session_path.read_bytes(), before)

            window._service_plan_is_dirty = Mock(return_value=False)
            self.assertTrue(window._confirm_guest_plan_close())
            self.assertFalse(window._is_guest_plan())
            self.assertEqual(window.queue, host_queue)
            self.assertNotIn(guest_key, window.parallel_translation_combo.items)
            restored_key = ("host", window.db.translation_id(expected)) if expected else None
            self.assertEqual(window._current_parallel_key(), restored_key)
            self.assertEqual(window._parallel_bible_key, restored_key)
            self.assertEqual(window.parallel_translation, expected)
            if expected:
                self.assertNotEqual(window._current_bible_key(), restored_key)
            self.assertEqual(window.display_mode, restored_mode or mode)
            saved = json.loads(window.session_path.read_bytes())["settings"]
            self.assertEqual(saved["parallel_translation"], expected)
            self.assertEqual(saved["display_mode"], restored_mode or mode)

    def assert_guest_empty_queue_preserves_host_and_ownership(self, empty_queue):
        window = self.host()
        window._capture_host_session_for_guest()
        snapshot = copy.deepcopy(window._guest_host_session_snapshot)
        host_bytes = window.session_path.read_bytes()
        guest = self.root / "Guest.chirho"
        guest.write_bytes(b"original Guest plan")
        window.guest_service_plan_path = guest
        window.guest_owner_workspace_id = "another-church"
        window.guest_session_root = self.root / "guest-media"
        window.guest_session_root.mkdir()
        asset = window.guest_session_root / "guest-asset.txt"
        asset.write_text("temporary Guest resource", encoding="utf-8")
        window.current_service_plan_path = None
        window.current_service_plan_name = "Guest"
        window.queue = [{"type": "text", "reference": "Guest"}]
        window._saved_plan_queue_digest = self.scope["queue_digest"](window.queue)
        getattr(window, empty_queue)()
        self.scope["QMessageBox"].assert_not_called()
        self.assertEqual(window.queue, [])
        self.assertTrue(window._service_plan_is_dirty())
        self.assertEqual(window.guest_service_plan_path, guest)
        self.assertEqual(window.guest_session_root, asset.parent)
        self.assertEqual(window._guest_host_session_snapshot, snapshot)
        self.assertEqual(window.session_path.read_bytes(), host_bytes)
        self.assertTrue(asset.is_file())
        self.scope["QTimer"].singleShot.assert_not_called()

        guest_media_library = window.guest_media_library = Mock()
        updated = self.root / "Guest Updated.chirho"
        self.scope["QFileDialog"].getSaveFileName.return_value = (str(updated), "")
        self.make_prompt("save")
        self.assertTrue(window._confirm_guest_plan_close())
        window._write_current_service_plan.assert_called_once_with(
            updated, owner_workspace_id="another-church",
            guest_media_library=guest_media_library, promote_to_current=False,
        )
        self.assertEqual(window.queue, snapshot["queue"])
        self.assertEqual(window.current_service_plan_path, self.saved_plan)
        self.assertFalse(window._is_guest_plan())
        self.assertTrue(asset.is_file())
        window._apply_startup_output.assert_called_once()
        window._remove_guest_session_root.assert_not_called()
        self.scope["QTimer"].singleShot.assert_called_once()
        delay, cleanup = self.scope["QTimer"].singleShot.call_args.args
        self.assertGreater(delay, 0)
        cleanup()
        window._remove_guest_session_root.assert_called_once_with(asset.parent)
        self.assertEqual(guest.read_bytes(), b"original Guest plan")
        self.assertEqual(self.saved_plan.read_bytes(), b"original saved plan")


if __name__ == "__main__":
    unittest.main()
