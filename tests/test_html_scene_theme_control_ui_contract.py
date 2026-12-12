from __future__ import annotations

import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    PROJECT_ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


def method_body(name: str) -> str:
    marker = f"    def {name}("
    start = SOURCE.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = SOURCE.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(SOURCE)

    return SOURCE[start:end]


media_details = SOURCE.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

scene_loader = method_body("_load_scene_controls")
scene_values = method_body("_scene_control_values")
theme_options = method_body(
    "_html_scene_crs_theme_options"
)
theme_resolver = method_body(
    "_draft_theme_for_html_scene_media"
)
show_details = method_body(
    "_settings_show_media_details"
)
bake_status = method_body(
    "_settings_html_scene_bake_status"
)


# Native selector contract.
assert (
    "scene_crs_theme_options: "
    "list[tuple[str, str]] | None = None"
    in media_details
)
assert "control_type == \"theme\"" in scene_loader
assert '"media.html_themes"' in scene_loader
assert '"media.crs_themes"' in scene_loader
assert '"media.media_scene_theme"' in scene_loader
assert 'f"html:{theme_id}"' in scene_loader
assert '"crs:media"' in scene_loader
assert 'f"crs:{theme_id}"' in scene_loader
assert "item.setEnabled(False)" in scene_loader
assert "item.setSelectable(False)" in scene_loader
assert "editor.findData(" in scene_loader
assert (
    'control_type in {"choice", "theme"}'
    in scene_loader
)

# Theme values are namespaced itemData, never display labels.
assert 'control_type == "theme"' in scene_values
assert "editor.currentData()" in scene_values


# Settings owns the dynamic CRS Theme list.
assert "self._theme_profiles.items()" in theme_options
assert "self._active_theme" in theme_options
assert "self.theme_name_entry.text()" in theme_options
assert 'theme_id == "media"' in theme_options


# Per-scene Theme resolution is read-only with respect to global settings.
assert "find_html_scene_theme_control(" in theme_resolver
assert "resolve_html_scene_control_values(" in theme_resolver
assert '"crs:media"' in theme_resolver
assert 'selected.startswith("crs:")' in theme_resolver
assert "self._theme_profiles.get(theme_id)" in theme_resolver
assert "self._active_theme" in theme_resolver
assert "self._theme_from_editor(" in theme_resolver
assert "normalize_theme(current)" in theme_resolver
assert "self._theme_assignments[" not in theme_resolver
assert "self._active_theme =" not in theme_resolver


# Theme-resolution calls are checked without depending on source
# indentation. Moving the surrounding block must not break this contract.
show_details_no_ws = "".join(
    show_details.split()
)
bake_status_no_ws = "".join(
    bake_status.split()
)

# Draft Preview receives the live unsaved Theme-control selection.
assert (
    "self._draft_theme_for_html_scene_media("
    "media,"
    "scene_control_values,"
    ")"
    in show_details_no_ws
)

# Bake status resolves the persisted/current per-scene selection in
# the dedicated Settings Bake-status helper.
assert (
    "self._draft_theme_for_html_scene_media("
    "media"
    ")"
    in bake_status_no_ws
)

# Bake saves controls first, then resolves the selected Theme from source_media.
assert (
    "self._draft_theme_for_html_scene_media("
    "source_media"
    ")"
    in show_details_no_ws
)


# Media Details receives only Theme IDs/names, not ownership of Settings.
assert (
    "scene_crs_theme_options=(\n"
    "                self._html_scene_crs_theme_options()"
    in show_details
)


en = json.loads(
    (
        PROJECT_ROOT
        / "locales"
        / "en-US.json"
    ).read_text(encoding="utf-8")
)
ru = json.loads(
    (
        PROJECT_ROOT
        / "locales"
        / "ru-RU.json"
    ).read_text(encoding="utf-8")
)

for locale in (en, ru):
    media = locale["media"]
    assert media["html_themes"]
    assert media["crs_themes"]
    assert media["media_scene_theme"]


print("CRS HTML Theme control UI contract tests passed.")
