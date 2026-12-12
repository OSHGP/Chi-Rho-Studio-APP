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


group_start = MAIN.index(
    "    def _front_scene_visual_group("
)
group_end = MAIN.index(
    "\n    def _front_scene_visual_combo_choice(",
    group_start,
)
group_block = MAIN[group_start:group_end]

assert 'package_type.endswith("_image")' in group_block
assert 'return "image"' in group_block
assert "scene_visual_is_animated(visual)" in group_block
assert 'return "animated"' in group_block
assert 'return "theme"' in group_block

assert "def _add_front_scene_visual_group_header(" in group_block
assert 'combo.addItem(f"-- {title} --")' in group_block
assert "~Qt.ItemFlag.ItemIsSelectable" in group_block
assert "~Qt.ItemFlag.ItemIsEnabled" in group_block

populate_start = MAIN.index(
    "    def _populate_front_scene_image_choice("
)
populate_end = MAIN.index(
    "\n    def _refresh_front_scene_image_controls(",
    populate_start,
)
populate = MAIN[populate_start:populate_end]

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

assert "grouped_visuals = {" in populate
assert "if not group_visuals:" in populate
assert "_add_front_scene_visual_group_header(" in populate

default_index = populate.index('"selection.use_default"')
random_index = populate.index('"__random__"')
groups_index = populate.index("group_specs = (")
assert default_index < random_index < groups_index

assert "_scene_visual_hover_preview_path(" in populate
assert "_set_scene_image_combo_preview(" in populate

assert '"held_scene_visual_choice"' in populate
assert "combo.setCurrentIndex(-1)" in populate
assert "combo.setEditText(" in populate

assert EN["selection"]["visual_group_theme"] == "Theme"
assert EN["selection"]["visual_group_animated"] == "Animated"
assert EN["selection"]["visual_group_image"] == "Image"

assert RU["selection"]["visual_group_theme"] == "Тема"
assert RU["selection"]["visual_group_animated"] == "Анимация"
assert RU["selection"]["visual_group_image"] == "Изображения"

print(
    "Front Output Visual dropdown grouping contract tests passed."
)
