from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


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

# Opening/refreshing Settings lazily asks for missing ordinary HTML
# thumbnails just as it already does for Video.
assert "not preview_path" in refresh
assert "not missing" in refresh
assert (
    'str(media.get("kind", "")).casefold() == "html"'
    in refresh
)
assert (
    "parent_window._schedule_media_html_thumbnail("
    in refresh
)


scheduler_start = main_source.index(
    "    def _schedule_media_html_thumbnail("
)
scheduler_end = main_source.index(
    "    def _schedule_media_video_thumbnail(",
    scheduler_start,
)
scheduler = main_source[
    scheduler_start:scheduler_end
]

# Editable CRS-aware source HTML remains excluded. Baked artifacts and
# Guest baked HTML are ordinary presentation HTML and remain eligible.
assert (
    'media.get("crs_scene_manifest")'
    in scheduler
)


remove_helper_start = main_source.index(
    "    def _remove_media_html_thumbnail("
)
remove_helper_end = main_source.index(
    "    def _media_html_thumbnail_ready(",
    remove_helper_start,
)
remove_helper = main_source[
    remove_helper_start:remove_helper_end
]

assert "media_thumbnail_job_id(" in remove_helper
assert (
    "self.cef_custom_html.cancel_queue_thumbnail("
    in remove_helper
)
assert "delete_media_thumbnail(" in remove_helper


relink_start = main_source.index(
    "    def _settings_relink_media("
)
relink_end = main_source.index(
    "    def _settings_remove_media(",
    relink_start,
)
relink = main_source[
    relink_start:relink_end
]

assert 'elif kind == "html":' in relink
assert (
    "parent_window._remove_media_html_thumbnail("
    in relink
)
assert (
    "parent_window._schedule_media_html_thumbnail("
    in relink
)

# Invalidation happens before regeneration.
assert relink.index(
    "parent_window._remove_media_html_thumbnail("
) < relink.index(
    "parent_window._schedule_media_html_thumbnail("
)


remove_start = main_source.index(
    "    def _settings_remove_media("
)
remove_end = main_source.index(
    "    def media_library_changed(",
    remove_start,
)
remove = main_source[
    remove_start:remove_end
]

logical_remove = remove.index(
    "library.remove_logical_item("
)
html_cleanup = remove.index(
    "parent_window._remove_media_html_thumbnail("
)

assert html_cleanup > logical_remove
assert 'removed_kind == "html"' in remove
assert "delete_files=not queue_protected" in remove


print(
    "Media HTML thumbnail lifecycle contract tests passed."
)
