from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def main() -> None:
    cef = read("chi_rho_studio/cef_custom_html.py")
    server = read("chi_rho_studio/server.py")
    main_window = read("chi_rho_studio/main_window.py")
    renderer = read("templates/standard_renderer/index.html")

    # One serialized CEF scene session plus one silent Qt Multimedia
    # decoder for queue Video pixels.
    assert "class CefQueueThumbnailRenderer(QObject):" in cef
    queue_class = cef.split(
        "class CefQueueThumbnailRenderer(QObject):", 1
    )[1].split(
        "class CefCustomHtmlManager(QObject):", 1
    )[0]

    assert 'session_name="queue-thumbnail"' in queue_class
    assert "fps=30" in queue_class
    assert "queue_thumbnail=1" in queue_class
    assert "settings_preview_ready_revision(" in queue_class
    assert "self._pending: list[dict] = []" in queue_class
    assert "self._active: dict | None = None" in queue_class
    assert "self._versions: dict[str, int] = {}" in queue_class
    assert "os.replace(temporary, destination)" in queue_class
    assert "self.session.park()" in queue_class
    assert "time.monotonic()" in queue_class
    assert 'job["ready_seen_at"] = time.monotonic()' in queue_class
    assert 'job["ready_frame_serial"] = self._frame_serial' in queue_class
    assert "ready_elapsed < 0.20" in queue_class
    assert "frame_after_ready" in queue_class
    assert "QThread" not in queue_class

    # Manager owns lifetime/shutdown.
    assert "self.queue_thumbnail_renderer = CefQueueThumbnailRenderer(" in cef
    assert "self.queue_thumbnail_renderer.shutdown()" in cef
    assert "def enqueue_queue_thumbnail(" in cef
    assert "def cancel_queue_thumbnail(" in cef
    assert "def cancel_all_queue_thumbnails(" in cef

    # Browser-to-server readiness is revision-specific.
    assert "settings_preview_ready_revisions" in server
    assert 'if path == "/api/settings-preview-ready":' in server
    assert "def settings_preview_ready_revision(" in server

    assert 'const queueThumbnailMode = params.get("queue_thumbnail") === "1";' in renderer
    assert "async function reportQueueThumbnailReady(state)" in renderer
    assert 'fetch("/api/settings-preview-ready"' in renderer
    assert "waitForQueueThumbnailFrame(mediaHtml)" in renderer
    assert "waitForQueueThumbnailVideo(announcementVideo)" in renderer
    assert "waitForQueueThumbnailImage(mediaImage)" in renderer

    # Queue Video uses the shared isolated Qt Multimedia decoder instead
    # of CEF video or either live Preview/Presentation player.
    assert "native_video=1" in queue_class
    assert "self._video_capture = VideoFrameCapture(self)" in queue_class
    assert "self._video_capture.frameReady.connect(" in queue_class
    assert "self._video_capture_ready" in queue_class
    assert "self._video_capture.invalidMedia.connect(" in queue_class
    assert "self._video_capture.start(" in queue_class
    assert "self._video_capture.stop()" in queue_class
    assert 'media_target_geometry(' in queue_class
    assert '"preview",' in queue_class
    assert 'state.get("video_fit", "contain")' in queue_class
    assert 'job.get("video_ready")' in queue_class
    assert (
        "body.settings-preview.native-video-output:not(.queue-thumbnail)"
        in renderer
    )

    # All six Add paths schedule generation after receiving an occurrence ID.
    assert main_window.count(
        "assign_new_occurrence_id(item)\n"
        "        self._schedule_queue_thumbnail(item)"
    ) == 6

    assert "def _enqueue_queue_thumbnail(" in main_window
    assert "def _cancel_queue_thumbnail_job(" in main_window
    assert "def _cancel_all_queue_thumbnail_jobs(" in main_window

    # Updates/removes invalidate stale in-flight renders.
    preserve_position = main_window.find(
        "\n        preserve_occurrence_id(\n"
        "            item,\n"
        "            previous_item,\n"
        "        )"
    )
    cancel_position = main_window.find(
        "\n        self._cancel_queue_thumbnail_job(\n"
        "            previous_item\n"
        "        )",
        preserve_position,
    )

    assert preserve_position >= 0
    assert cancel_position > preserve_position
    assert (
        "removed_item = self.queue.pop(row)\n"
        "        self._cancel_queue_thumbnail_job(removed_item)"
        in main_window
    )

    # Thumbnail generation must not advance or mutate shared Video playback.
    thumbnail_state = main_window.split(
        "    def _queue_thumbnail_renderer_state(", 1
    )[1].split(
        "    def _schedule_queue_thumbnail(", 1
    )[0]
    assert 'snapshot["announcement_playback_state"] = "paused"' in thumbnail_state
    assert 'snapshot["announcement_playback_position"] = 0.0' in thumbnail_state

    print("Queue thumbnail CEF renderer contract tests passed.")


if __name__ == "__main__":
    main()
