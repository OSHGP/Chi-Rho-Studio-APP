from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.state import OutputState


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


def method_source(
    name: str,
    next_name: str,
) -> str:
    start = SOURCE.index(
        f"    def {name}("
    )
    end = SOURCE.index(
        f"    def {next_name}(",
        start,
    )
    return SOURCE[start:end]


def test_cancel_has_no_reclamation_gap() -> None:
    block = method_source(
        "_cancel_pending_internal_output_change",
        "_apply_pending_internal_output_change",
    )

    assert (
        "self._reconcile_detached_media()"
        not in block
    )


def test_pending_apply_reconciles_after_callback() -> None:
    block = method_source(
        "_apply_pending_internal_output_change",
        "_schedule_internal_output_change",
    )

    apply_change = block.index(
        "apply_change()"
    )
    reconcile = block.index(
        "self._reconcile_detached_media()"
    )

    assert apply_change < reconcile


def test_scheduler_reconciles_only_after_replacement_state() -> None:
    block = method_source(
        "_schedule_internal_output_change",
        "_obs_scene_for_content_type",
    )

    cancel = block.index(
        "self._cancel_pending_internal_output_change()"
    )
    pending_store = block.index(
        "self._pending_internal_output_item = ("
    )
    delayed_reconcile = block.index(
        "self._reconcile_detached_media()",
        pending_store,
    )
    delayed_return = block.index(
        "return True",
        delayed_reconcile,
    )
    immediate_apply = block.index(
        "apply_change()",
        delayed_return,
    )
    immediate_reconcile = block.index(
        "self._reconcile_detached_media()",
        immediate_apply,
    )

    assert cancel < pending_store
    assert pending_store < delayed_reconcile
    assert delayed_reconcile < delayed_return
    assert delayed_return < immediate_apply
    assert immediate_apply < immediate_reconcile


def test_show_item_reconciles_after_state_commit() -> None:
    block = method_source(
        "_show_item_now",
        "_scene_component_urls",
    )

    render = block.index(
        "self._render_queue_item_into_state("
    )
    reconcile = block.index(
        "self._reconcile_detached_media()"
    )
    transparent_branch = block.index(
        "if self._transparent_queue_item_live:",
        reconcile,
    )

    assert render < reconcile
    assert reconcile < transparent_branch


def test_real_idle_reset_reconciles_after_state_replacement() -> None:
    block = method_source(
        "_reset_live_outputs_to_idle",
        "new_service_plan",
    )

    reset_state = block.index(
        "self.state.show(reset_item)"
    )
    reconcile = block.index(
        "self._reconcile_detached_media()"
    )

    assert reset_state < reconcile



def test_queue_replacement_reconciles_after_commit() -> None:
    replace_queue = method_source(
        "_replace_queue_contents",
        "_apply_opened_service_plan_output",
    )
    assert (
        replace_queue.index("self.queue = queue")
        < replace_queue.index(
            "self._reconcile_detached_media()"
        )
    )


class DetachedQueueTests(unittest.TestCase):
    def exercise(self, action, *, live=True, guest=False, confirm=True, pending=False):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            thumbnails = root / "thumbnails"
            thumbnails.mkdir()
            library = MediaLibrary(root / "media")
            clip = root / "clip.mp4"
            clip.write_bytes(b"managed video fixture")
            record = library.import_file(clip, "video")
            media_id = record["id"]
            asset = library.source_path(record)
            url = library.source_url(record)
            item = dict(type="media", media_kind="video", media_id=media_id,
                        media_url=url, video_url=url)
            state = OutputState()
            state.show(dict(item, type="announcement") if live else {"type": "bible"})
            self.assertTrue(library.remove_logical_item(media_id, delete_files=False))
            self.assertTrue(asset.is_file())
            snapshots = []

            class Queue(list):
                def clear(self):
                    snapshots.append(state.snapshot())
                    super().clear()

                def pop(self, index):
                    snapshots.append(state.snapshot())
                    return super().pop(index)

            window = SimpleNamespace(
                workspace=SimpleNamespace(paths=SimpleNamespace(thumbnails=thumbnails)),
                state=state, media_library=library, queue=Queue([item]),
                queue_list=Mock(currentRow=Mock(return_value=0)),
                current_queue_index=0 if live else -1,
                _is_guest_plan=lambda: False, _confirm_clear_queue=lambda: confirm,
                _detached_media={media_id: {"records": {media_id: record}}},
                session_path=root / "session.json", _loading_session=False,
                _restart_in_progress=False, _settings_snapshot=dict, _update_window_title=Mock(),
                _pending_internal_output_item=item if pending else None,
                default_bible="", parallel_layout="stacked", idle_title="Idle", idle_subtitle="",
                idle_layout=state.snapshot()["idle_layout"], idle_image_fit="contain",
                idle_show_title=True, idle_show_subtitle=False, obs_idle_scene="Idle",
                i18n=SimpleNamespace(tr=lambda key, fallback: fallback),
                _effective_idle_logo_url=lambda: "",
            )
            for name in (
                "_cancel_quick_recall_for_manual_queue_take", "_cancel_all_queue_thumbnail_jobs",
                "_refresh_queue_labels", "_refresh_front_scene_image_controls_for_queue_selection",
                "_clear_quick_output_toggle", "_set_output_content_pending", "_switch_obs_scene",
                "_set_blank_button", "_set_transparent_button", "_set_idle_button",
                "_update_scroll_controls", "_apply_output_settings", "_refresh_service_plan_template_actions",
                "_cancel_queue_thumbnail_job", "_queue_selection_changed", "_refresh_local_html_preload",
                "_refresh_front_scene_image_controls",
            ):
                setattr(window, name, Mock())
            for name in (
                "_clear_queue_contents", "_reset_live_outputs_to_idle", "_detach_empty_host_service_plan",
                "_validated_detached_media_records", "_detached_media_dependency_reasons", "_reconcile_detached_media",
                "_save_session",
            ):
                setattr(window, name, getattr(MainWindow, name).__get__(window))
            window._save_session()
            saved_host_session = window.session_path.read_bytes()
            window._is_guest_plan = lambda: guest

            getattr(MainWindow, action)(window)
            if not confirm:
                self.assertEqual(window.queue, [item])
                self.assertEqual(state.snapshot()["video_url"], url)
                self.assertEqual(snapshots, [])
            else:
                self.assertFalse(window.queue)
                self.assertTrue(state.is_idle())
                self.assertEqual(len(snapshots), 1)
                if live:
                    self.assertTrue(snapshots[0]["idle"])
                    self.assertFalse(snapshots[0]["video_url"])

            retained = guest or not confirm or pending
            with self.subTest(storage="managed file"):
                self.assertEqual(asset.is_file(), retained)
            with self.subTest(storage="ownership journal"):
                self.assertEqual(media_id in window._detached_media, retained)
                if guest or not confirm:
                    self.assertEqual(window.session_path.read_bytes(), saved_host_session)
                else:
                    session = json.loads(window.session_path.read_text(encoding="utf-8"))
                    self.assertEqual(session["queue"], [])
                    self.assertEqual(set(session["detached_media"]), {media_id} if retained else set())

    def test_clear_queue_reclaims_detached_final_live_video(self):
        self.exercise("clear_queue")

    def test_remove_reclaims_detached_final_live_video(self):
        self.exercise("remove_queue_item")

    def test_nonlive_queue_release_still_reclaims(self):
        for action in ("clear_queue", "remove_queue_item"):
            with self.subTest(action=action):
                self.exercise(action, live=False)

    def test_guest_deferral_and_pending_output_retain_media(self):
        for action in ("clear_queue", "remove_queue_item"):
            with self.subTest(action=action, dependency="guest"):
                self.exercise(action, guest=True)
            with self.subTest(action=action, dependency="pending"):
                self.exercise(action, pending=True)

    def test_canceled_clear_retains_queue_live_state_and_file(self):
        self.exercise("clear_queue", confirm=False)


def test_guest_restore_reconciles_after_loading_finishes() -> None:
    start = SOURCE.index(
        "    def _restore_host_session_after_guest("
    )
    end = SOURCE.index(
        "\n    def ",
        start + 1,
    )
    block = SOURCE[start:end]

    loading_false = block.index(
        "self._loading_session = False"
    )
    reconcile = block.index(
        "self._reconcile_detached_media()"
    )

    assert loading_false < reconcile


def test_obs_only_pending_cancellations_reconcile() -> None:
    assert SOURCE.count(
        "self._cancel_pending_internal_output_change()\n"
        "            self._reconcile_detached_media()\n"
        "            self._clear_quick_output_toggle()"
    ) == 1

    assert SOURCE.count(
        "self._cancel_pending_internal_output_change()\n"
        "        self._reconcile_detached_media()\n"
        "        self._clear_quick_output_toggle()"
    ) == 2

if __name__ == "__main__":
    test_cancel_has_no_reclamation_gap()
    test_pending_apply_reconciles_after_callback()
    test_scheduler_reconciles_only_after_replacement_state()
    test_show_item_reconciles_after_state_commit()
    test_real_idle_reset_reconciles_after_state_replacement()
    test_queue_replacement_reconciles_after_commit()
    test_guest_restore_reconciles_after_loading_finishes()
    test_obs_only_pending_cancellations_reconcile()

    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(DetachedQueueTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(
        "Detached Media reconciliation wiring contract tests passed."
    )
