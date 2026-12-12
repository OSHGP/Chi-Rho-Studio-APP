from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


assert (
    "MEDIA_THUMBNAIL_JOB_PREFIX,"
    in main_source
)

# The existing serialized CEF queue-thumbnail renderer is shared rather
# than creating another browser process just for Media HTML.
assert (
    "self.cef_custom_html.queue_thumbnail_renderer."
    "thumbnailReady.connect("
    in main_source
)
assert (
    "self._media_html_thumbnail_ready"
    in main_source
)


schedule_start = main_source.index(
    "    def _schedule_media_html_thumbnail("
)
schedule_end = main_source.index(
    "    def _schedule_media_video_thumbnail(",
    schedule_start,
)
html_thumbnail = main_source[
    schedule_start:schedule_end
]

assert 'kind != "html"' in html_thumbnail

# Editable CRS-aware source HTML is intentionally deferred until the
# Bake/Re-Bake thumbnail checkpoint.
assert (
    'media.get("crs_scene_manifest")'
    in html_thumbnail
)

# Canonical Host/Guest library paths and URLs drive the synthetic
# Media occurrence.
assert (
    "self.guest_media_library"
    in html_thumbnail
)
assert "self.media_library" in html_thumbnail
assert "media_library.source_path(" in html_thumbnail
assert "media_library.source_url(" in html_thumbnail

assert "media_thumbnail_job_id(" in html_thumbnail
assert "media_thumbnail_path(" in html_thumbnail

# Use the established Media queue shape so thumbnail rendering follows
# exactly the same state-resolution and scene-style path as real Media.
assert '"type": "media"' in html_thumbnail
assert '"media_kind": "html"' in html_thumbnail
assert '"media_url": media_url' in html_thumbnail
assert '"html_url": media_url' in html_thumbnail
assert (
    '"source_snapshot": copy.deepcopy('
    in html_thumbnail
)
assert (
    'item["_guest_media"] = True'
    in html_thumbnail
)

assert (
    "self._queue_thumbnail_renderer_state("
    in html_thumbnail
)
assert (
    "self.cef_custom_html.enqueue_queue_thumbnail("
    in html_thumbnail
)

# CEF completion is routed by the Media thumbnail namespace and merely
# refreshes M2's existing Settings hover projection.
assert (
    'f"{MEDIA_THUMBNAIL_JOB_PREFIX}:"'
    in html_thumbnail
)
assert (
    "dialog._refresh_settings_media_results()"
    in html_thumbnail
)


import_start = main_source.index(
    "    def _settings_import_media("
)
import_end = main_source.index(
    "    def _settings_relink_media(",
    import_start,
)
import_method = main_source[
    import_start:import_end
]

assert 'elif kind == "html":' in import_method
assert (
    "parent_window._schedule_media_html_thumbnail("
    in import_method
)


print(
    "Media HTML thumbnail generation contract tests passed."
)
