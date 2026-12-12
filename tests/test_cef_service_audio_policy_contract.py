from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT
    / "chi_rho_studio"
    / "cef_custom_html.py"
).read_text(
    encoding="utf-8"
)


assert "def _presentation_audio_policy(" in source
assert "def _sync_presentation_audio_policy(" in source
assert "def sync_presentation_audio_policy(" in source

policy = source.split(
    "def _presentation_audio_policy(",
    1,
)[1].split(
    "def sync_presentation_audio_policy(",
    1,
)[0]

assert '"video_output_volume"' in policy
assert '"service_quick_volume_offset"' not in policy
assert '"video_muted"' in policy
assert '"service_quick_muted"' not in policy

assert "set_audio_volume(" in source
assert "set_audio_muted(" in source

assert "_presentation_quick_muted" not in source

sync_body = source.split(
    "def sync_now(self) -> None:",
    1,
)[1].split(
    "def _custom_first_frame_ready",
    1,
)[0]

assert (
    "self._sync_presentation_audio_policy("
    in sync_body
)


print(
    "CEF Service Audio policy contract tests passed."
)
