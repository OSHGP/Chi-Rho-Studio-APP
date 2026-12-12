import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pathlib import Path

from chi_rho_studio.state import OutputState


ROOT = Path(__file__).resolve().parents[1]

main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

state_source = (
    ROOT
    / "chi_rho_studio"
    / "state.py"
).read_text(encoding="utf-8")

cef_source = (
    ROOT
    / "chi_rho_studio"
    / "cef_custom_html.py"
).read_text(encoding="utf-8")

renderer_source = (
    ROOT
    / "templates"
    / "standard_renderer"
    / "index.html"
).read_text(encoding="utf-8")


# Queue/state explicitly carry HTML audio permission.
assert "html_audio_allowed" in main_source
assert '"html_audio_allowed"' in state_source


# Presentation CEF enforces permission at browser level.
cef_policy = cef_source.split(
    "def _sync_presentation_audio_policy(",
    1,
)[1].split(
    "def _video_state(",
    1,
)[0]

assert '"html_audio_allowed"' in cef_policy
assert "not html_audio_allowed" in cef_policy
assert "self.session.set_audio_muted(" in cef_policy


# OBS executes its hidden audio document only when allowed and active.
# The audio-only document is managed by syncOutputHtmlAudio(), independently
# of the visual HTML mirror and Settings preview.
renderer_block = renderer_source.split(
    "function syncOutputHtmlAudio(state) {", 1
)[1].split("function renderAnnouncementVideo(state)", 1)[0]
assert "if (!externalOutputHtml) return;" in renderer_block
assert "state.html_audio_allowed === true" in renderer_block
assert "&& embeddedRendererActive" in renderer_block
assert "&& !state.idle" in renderer_block
assert "&& !state.transparent_blank" in renderer_block
assert 'mediaHtml.src = "about:blank";' in renderer_block
# Optional diagnostics parameters do not change permission gating.
assert 'mediaHtml.src = `${audioSource}?r=${state.content_revision}' in renderer_block
assert '"/obs-html-audio/"' in renderer_block


# Permitted HTML carries its saved destination audio settings.
state = OutputState()

state.show(
    {
        "type": "announcement",
        "media_kind": "html",
        "media_url": "/user-assets/audio/index.html",
        "html_url": "/user-assets/audio/index.html",
        "html_audio_allowed": True,
        "video_muted": False,
        "video_output_volume": 35,
    }
)

snapshot = state.snapshot()

assert snapshot["html_audio_allowed"] is True
assert snapshot["video_muted"] is False
assert snapshot["video_output_volume"] == 35


# HTML without permission cannot smuggle audio settings into live state.
state.show(
    {
        "type": "announcement",
        "media_kind": "html",
        "media_url": "/user-assets/silent/index.html",
        "html_url": "/user-assets/silent/index.html",
        "html_audio_allowed": False,
        "video_output_volume": 12,
    }
)

snapshot = state.snapshot()

assert snapshot["html_audio_allowed"] is False
assert snapshot["video_muted"] is False
assert snapshot["video_output_volume"] == 100


print(
    "HTML audio permission contract tests passed."
)
