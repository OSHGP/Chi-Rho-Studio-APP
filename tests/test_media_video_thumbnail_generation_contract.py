from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


# MainWindow owns one isolated reusable decoder and one serialized
# Media Video thumbnail queue.
assert (
    "self._media_video_thumbnail_capture = "
    "VideoFrameCapture(self)"
    in main_source
)
assert (
    "self._media_video_thumbnail_pending: list[dict] = []"
    in main_source
)
assert (
    "self._media_video_thumbnail_active: dict | None = None"
    in main_source
)
assert (
    "self._media_video_thumbnail_timeout.setInterval(8000)"
    in main_source
)


schedule_start = main_source.index(
    "    def _schedule_media_video_thumbnail("
)
schedule_end = main_source.index(
    "    def _scene_visual_thumbnail_renderer_state(",
    schedule_start,
)
lifecycle = main_source[
    schedule_start:schedule_end
]

assert "media_thumbnail_job_id(" in lifecycle
assert "media_thumbnail_path(" in lifecycle
assert '"host", "guest"' in lifecycle
assert 'kind != "video"' in lifecycle
assert "QUrl.fromLocalFile(" in lifecycle
assert (
    "self._media_video_thumbnail_capture.start("
    in lifecycle
)

# Output is a fixed 16:9 PNG but the decoded Video frame itself keeps
# its aspect ratio and is centered over black instead of stretched.
assert "image.scaled(" in lifecycle
assert "320," in lifecycle
assert "180," in lifecycle
assert (
    "Qt.AspectRatioMode.KeepAspectRatio"
    in lifecycle
)
assert 'canvas.fill(QColor("#000000"))' in lifecycle
assert "os.replace(" in lifecycle

# Completion refreshes M2's existing Settings projection so the hover
# path becomes visible immediately.
assert (
    "dialog._refresh_settings_media_results()"
    in lifecycle
)

# Bad/unsupported videos cannot hold the serialized queue forever.
assert (
    "def _media_video_thumbnail_invalid("
    in lifecycle
)
assert (
    "def _media_video_thumbnail_timed_out("
    in lifecycle
)


import_start = main_source.index(
    "    def _settings_import_media("
)
import_end = main_source.index(
    "    def _settings_relink_media(",
    import_start,
)
import_method = main_source[
    import_start:import_end
]

assert 'if kind == "video":' in import_method
assert "library.source_path(" in import_method
assert (
    "parent_window._schedule_media_video_thumbnail("
    in import_method
)
assert (
    "self._settings_media_managed_source()"
    in import_method
)


close_start = main_source.index(
    "    def closeEvent(self, event) -> None:",
    main_source.index(
        "class MainWindow"
    ),
)
close_method = main_source[
    close_start:
]

assert (
    "self._cancel_all_media_video_thumbnails()"
    in close_method
)


print(
    "Media Video thumbnail generation contract tests passed."
)
