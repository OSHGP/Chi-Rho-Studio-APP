"""Scalar playback/geometry state needed by the audience process.

CEF already renders text, themes and assets from the normal output server. Do
not serialize Bible/Hymn text or complete scene definitions again at 50 Hz.
"""

PRESENTATION_FIELDS = frozenset({
    "content_type", "content_revision", "media_kind", "idle", "transparent_blank",
    "video_url", "html_url", "media_url", "video_mode", "video_fit", "video_loop",
    "video_output_volume", "video_muted", "presentation_card_size", "presentation_matte",
    "announcement_duration", "announcement_playback_position",
    "announcement_playback_revision", "announcement_playback_state",
    "announcement_playback_updated_at", "background_animate", "background_source",
    "card_size", "card_width", "card_position",
})


def project_presentation_state(snapshot):
    return {key: value for key, value in snapshot.items() if key in PRESENTATION_FIELDS}
