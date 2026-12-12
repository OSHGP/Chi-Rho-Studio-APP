"""Exercise deferred queue thumbnail requests through real Qt queue operations."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QEventLoop, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QListWidget, QWidget

from chi_rho_studio import cef_custom_html
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_thumbnails import media_thumbnail_path
from chi_rho_studio.queue_thumbnails import assign_new_occurrence_id, occurrence_thumbnail_path


class FrameSource(QObject):
    errorMessage = Signal(str)
    logMessage = Signal(str)
    frameReady = Signal(object)
    frameCleared = Signal()
    queueThumbnailRepaintFence = Signal(object)

    def __init__(self, *, parent, **_kwargs):
        super().__init__(parent)
        self.loads = 0
        self._generation = 1

    def set_audio_muted(self, muted):
        assert muted

    def show_url(self, _url):
        self.loads += 1
        frame = QImage(16, 9, QImage.Format.Format_RGB32)
        frame.fill(0xff336699)
        self.frameReady.emit(frame)
        return True

    def park(self):
        pass

    shutdown = park


class VideoSource(QObject):
    invalidMedia = Signal(str)
    frameReady = Signal(object)

    def stop(self):
        pass


class PreviewChannel:
    revision = 0

    def create_settings_preview_channel(self):
        return "fixture"

    def set_settings_preview_state(self, _token, state):
        self.revision = state["revision"]
        return True

    def settings_preview_ready_revision(self, _token):
        return self.revision

    def close_settings_preview_channel(self, _token):
        pass


class QueueWindow(QWidget):
    for name in (
        "_schedule_queue_thumbnail", "_enqueue_queue_thumbnail",
        "_queue_thumbnail_directory", "_delete_active_queue_thumbnails",
        "_cancel_queue_thumbnail_job", "_cancel_all_queue_thumbnail_jobs",
        "_wait_for_queue_thumbnail_jobs", "remove_queue_item",
        "_clear_queue_contents", "_replace_queue_contents",
        "_replace_selected_queue_item", "_reorder_queue_row",
        "_restore_host_session_after_guest", "_clear_guest_plan_state",
        "_retire_guest_media_thumbnails", "_guest_sessions_root",
        "_remove_guest_session_root",
    ):
        locals()[name] = getattr(MainWindow, name)

    def __init__(self, root, renderer):
        super().__init__()
        self.workspace = SimpleNamespace(paths=SimpleNamespace(thumbnails=root / "thumbnails"))
        self._pending_queue_thumbnail_submissions = {}
        self.guest_session_root = None
        self._guest_bulk_thumbnail_ids = set()
        self.queue_list = QListWidget(self)
        self.queue = []
        self.current_queue_index = -1
        self.cef_custom_html = SimpleNamespace(
            enqueue_queue_thumbnail=Mock(wraps=renderer.enqueue),
            cancel_queue_thumbnail=renderer.cancel,
            cancel_all_queue_thumbnails=renderer.cancel_all,
            queue_thumbnails_idle=renderer.is_idle,
        )
        for name in (
            "_cancel_quick_recall_for_manual_queue_take", "_detach_empty_host_service_plan",
            "_queue_selection_changed", "_refresh_local_html_preload", "_refresh_queue_labels",
            "_refresh_front_scene_image_controls", "_refresh_front_scene_image_controls_for_queue_selection",
            "_reset_live_outputs_to_idle", "_save_session", "_reconcile_detached_media",
            "_set_queue_thumbnail_busy", "_sync_shared_queue_actions",
            "_snapshot_queue_background_visual_style", "_load_queue_item_into_editor",
        ):
            setattr(self, name, Mock())
        self.i18n = SimpleNamespace(tr=lambda _key, fallback, **values: fallback.format(**values))
        self._status_bar = Mock()

    def add_row(self, reference):
        item = {"type": "text", "reference": reference}
        assign_new_occurrence_id(item)
        self.queue.append(item)
        self.queue_list.addItem(reference)
        self.queue_list.setCurrentRow(len(self.queue) - 1)
        return item

    def statusBar(self):
        return self._status_bar

    def _queue_label(self, item):
        return item["reference"]

    def _saved_queue_media_issue(self, _item):
        return ""

    def _queue_thumbnail_renderer_state(self, item):
        return {"content_type": item["type"], "reference": item["reference"]}


class DeferredQueueThumbnailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        with (
            patch.object(cef_custom_html, "CefCustomHtmlSession", FrameSource),
            patch.object(cef_custom_html, "VideoFrameCapture", VideoSource),
        ):
            self.renderer = cef_custom_html.CefQueueThumbnailRenderer(
                application_root=self.root, workspace_root=self.root,
                server_url="http://127.0.0.1/", output_server=PreviewChannel(),
            )
        self.addCleanup(self.renderer.shutdown)
        self.window = QueueWindow(self.root, self.renderer)
        self.addCleanup(self.window.close)
        self.item = self.window.add_row("Original")
        self.thumbnails = self.window.workspace.paths.thumbnails
        self.png = occurrence_thumbnail_path(self.thumbnails, self.item)
        self.submissions = self.window.cef_custom_html.enqueue_queue_thumbnail

    def wait_for_thumbnails(self):
        self.assertTrue(self.window._wait_for_queue_thumbnail_jobs(timeout_ms=1500))

    def test_remove_and_clear_reject_deferred_requests(self):
        for action in (self.window.remove_queue_item, self.window._clear_queue_contents):
            with self.subTest(action=action.__name__):
                if not self.window.queue:
                    self.item = self.window.add_row("Another")
                    self.png = occurrence_thumbnail_path(self.thumbnails, self.item)
                self.submissions.reset_mock()
                self.window._schedule_queue_thumbnail(self.item)
                action()
                self.wait_for_thumbnails()
                self.assertEqual(self.window.queue, [])
                self.submissions.assert_not_called()
                self.assertFalse(self.png.exists())

    def test_queue_replacement_rejects_old_request_with_same_id(self):
        self.window._schedule_queue_thumbnail(self.item)
        replacement = dict(self.item, reference="Replacement plan")
        self.window._replace_queue_contents([replacement])
        self.wait_for_thumbnails()
        self.submissions.assert_not_called()
        self.assertFalse(self.png.exists())

    def test_update_retains_id_and_submits_only_new_content(self):
        self.window._schedule_queue_thumbnail(self.item)
        self.window._replace_selected_queue_item({"type": "text", "reference": "Updated"})
        self.wait_for_thumbnails()
        self.submissions.assert_called_once()
        occurrence, state, destination = self.submissions.call_args.args
        self.assertEqual(occurrence, self.item["queue_occurrence_id"])
        self.assertEqual(self.window.queue[0]["queue_occurrence_id"], occurrence)
        self.assertEqual(state["reference"], "Updated")
        self.assertEqual(destination, self.png)
        self.assertFalse(QImage(str(self.png)).isNull())

    def test_reorder_preserves_pending_capture(self):
        other = self.window.add_row("Other")
        self.window._schedule_queue_thumbnail(self.item)
        self.window._reorder_queue_row(0, 2)
        self.wait_for_thumbnails()
        self.assertEqual(self.window.queue, [other, self.item])
        self.submissions.assert_called_once()
        self.assertEqual(self.submissions.call_args.args[0], self.item["queue_occurrence_id"])
        self.assertFalse(QImage(str(self.png)).isNull())

    def test_save_waits_for_requests_still_pending_submission(self):
        with patch.object(QTimer, "singleShot") as defer:
            self.window._schedule_queue_thumbnail(self.item)
        timer = QTimer(self.window)
        timer.setSingleShot(True)
        timer.timeout.connect(defer.call_args.args[-1])
        self.addCleanup(timer.stop)
        timer.start(100)  # Later than the Save barrier's first idle check.
        self.assertTrue(self.renderer.is_idle())
        self.wait_for_thumbnails()
        self.assertFalse(QImage(str(self.png)).isNull())

    def test_remove_cancels_pending_and_active_renderer_work(self):
        for active in (False, True):
            with self.subTest(active=active):
                if not self.window.queue:
                    self.item = self.window.add_row("Another")
                    self.png = occurrence_thumbnail_path(self.thumbnails, self.item)
                self.window._enqueue_queue_thumbnail(self.item)
                if active:
                    self.app.processEvents()
                    self.assertEqual(self.renderer.session.loads, 1)
                else:
                    self.assertFalse(self.renderer.is_idle())
                    self.assertEqual(self.renderer.session.loads, 0)
                self.window.remove_queue_item()
                self.wait_for_thumbnails()
                self.assertTrue(self.renderer.is_idle())
                self.assertFalse(self.png.exists())

    def test_full_service_guest_close_keeps_parked_host_thumbnails(self):
        window = self.window
        guest_root = self.root / "media" / ".guest-session" / "guest"
        guest_root.mkdir(parents=True)
        window.media_library = SimpleNamespace(root=self.root / "media")
        window.guest_session_root = guest_root
        window.guest_media_library = SimpleNamespace(root=guest_root, list_items=lambda: [])
        window.guest_service_plan_path = self.root / "guest.chirho"
        window.template_manager = Mock()
        window.server = Mock()
        window.default_bible = "WEB"
        window._session_restores_queue = lambda: True
        window._session_uses_startup_plan = lambda: False
        for name in (
            "_set_settings", "_clear_foreign_plan_review_notice", "_refresh_service_mode_indicator",
            "_load_translations", "_refresh_hymn_results", "_apply_startup_output",
            "_refresh_service_plan_template_actions", "_refresh_media_library", "_update_window_title",
        ):
            setattr(window, name, Mock())
        host_item = {"type": "text", "reference": "Host"}
        assign_new_occurrence_id(host_item)
        window._guest_host_session_snapshot = {"queue": [host_item], "settings": {}}
        host_png = occurrence_thumbnail_path(self.thumbnails, host_item)
        host_cache = media_thumbnail_path(self.thumbnails, "host", "shared")
        guest_cache = media_thumbnail_path(self.thumbnails, "guest", "shared")
        for path in (host_png, host_cache, guest_cache):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"existing cache")

        window._schedule_queue_thumbnail(self.item)
        window._restore_host_session_after_guest()
        loop = QEventLoop()
        QTimer.singleShot(1400, loop.quit)
        loop.exec()

        self.assertEqual(window.queue, [host_item])
        self.assertFalse(guest_root.exists())
        self.assertFalse(guest_cache.exists())
        self.assertEqual(host_png.read_bytes(), b"existing cache")
        self.assertEqual(host_cache.read_bytes(), b"existing cache")
        self.submissions.assert_not_called()
        self.assertFalse(self.png.exists())


if __name__ == "__main__":
    unittest.main()
