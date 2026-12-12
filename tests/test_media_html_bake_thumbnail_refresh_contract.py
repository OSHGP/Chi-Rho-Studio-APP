from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

library_source = (
    ROOT
    / "chi_rho_studio"
    / "media_library.py"
).read_text(encoding="utf-8")


# CRS Bake/Re-Bake invalidates the persistent baked-HTML thumbnail
# before Settings refreshes its one-row logical projection.
bake_start = main_source.index(
    "        def bake_current("
)
bake_end = main_source.index(
    "        initial = payload_for(",
    bake_start,
)
bake_current = main_source[
    bake_start:bake_end
]

assert (
    "thumbnail_owner._remove_media_html_thumbnail("
    in bake_current
)
assert "source_key," in bake_current
assert "baked_id," in bake_current

invalidate_at = bake_current.index(
    "thumbnail_owner._remove_media_html_thumbnail("
)
refresh_at = bake_current.index(
    "self._refresh_settings_media_results("
)
assert invalidate_at < refresh_at

# The refresh itself is the regeneration trigger. Existing M3b2 lazy
# population notices that the baked HTML cache file is now absent.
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
    "parent_window._schedule_media_html_thumbnail("
    in refresh
)

# Editable CRS-aware source HTML remains ineligible for ordinary HTML
# thumbnails. The presentation-safe baked artifact is what gets drawn.
schedule_start = main_source.index(
    "    def _schedule_media_html_thumbnail("
)
schedule_end = main_source.index(
    "    def _schedule_media_video_thumbnail(",
    schedule_start,
)
scheduler = main_source[
    schedule_start:schedule_end
]
assert (
    'media.get("crs_scene_manifest")'
    in scheduler
)


# Re-Bake preserves the established baked Media ID. Only the first
# publication allocates one; later publication replaces the artifact
# owned by crs_scene_baked_media_id.
publish_start = library_source.index(
    "    def publish_html_scene_bake("
)
next_method = library_source.find(
    "\n    def ",
    publish_start + 10,
)
publish = (
    library_source[publish_start:]
    if next_method < 0
    else library_source[
        publish_start:next_method
    ]
)

assert (
    '"crs_scene_baked_media_id"'
    in publish
)
assert (
    "existing_baked = self.get(linked_baked_id)"
    in publish
)
assert "baked_id = linked_baked_id" in publish
assert (
    "copy.deepcopy(existing_baked)"
    in publish
)


print(
    "Media HTML Bake thumbnail refresh contract tests passed."
)
