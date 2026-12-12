import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def class_source(name: str) -> str:
    tree = ast.parse(source)
    node = next(
        item
        for item in tree.body
        if isinstance(item, ast.ClassDef)
        and item.name == name
    )
    lines = source.splitlines()
    return "\n".join(
        lines[node.lineno - 1 : node.end_lineno]
    )


editor = class_source("SceneStyleEditor")
presentation = class_source("PresentationAppearanceEditor")
settings = class_source("SettingsDialog")


# One image-only hover implementation is reused universally.
assert "SCENE_IMAGE_THUMBNAIL_SIZE = QSize(160, 90)" in source
assert "_SceneImageThumbnailToolTip" in source
assert "_scene_visual_hover_preview_path" in source
assert "_install_scene_table_thumbnail_tooltip" in source

# Hover path resolver is image/cache based only.
helper_start = source.index(
    "def _scene_visual_hover_preview_path"
)
helper_end = source.index(
    "\ndef _set_scene_image_combo_preview",
    helper_start,
)
helper = source[helper_start:helper_end]

assert "scene_visual_thumbnail_path(" in helper
assert 'component.get("image_path"' in helper
assert "Cef" not in helper
assert "cef_" not in helper.casefold()

# Card and Background package dropdowns both get hover support.
assert (
    "_install_scene_image_thumbnail_tooltip(\n"
    "            self.card_combo"
    in editor
)
assert (
    "_install_scene_image_thumbnail_tooltip(\n"
    "            self.background_combo"
    in editor
)

# Component and image entries in the unified Settings selector are assigned
# persistent preview paths. Keep this semantic rather than indentation-sensitive.
selector_start = editor.index(
    "    def _populate_settings_scene_visual_combo("
)
selector_end = editor.index(
    "\n    def _settings_scene_visual_state(",
    selector_start,
)
selector = editor[selector_start:selector_end]

assert "_set_scene_image_combo_preview(" in selector
assert "_scene_visual_hover_preview_path(" in selector
assert "self._thumbnail_root," in selector

# Presentation's unified Card/Background selectors use the same cache.
assert (
    "_install_scene_image_thumbnail_tooltip(self.card_combo)"
    in presentation
)
assert (
    "_install_scene_image_thumbnail_tooltip(\n"
    "            self.background_combo"
    in presentation
)
assert "_scene_visual_hover_preview_path(" in presentation
assert "self._thumbnail_root," in presentation

# Editor follows the movable workspace.
assert (
    "thumbnail_root=self.workspace.paths.thumbnails"
    in settings
)

# Library table attaches the same tooltip lazily.
assert "_install_scene_table_thumbnail_tooltip(table)" in settings

# Library HTML/CSS and image rows all use one resolver.
assert (
    "_scene_visual_hover_preview_path(\n"
    "                self.workspace.paths.thumbnails"
    in settings
)

print(
    "Scene Visual cached hover thumbnail contract passed."
)
