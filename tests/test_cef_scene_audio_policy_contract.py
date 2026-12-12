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

# Preview remains permanently silent.
assert (
    "self.preview_scene_session.set_audio_muted("
    in source
)

# Standard Presentation CEF sessions consume both parts
# of the live policy.
assert (
    "self.presentation_scene_session.set_audio_volume("
    in source
)

assert (
    "self.presentation_scene_session.set_audio_muted("
    in source
)

assert "scene_session.set_audio_volume(" in source
assert "scene_session.set_audio_muted(" in source

# Imported/Custom HTML shares the same effective policy.
assert "self.session.set_audio_volume(" in source
assert "self.session.set_audio_muted(" in source

# No second manager-owned Quick Mute value remains.
assert "_presentation_quick_muted" not in source


print(
    "CEF standard-scene audio policy contract tests passed."
)
