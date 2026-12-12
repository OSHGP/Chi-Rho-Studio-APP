"""Exercise one-shot queue thumbnail repaint recovery using offscreen Qt."""

from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QProcess
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from chi_rho_studio.cef_custom_html import (
    HEADER,
    MAGIC,
    VERSION,
    CefQueueThumbnailRenderer,
)


class PreviewChannel:
    ready = -1

    def create_settings_preview_channel(self):
        return "fixture"

    def set_settings_preview_state(self, _token, _state):
        return True

    def settings_preview_ready_revision(self, _token):
        return self.ready

    def close_settings_preview_channel(self, _token):
        pass


def solid(color):
    image = QImage(64, 36, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(color))
    return image


class QueueThumbnailRepaintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.channel = PreviewChannel()
        self.renderer = CefQueueThumbnailRenderer(
            application_root=self.root, workspace_root=self.root,
            server_url="http://127.0.0.1:8765/output", output_server=self.channel,
        )
        self.addCleanup(self.renderer.shutdown)
        self.renderer._ready_timer.stop()
        self.session = self.renderer.session
        self.session.poll_timer.stop()
        self.session._prepare_framebuffer()
        self.enterContext(patch.object(self.session, "show_url", return_value=True))
        self.enterContext(patch.object(self.session.process, "state", return_value=QProcess.ProcessState.Running))
        self.enterContext(patch.object(self.renderer, "_start_video_capture"))
        self.commands = self.enterContext(patch.object(self.session, "send_command"))
        self.session._handle_private_stdout_line("[CEF OSR] QUEUE_THUMBNAIL_REPAINT 1")

    def enqueue(self, occurrence, video="A"):
        destination = self.root / f"{occurrence}.png"
        self.renderer.enqueue(occurrence, {
            "content_type": "announcement",
            "media_kind": "video" if video else "html",
            "video_url": f"/{video}.mp4" if video else "",
            "video_fit": "stretch",
        }, destination)
        return destination

    def paint(self, sequence):
        # Reuse identical canvas bytes for all revisions. Only the shared
        # buffer's completed sequence identifies a newly delivered paint.
        path = self.session.frame_path
        header = HEADER.pack(MAGIC, VERSION, 64, 36, 64 * 4, 1, sequence, 0, bytes(24))
        if path.exists():
            with path.open("r+b") as producer:
                producer.write(header)
        else:
            path.write_bytes(header + b"\x2a\x23\x20\xff" * (64 * 36))
        self.session._poll_frame()

    def begin(self, *, color="#a51224", ready_offset=0):
        r = self.renderer
        r._start_next()
        job = r._active
        if color is not None:
            r._video_capture_ready(solid(color))
        self.channel.ready = job["revision"] + ready_offset
        r._poll_ready()
        if "ready_seen_at" in job:
            job["ready_seen_at"] -= 0.30
        return job

    def requested(self):
        return [entry.args[0] for entry in self.commands.call_args_list
                if entry.args[0].startswith("queue-thumbnail-repaint ")]

    def fence(self, request, sequence):
        self.session._handle_private_stdout_line(f"[CEF OSR] QUEUE_REPAINT_FENCE {request} {sequence}")

    def expire(self, job):
        job["started_at"] = time.monotonic() - 8.1
        self.renderer._poll_ready()

    def test_a_b_a_writes_current_video_after_a_new_identical_canvas(self):
        r = self.renderer
        first = self.enqueue("first")
        second = self.enqueue("second", "B")
        third = self.enqueue("third")
        self.begin()
        self.paint(2)
        r._poll_ready()
        self.assertTrue(first.is_file())
        self.assertEqual(self.requested(), [])

        self.begin(color="#2266aa")
        r._poll_ready()
        r._poll_ready()
        self.assertEqual(self.requested(), ["queue-thumbnail-repaint 1"])
        self.fence(1, 2)
        self.paint(2)  # Repeated buffer sequence.
        self.paint(3)  # Incomplete frame.
        r._poll_ready()
        self.assertFalse(second.exists())
        self.paint(4)
        r._poll_ready()
        self.assertEqual(QImage(str(second)).pixelColor(160, 90), QColor("#2266aa"))

        self.begin()
        r._poll_ready()
        self.paint(6)  # Paint arrives before the pipe acknowledgement.
        r._poll_ready()
        self.assertFalse(third.exists())
        self.fence(2, 4)
        r._poll_ready()
        self.assertEqual(self.requested(), ["queue-thumbnail-repaint 1", "queue-thumbnail-repaint 2"])
        self.assertEqual(first.read_bytes(), third.read_bytes())
        self.assertNotEqual(second.read_bytes(), first.read_bytes())

    def test_requires_exact_readiness_native_pixels_and_settling(self):
        r = self.renderer
        self.enqueue("video")
        job = self.begin(color=None, ready_offset=-1)
        r._poll_ready()
        self.assertNotIn("ready_seen_at", job)
        self.channel.ready = job["revision"]
        r._poll_ready()
        r._poll_ready()
        self.assertEqual(self.requested(), [])
        job["ready_seen_at"] -= 0.30
        r._poll_ready()
        self.assertEqual(self.requested(), [])
        r._video_capture_ready(solid("#a51224"))
        self.channel.ready += 1
        r._poll_ready()
        self.assertEqual(self.requested(), [])
        self.channel.ready = job["revision"]
        r._poll_ready()
        self.assertEqual(self.requested(), ["queue-thumbnail-repaint 1"])

    def test_cancelled_and_replaced_jobs_reject_delayed_acknowledgements(self):
        r = self.renderer
        self.enqueue("same")
        self.begin()
        r._poll_ready()
        r.cancel("same")

        destination = self.enqueue("same")
        old_job = self.begin()
        r._poll_ready()
        self.fence(1, 0)
        self.assertNotIn("repaint_fence", old_job)

        self.enqueue("same", "B")  # Retire the active version without explicit Cancel.
        self.fence(2, 0)
        self.assertNotIn("repaint_fence", old_job)
        r._poll_ready()
        self.assertIsNone(r._active)
        current = self.begin(color="#2266aa")
        r._poll_ready()
        self.fence(2, 0)
        self.assertNotIn("repaint_fence", current)
        self.fence(3, 0)
        self.paint(2)
        r._poll_ready()
        self.assertEqual(QImage(str(destination)).pixelColor(160, 90), QColor("#2266aa"))

    def test_parking_and_restart_reject_outstanding_requests(self):
        r = self.renderer
        for lifecycle in ("park", "restart"):
            with self.subTest(lifecycle=lifecycle):
                path = self.enqueue(lifecycle)
                job = self.begin()
                r._poll_ready()
                generation, request = job["repaint_request"]
                if lifecycle == "park":
                    self.session.park()
                    self.session._parked = False
                    self.session._suppress_frames = False
                else:
                    self.session._process_finished(0, QProcess.ExitStatus.NormalExit)
                    self.session._prepare_framebuffer()
                    self.assertIsNone(self.session.queue_thumbnail_repaint_generation)
                    self.session._handle_private_stdout_line("[CEF OSR] QUEUE_THUMBNAIL_REPAINT 1")
                r._receive_repaint_fence((generation, request, 0))
                self.paint(2)
                r._poll_ready()
                self.assertNotIn("repaint_fence", job)
                self.assertTrue(job["repaint_invalidated"])
                self.assertFalse(path.exists())
                self.expire(job)
                self.assertIsNone(r._active)
        self.assertEqual(self.requested(), ["queue-thumbnail-repaint 1", "queue-thumbnail-repaint 2"])

    def test_older_helper_keeps_the_normal_gate_and_timeout(self):
        r = self.renderer
        self.session._queue_thumbnail_repaint_supported = False
        path = self.enqueue("working")
        self.begin()
        self.paint(2)
        r._poll_ready()
        self.assertTrue(path.is_file())

        missing = self.enqueue("missing")
        job = self.begin()
        r._poll_ready()
        self.expire(job)
        self.assertFalse(missing.exists())
        self.assertEqual(self.requested(), [])

    def test_missing_response_does_not_reuse_an_unfenced_frame_or_retry(self):
        r = self.renderer
        path = self.enqueue("video")
        job = self.begin()
        r._poll_ready()
        self.paint(2)
        r._poll_ready()
        r._poll_ready()
        self.assertFalse(path.exists())
        self.expire(job)
        self.assertFalse(path.exists())
        self.assertEqual(self.requested(), ["queue-thumbnail-repaint 1"])

    def test_acknowledgement_without_a_new_frame_times_out(self):
        r = self.renderer
        path = self.enqueue("video")
        job = self.begin()
        r._poll_ready()
        self.fence(1, 0)
        r._poll_ready()
        self.expire(job)
        self.assertFalse(path.exists())
        self.assertEqual(self.requested(), ["queue-thumbnail-repaint 1"])

    def test_restart_before_request_cannot_use_ready_from_retired_helper(self):
        r = self.renderer
        path = self.enqueue("video")
        job = self.begin()
        self.session._process_finished(0, QProcess.ExitStatus.NormalExit)
        self.session._prepare_framebuffer()
        self.session._handle_private_stdout_line("[CEF OSR] QUEUE_THUMBNAIL_REPAINT 1")
        r._poll_ready()
        self.expire(job)
        self.assertEqual(self.requested(), [])
        self.assertFalse(path.exists())

    def test_non_video_never_requests_repaint(self):
        r = self.renderer
        path = self.enqueue("html", video=None)
        self.begin(color=None)
        r._poll_ready()
        self.assertEqual(self.requested(), [])
        self.paint(2)
        r._poll_ready()
        self.assertTrue(path.is_file())
        self.assertEqual(self.requested(), [])


if __name__ == "__main__":
    unittest.main()
