from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


start = main_source.index(
    "    def _refresh_settings_media_results("
)
end = main_source.index(
    "    def _refresh_function_button_media_targets(",
    start,
)
refresh = main_source[start:end]


# Settings remains the lazy trigger: no startup migration or marker is
# needed merely to populate existing Video thumbnails.
assert (
    "self._settings_media_hover_preview_path("
    in refresh
)

assert "not preview_path" in refresh
assert "not missing" in refresh
assert (
    'str(media.get("kind", "")).casefold() == "video"'
    in refresh
)

# Resolve the canonical Host/Guest Media source rather than using the
# original import path or assuming Host ownership.
assert (
    "self._settings_media_library_for_source("
    in refresh
)
assert "library.source_path(" in refresh

assert (
    "parent_window._schedule_media_video_thumbnail("
    in refresh
)
assert (
    "source,"
    in refresh
)

# The existing M2 hover lookup remains a lookup only; scheduling is
# performed by the Settings projection, not mouse-hover handling.
hover_start = main_source.index(
    "    def _settings_media_hover_preview_path("
)
hover_end = main_source.index(
    "    def _settings_media_managed_source(",
    hover_start,
)
hover = main_source[
    hover_start:hover_end
]

assert (
    "_schedule_media_video_thumbnail"
    not in hover
)


print(
    "Media Video thumbnail population contract tests passed."
)
