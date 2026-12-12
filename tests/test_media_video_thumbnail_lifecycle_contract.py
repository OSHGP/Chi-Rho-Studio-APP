from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


assert "delete_media_thumbnail," in main_source


cancel_start = main_source.index(
    "    def _cancel_media_video_thumbnail("
)
cancel_end = main_source.index(
    "    def _cancel_all_media_video_thumbnails(",
    cancel_start,
)
cancel_method = main_source[
    cancel_start:cancel_end
]

assert "media_thumbnail_job_id(" in cancel_method
assert (
    "self._media_video_thumbnail_pending = ["
    in cancel_method
)
assert (
    "self._media_video_thumbnail_timeout.stop()"
    in cancel_method
)
assert (
    "self._media_video_thumbnail_capture.stop()"
    in cancel_method
)
assert (
    "self._media_video_thumbnail_active = None"
    in cancel_method
)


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

assert 'if kind == "video":' in relink
assert (
    "parent_window._cancel_media_video_thumbnail("
    in relink
)
assert "delete_media_thumbnail(" in relink
assert "library.source_path(" in relink
assert (
    "parent_window._schedule_media_video_thumbnail("
    in relink
)
assert "force=True" in relink

# Stable logical Media ID is reused across the relink.
assert 'media.get("id", "")' in relink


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

# Cache cleanup only follows a successful logical-library removal.
logical_remove = remove.index(
    "library.remove_logical_item("
)
cache_delete = remove.index(
    "delete_media_thumbnail("
)
assert cache_delete > logical_remove

assert "delete_files=not queue_protected" in remove
assert (
    'media.get("kind", "")'
    in remove
)
assert (
    'removed_kind = str('
    in remove
)
assert (
    'removed_kind == "video"'
    in remove
)
assert (
    "parent_window._cancel_media_video_thumbnail("
    in remove
)
assert "delete_media_thumbnail(" in remove
assert (
    "self._settings_media_managed_source()"
    in remove
)


print(
    "Media Video thumbnail lifecycle contract tests passed."
)
