"""Exercise queue handlers and the real Idle reset with real OutputState, without Qt."""
import ast
import importlib
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("_crs_remove_live_video")
package.__path__ = [str(ROOT / "chi_rho_studio")]
sys.modules[package.__name__] = package
OutputState = importlib.import_module(package.__name__ + ".state").OutputState
tree = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
methods = {}
names = {
    "remove_queue_item", "clear_queue", "_clear_queue_contents", "_detach_empty_host_service_plan",
    "close_service_plan_template", "_is_editing_template",
    "_reset_live_outputs_to_idle", "_queue_selection_changed", "_trace_queue_preview_event",
    "_queue_thumbnail_directory", "_delete_active_queue_thumbnails",
}
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name in names:
        namespace = {
            "delete_occurrence_thumbnail": lambda _root, item: deletion(item),
            "delete_queue_thumbnails": lambda _root, queue: deletion(list(queue)),
            "queue_digest": lambda queue: "empty-digest",
            "Path": Path,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(ROOT / "chi_rho_studio/main_window.py"), "exec"), namespace)
        methods[node.name] = namespace[node.name]

active_window = None
def deletion(item):
    active_window.deletions.append(active_window.state.snapshot())


class QueueList:
    def __init__(self, row): self.row = row; self.blocked = False; self.window = None
    def currentRow(self): return self.row
    def blockSignals(self, blocked):
        previous = self.blocked; self.blocked = blocked; return previous
    def takeItem(self, row):
        # Model Qt's implicit neighbour selection when deleting its current row.
        self.row = max(0, row - 1) if self.window.queue else -1
        if not self.blocked: self.window._queue_selection_changed(self.row)
    def setCurrentRow(self, row):
        self.row = row
        if not self.blocked: self.window._queue_selection_changed(row)
    def clear(self): self.row = -1


class Window:
    remove_queue_item = methods["remove_queue_item"]
    clear_queue = methods["clear_queue"]
    _clear_queue_contents = methods["_clear_queue_contents"]
    close_service_plan_template = methods["close_service_plan_template"]
    _is_editing_template = methods["_is_editing_template"]
    _detach_empty_host_service_plan = methods["_detach_empty_host_service_plan"]
    _queue_selection_changed = methods["_queue_selection_changed"]
    _trace_queue_preview_event = methods["_trace_queue_preview_event"]
    _queue_thumbnail_directory = methods["_queue_thumbnail_directory"]
    _delete_active_queue_thumbnails = methods["_delete_active_queue_thumbnails"]

    def __init__(self, queue, live, selected):
        global active_window
        active_window = self
        self.queue = list(queue)
        self.current_queue_index = live
        self.queue_list = QueueList(selected)
        self.queue_list.window = self
        self._loading_session = False
        self.editor_loads = []
        self._media_queue_editor_row = selected
        self._media_queue_editor_media_id = "test-selected-media"
        self.state = OutputState()
        if live >= 0: self.state.show(self.queue[live])
        self.reset_count = 0
        self.deletions = []
        self.guest_session_root = None
        self._guest_bulk_thumbnail_ids = set()
        self.obs_scenes = []
        self.defaults = []
        self.saved = False
        self.workspace = types.SimpleNamespace(paths=types.SimpleNamespace(thumbnails=Path("unused-test-thumbnails")))
        self.default_bible = "TEST"
        self.parallel_layout = "stacked"
        self.idle_title = "Idle"
        self.idle_subtitle = ""
        self.idle_layout = "centered_logo"
        self.idle_image_fit = "contain"
        self.idle_show_title = False
        self.idle_show_subtitle = False
        self.obs_idle_scene = "Test Idle"
        self.i18n = types.SimpleNamespace(tr=lambda _key, fallback: fallback)

    def _reset_live_outputs_to_idle(self):
        self.reset_count += 1
        methods["_reset_live_outputs_to_idle"](self)

    def _switch_obs_scene(self, scene): self.obs_scenes.append(scene)
    def _refresh_front_scene_image_controls(self, scene, **kwargs): self.defaults.append(scene)
    def _refresh_front_scene_image_controls_for_queue_selection(self, **kwargs): pass
    def _is_guest_plan(self): return False
    def _confirm_clear_queue(self): return True
    def _confirm_service_plan_change(self): return True
    def _refresh_service_plan_template_actions(self): pass
    def _save_session(self): self.saved = True
    def _effective_idle_logo_url(self): return ""
    def _cancel_quick_recall_for_manual_queue_take(self): pass
    def _refresh_queue_remove_reminder(self): pass
    def _refresh_queue_divider_editor(self, row): pass
    def _sync_shared_queue_actions(self, row): pass
    def _refresh_local_html_preload(self, row=None): pass
    def _load_queue_item_into_editor(self, item): self.editor_loads.append(item)
    def _clear_quick_output_toggle(self): pass
    def _cancel_queue_thumbnail_job(self, item): pass
    def _cancel_all_queue_thumbnail_jobs(self): pass
    def _refresh_queue_labels(self, *args, **kwargs): pass
    def _reconcile_detached_media(self): pass
    def _apply_output_settings(self): pass
    def _set_output_content_pending(self, value): pass
    def _set_blank_button(self, value): pass
    def _set_transparent_button(self, value): pass
    def _set_idle_button(self, value): pass
    def _update_scroll_controls(self): pass
    def _playable_queue_index(self, index, direction): return index


def video(number):
    return {"type": "announcement", "media_kind": "video", "video_url": f"/test-{number}.mp4"}


class QueueVideoRemovalTests(unittest.TestCase):
    def assert_idle(self, window):
        snapshot = window.state.snapshot()
        self.assertTrue(snapshot["idle"])
        self.assertEqual(snapshot["video_url"], "")
        self.assertEqual(snapshot["announcement_playback_state"], "stopped")
        self.assertFalse(snapshot["announcement_resume_after_idle"])
        self.assertEqual(window.current_queue_index, -1)
        self.assertEqual(window.reset_count, 1)
        self.assertEqual(window.obs_scenes, ["Test Idle"])
        self.assertTrue(window.saved)
        for at_deletion in window.deletions:
            self.assertTrue(at_deletion["idle"])
            self.assertEqual(at_deletion["video_url"], "")

    def test_remove_live_video_in_each_transport_state_keeps_other_videos_queued(self):
        for mode in ("playing", "paused", "stopped", "ended"):
            with self.subTest(mode=mode):
                window = Window([video(1), video(2)], 0, 0)
                with window.state._lock:
                    window.state._set_announcement_playback_locked(mode, 2)
                window.remove_queue_item()
                self.assertEqual(window.queue, [video(2)])
                self.assert_idle(window)

    def test_remove_last_video_resets_only_once(self):
        window = Window([video(1)], 0, 0)
        window.remove_queue_item()
        self.assertEqual(window.queue, [])
        self.assertIn("announcement", window.defaults)
        self.assert_idle(window)

    def test_clear_video_only_queue_retires_live_output_before_deletion(self):
        window = Window([video(1), video(2), video(3)], 1, 0)
        window.clear_queue()
        self.assertEqual(window.queue, [])
        self.assert_idle(window)

    def test_close_template_retires_live_video_before_deletion(self):
        window = Window([video(1)], 0, 0)
        window.template_edit_path = window.current_service_plan_path = Path("Template.chirho")
        window.close_service_plan_template()
        self.assertEqual(window.queue, [])
        self.assertIsNone(window.template_edit_path)
        self.assertIsNone(window.current_service_plan_path)
        self.assert_idle(window)

    def test_remove_another_row_preserves_live_video_and_adjusts_index(self):
        window = Window([video(1), video(2), video(3)], 1, 0)
        window.remove_queue_item()
        self.assertEqual(window.queue, [video(2), video(3)])
        self.assertEqual(window.current_queue_index, 0)
        self.assertEqual(window.reset_count, 0)
        snapshot = window.state.snapshot()
        self.assertEqual(snapshot["video_url"], "/test-2.mp4")
        self.assertEqual(snapshot["announcement_playback_state"], "playing")

    def test_remove_adjacent_next_video_does_not_implicitly_reload_live_editor(self):
        window = Window([video(1), video(2), video(3)], 0, 1)
        before = window.state.snapshot()
        window.remove_queue_item()
        after = window.state.snapshot()
        self.assertEqual(window.editor_loads, [])
        self.assertEqual(window.queue_list.currentRow(), -1)
        self.assertEqual(window._media_queue_editor_row, -1)
        self.assertEqual(window._media_queue_editor_media_id, "")
        self.assertFalse(window.queue_list.blocked)
        self.assertEqual(window.current_queue_index, 0)
        for field in ("revision", "content_revision", "announcement_playback_revision",
                      "announcement_playback_updated_at", "video_url"):
            self.assertEqual(after[field], before[field])
        # An explicit operator selection still loads the correct remaining row.
        window.queue_list.setCurrentRow(1)
        self.assertEqual(window.editor_loads, [video(3)])

    def test_remove_final_next_video_preserves_live_output_without_editor_reload(self):
        window = Window([video(1), video(2)], 0, 1)
        window.remove_queue_item()
        self.assertEqual(window.queue, [video(1)])
        self.assertEqual(window.reset_count, 0)
        self.assertEqual(window.editor_loads, [])
        self.assertEqual(window.state.snapshot()["announcement_playback_state"], "playing")

    def test_no_selection_does_not_retire_video(self):
        window = Window([video(1)], 0, -1)
        window.remove_queue_item()
        self.assertEqual(window.reset_count, 0)
        self.assertEqual(len(window.queue), 1)

    def test_clear_non_video_queue_keeps_existing_idle_reset(self):
        window = Window([{"type": "bible", "verses": [{"text": "test"}]}], 0, 0)
        window.clear_queue()
        self.assertTrue(window.state.is_idle())
        self.assertEqual(window.reset_count, 1)
        self.assertEqual(window.queue, [])


if __name__ == "__main__": unittest.main()
