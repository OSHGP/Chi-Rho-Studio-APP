from pathlib import Path
import json


ROOT = Path(__file__).resolve().parents[1]
MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")
EN = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(
        encoding="utf-8"
    )
)
RU = json.loads(
    (ROOT / "locales" / "ru-RU.json").read_text(
        encoding="utf-8"
    )
)

start = MAIN.index("class SceneStyleEditor(QWidget):")
end = MAIN.index(
    "\nclass PresentationAppearanceEditor(QWidget):",
    start,
)
scene = MAIN[start:end]

assert '"__image__"' not in scene
for stale in (
    "card_image_filter_combo",
    "card_image_combo",
    "background_image_filter_combo",
    "background_image_combo",
):
    assert stale not in scene

assert "list_scene_visuals(role)" in scene
assert "def _populate_settings_scene_visual_combo(" in scene
assert 'package_type.endswith("_image")' in scene
assert "scene_visual_is_animated(visual)" in scene

populate_start = scene.index(
    "    def _populate_settings_scene_visual_combo("
)
populate_end = scene.index(
    "\n    def _settings_scene_visual_state(",
    populate_start,
)
populate = scene[populate_start:populate_end]

theme_index = populate.index(
    '"selection.visual_group_theme"'
)
animated_index = populate.index(
    '"selection.visual_group_animated"'
)
image_index = populate.index(
    '"selection.visual_group_image"'
)
assert theme_index < animated_index < image_index

assert "__default__" not in populate
assert '"__random__"' in populate
assert "_add_settings_scene_visual_group_header(" in populate
assert "if not group_visuals:" in populate
assert "_scene_visual_hover_preview_path(" in populate
assert "_set_scene_image_combo_preview(" in populate

assert "~Qt.ItemFlag.ItemIsSelectable" in scene
assert "~Qt.ItemFlag.ItemIsEnabled" in scene

values_start = scene.index("    def values(self) -> dict:")
values_end = scene.index(
    "\n    def ",
    values_start + 10,
)
values = scene[values_start:values_end]
assert "_settings_scene_visual_state(" in values
for field in (
    '"background_id"',
    '"background_source"',
    '"background_image_style"',
    '"background_image_id"',
    '"card_id"',
    '"card_source"',
    '"card_image_style"',
    '"card_image_id"',
    '"image_filter"',
):
    assert field in values

for control in (
    "card_position_combo",
    "card_size_combo",
    "card_width_spin",
    "card_height_spin",
    "card_fill_edge_check",
    "content_anchor_combo",
    "text_alignment_combo",
    "font_size_spin",
    "line_spacing_spin",
    "background_intensity_slider",
):
    assert control in scene

assert EN["selection"]["visual_group_theme"] == "Theme"
assert EN["selection"]["visual_group_animated"] == "Animated"
assert EN["selection"]["visual_group_image"] == "Image"

assert RU["selection"]["visual_group_theme"] == "Тема"
assert RU["selection"]["visual_group_animated"] == "Анимация"
assert RU["selection"]["visual_group_image"] == "Изображения"

# Presentation uses the same unified visual selector model.
presentation_start = MAIN.index(
    "class PresentationAppearanceEditor(QWidget):"
)
presentation_end = MAIN.find(
    "\nclass ",
    presentation_start + 1,
)
presentation = MAIN[
    presentation_start:presentation_end
]

assert '"__image__"' not in presentation
for stale in (
    "card_image_combo",
    "card_image_label",
    "background_image_combo",
    "background_image_label",
    "_populate_exact_image_combo",
):
    assert stale not in presentation

assert "list_scene_visuals(role)" in presentation
assert "_settings_scene_visual_group(visual)" in presentation
assert "_add_settings_scene_visual_group_header(" in presentation
assert "_scene_visual_hover_preview_path(" in presentation
assert "self._thumbnail_root," in presentation
assert (
    "_install_scene_image_thumbnail_tooltip(self.card_combo)"
    in presentation
)
assert (
    "_install_scene_image_thumbnail_tooltip(\n"
    "            self.background_combo"
    in presentation
)

presentation_populate_start = presentation.index(
    "    def _populate_presentation_scene_visual_combo("
)
presentation_populate_end = presentation.index(
    "\n    def _presentation_scene_visual_state(",
    presentation_populate_start,
)
presentation_populate = presentation[
    presentation_populate_start:presentation_populate_end
]

presentation_theme = presentation_populate.index(
    '"selection.visual_group_theme"'
)
presentation_animated = presentation_populate.index(
    '"selection.visual_group_animated"'
)
presentation_image = presentation_populate.index(
    '"selection.visual_group_image"'
)
assert (
    presentation_theme
    < presentation_animated
    < presentation_image
)

# Presentation has exact fixed visual choices only.
assert "__default__" not in presentation_populate
assert "__random__" not in presentation_populate

# Follow/Fixed behavior remains intact.
assert '"follow"' in presentation
assert '"fixed"' in presentation
assert "self.card_combo.setEnabled(card_fixed)" in presentation
assert "self.background_combo.setEnabled(fixed)" in presentation

# Existing source-qualified Presentation storage stays compatible.
presentation_values_start = presentation.index(
    "    def values(self) -> dict:"
)
presentation_values = presentation[
    presentation_values_start:
]
for field in (
    '"card_id"',
    '"card_source"',
    '"card_image_id"',
    '"background_id"',
    '"background_source"',
    '"background_image_id"',
):
    assert field in presentation_values

# Presentation gets the same movable workspace thumbnail cache as Scene.
assert (
    MAIN.count(
        "thumbnail_root=self.workspace.paths.thumbnails"
    )
    >= 2
)

print(
    "Settings Scene and Presentation visual selector contract tests passed."
)
