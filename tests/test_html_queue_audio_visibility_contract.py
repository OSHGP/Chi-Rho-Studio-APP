from __future__ import annotations

from chi_rho_studio.main_window import MainWindow


class FakeMediaLibrary:
    def __init__(self, source: dict | None):
        self.source = source

    def editable_source_for(
        self,
        _item_id: str,
    ) -> dict | None:
        return self.source


ordinary_html = {
    "id": "ordinary",
    "kind": "html",
}

silent_crs_source = {
    "id": "silent-source",
    "kind": "html",
    "crs_scene_manifest": {
        "controls": [
            {
                "id": "title",
                "type": "text",
            },
            {
                "type": "group",
                "label": "Options",
                "controls": [
                    {
                        "id": "loop",
                        "type": "checkbox",
                    },
                ],
            },
        ],
    },
}

audio_crs_source = {
    "id": "audio-source",
    "kind": "html",
    "crs_scene_manifest": {
        "controls": [
            {
                "type": "group",
                "label": "Audio",
                "controls": [
                    {
                        "id": "music",
                        "type": "audio",
                    },
                ],
            },
        ],
    },
}

repeatable_audio_source = {
    "id": "repeatable-audio-source",
    "kind": "html",
    "crs_scene_manifest": {
        "controls": [
            {
                "id": "slides",
                "type": "repeatable",
                "controls": [
                    {
                        "id": "sound",
                        "type": "audio",
                    },
                ],
            },
        ],
    },
}


# Ordinary HTML has no explicit CRS audio permission.
assert not MainWindow._html_media_uses_audio_controls(
    ordinary_html,
    FakeMediaLibrary(ordinary_html),
)


# CRS HTML with a known manifest can be classified precisely.
assert not MainWindow._html_media_uses_audio_controls(
    ordinary_html,
    FakeMediaLibrary(silent_crs_source),
)

assert MainWindow._html_media_uses_audio_controls(
    ordinary_html,
    FakeMediaLibrary(audio_crs_source),
)

assert MainWindow._html_media_uses_audio_controls(
    ordinary_html,
    FakeMediaLibrary(repeatable_audio_source),
)


# Missing source linkage means no declared audio permission.
assert not MainWindow._html_media_uses_audio_controls(
    ordinary_html,
    FakeMediaLibrary(None),
)


print(
    "HTML queue audio visibility contract tests passed."
)
