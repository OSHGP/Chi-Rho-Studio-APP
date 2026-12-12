from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(
    encoding="utf-8"
)


# Video always exposes queue-owned audio controls.
# HTML exposes them only when its capability policy says it may
# produce audio.
assert (
    "html_audio_item = ("
    in source
)

assert (
    "self._html_media_uses_audio_controls("
    in source
)

assert (
    "audio_item = ("
    in source
)

assert (
    "video_item"
    in source
)

assert (
    "or html_audio_item"
    in source
)

assert (
    "self.media_audio_editor.setVisible(audio_item)"
    in source
)

assert (
    "self.media_queue_options_group.setVisible(audio_item)"
    in source
)

assert (
    'item["html_audio_allowed"]'
    in source
)


# Video-only behavior stays Video-only.
assert (
    "self.media_loop_check.setVisible(video_item)"
    in source
)

assert (
    "self.media_save_defaults_button.setVisible(video_item)"
    in source
)


# Bound queued HTML occurrences keep their audio settings.
assert (
    'in {"video", "html"}'
    in source
)


queue_settings = source.split(
    "def _media_queue_settings_changed",
    1,
)[1].split(
    "def _media_library_double_clicked",
    1,
)[0]

assert (
    'media_kind not in {"video", "html"}'
    in queue_settings
)

assert (
    'if media_kind == "video":'
    in queue_settings
)

assert (
    'updates["video_loop"]'
    in queue_settings
)


# New HTML queue occurrences receive the shared audio fields.
html_creation = source.split(
    'item["html_url"] = media_url',
    1,
)[1].split(
    "return item",
    1,
)[0]

for field in (
    "video_muted",
    "video_volume_linked",
    "video_output_volume",
    "video_presentation_volume",
):
    assert field in html_creation


print(
    "HTML queue audio controls contract tests passed."
)
