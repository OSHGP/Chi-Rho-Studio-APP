from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


assert "from .media_thumbnails import (" in main_source
assert "media_thumbnail_path," in main_source

media_page_start = main_source.index(
    "    def _media_library_page("
)
media_page_end = main_source.index(
    "    @staticmethod\n"
    "    def _settings_media_source_role",
    media_page_start,
)
media_page = main_source[
    media_page_start:media_page_end
]

assert (
    "_install_scene_table_thumbnail_tooltip("
    in media_page
)
assert "self.settings_media_table" in media_page


helper_start = main_source.index(
    "    def _settings_media_hover_preview_path("
)
helper_end = main_source.index(
    "    def _settings_media_managed_source(",
    helper_start,
)
helper = main_source[
    helper_start:helper_end
]

# Imported Images preview their actual managed source.
assert 'if kind == "image":' in helper
assert "library.source_path(media)" in helper

# Video/HTML consume only an already-generated cache entry.
assert (
    'if kind not in {"video", "html"}:'
    in helper
)
assert "media_thumbnail_path(" in helper
assert "self.workspace.paths.thumbnails" in helper
assert "source," in helper
assert "media_id," in helper
assert "path.is_file()" in helper

# Missing Media must not expose a stale hover preview.
assert 'media.get("missing")' in helper


refresh_start = main_source.index(
    "    def _refresh_settings_media_results("
)
refresh_end = main_source.index(
    "    def _refresh_function_button_media_targets(",
    refresh_start,
)
refresh = main_source[
    refresh_start:refresh_end
]

assert (
    "self._settings_media_hover_preview_path("
    in refresh
)
assert (
    "SCENE_IMAGE_PREVIEW_ROLE,"
    in refresh
)
assert (
    "name_item.setData("
    in refresh
)


print(
    "Media hover thumbnail contract tests passed."
)
