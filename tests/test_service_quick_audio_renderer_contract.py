from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT
    / "templates"
    / "standard_renderer"
    / "index.html"
).read_text(
    encoding="utf-8"
)



assert (
    "function effectiveAnnouncementVideoVolumePercent(state)"
    in source
)

assert (
    "function effectiveAnnouncementVideoMuted(state)"
    in source
)

assert (
    "state.service_quick_volume_offset"
    not in source
)

assert (
    "state.service_quick_muted"
    not in source
)


# Normal browser Video rendering must consume the shared
# Service Queue override.
assert (
    "announcementVideo.volume =" in source
)

assert (
    "effectiveAnnouncementVideoVolumePercent(state) / 100;"
    in source
)

assert (
    "announcementVideo.muted =" in source
)

assert (
    "effectiveAnnouncementVideoMuted(state);"
    in source
)


# Embedded OBS activation/deactivation must use the exact
# same central audio policy rather than overwriting Quick Mute.
assert (
    "syncAnnouncementVideoAudio(currentState);"
    in source
)


print(
    "Service Quick Audio renderer contract tests passed."
)
