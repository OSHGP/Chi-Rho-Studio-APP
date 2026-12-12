from __future__ import annotations

from chi_rho_studio.main_window import SettingsDialog


class FakeLibrary:
    def __init__(self, logical: dict):
        self.logical = logical

    def editable_source_for(
        self,
        _media_id: str,
    ) -> dict:
        return self.logical


class FakeSettings:
    _settings_media_search_strings = staticmethod(
        SettingsDialog._settings_media_search_strings
    )
    _settings_media_crs_html_search_text = (
        SettingsDialog._settings_media_crs_html_search_text
    )

    def __init__(
        self,
        logical: dict,
    ) -> None:
        self.library = FakeLibrary(logical)

    def _settings_media_type_key(
        self,
        _source: str,
        media: dict,
    ) -> str:
        if isinstance(
            media.get("crs_scene_manifest"),
            dict,
        ):
            return "crs_html"

        if media.get("id") == "baked-prayer":
            return "crs_html"

        return str(
            media.get("kind", "")
        ).casefold()

    def _settings_media_library_for_source(
        self,
        source: str,
    ):
        return (
            self.library
            if source == "host"
            else None
        )


logical = {
    "id": "prayer-source",
    "kind": "html",
    "title": "Prayer List",
    "crs_scene_manifest": {
        "controls": [
            {
                "id": "title",
                "type": "text",
                "default": "Prayer Requests",
            },
            {
                "type": "group",
                "label": "Introduction",
                "controls": [
                    {
                        "id": "intro",
                        "type": "markdown",
                        "default": "Please pray with us.",
                    },
                ],
            },
            {
                "id": "groups",
                "type": "repeatable",
                "min_items": 0,
                "max_items": 25,
                "controls": [
                    {
                        "id": "family",
                        "type": "text",
                        "default": "",
                    },
                    {
                        "id": "request",
                        "type": "markdown",
                        "default": "",
                    },
                ],
            },
        ],
    },
    "crs_scene_values": {
        "groups": [
            {
                "family": "Smith Family",
                "request": "Pray for Lucy's mom who is sick.",
            },
            {
                "family": "Jones Family",
                "request": "Pray for safe travel.",
            },
        ],
    },
}

settings = FakeSettings(logical)

# Direct editable CRS HTML searches effective defaults and saved values.
search_text = (
    settings._settings_media_crs_html_search_text(
        "host",
        logical,
    )
)

assert "prayer requests" in search_text
assert "please pray with us." in search_text
assert "smith family" in search_text
assert "lucy's mom" in search_text
assert "safe travel" in search_text

# A published Host Bake searches the linked editable CRS source rather
# than baked HTML output.
baked = {
    "id": "baked-prayer",
    "kind": "html",
    "title": "Prayer List",
    "original_filename": "index.html",
}

baked_search_text = (
    settings._settings_media_crs_html_search_text(
        "host",
        baked,
    )
)

assert "smith family" in baked_search_text
assert "lucy's mom" in baked_search_text

# Ordinary HTML does not gain CRS-aware content search.
plain = {
    "id": "plain-html",
    "kind": "html",
    "title": "Plain HTML",
}

assert (
    settings._settings_media_crs_html_search_text(
        "host",
        plain,
    )
    == ""
)


# Recursive collection intentionally searches human-entered string
# content through dictionaries and arrays.
collected = (
    SettingsDialog._settings_media_search_strings(
        {
            "outer": [
                {
                    "text": "Nested text",
                },
                {
                    "more": [
                        "Another value",
                    ],
                },
            ],
        }
    )
)

assert collected == [
    "Nested text",
    "Another value",
]


print(
    "Settings CRS HTML content search contract tests passed."
)
