from pathlib import Path
import json
import tempfile

from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)

ROOT = Path(__file__).resolve().parents[1]
MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")
EN = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(encoding="utf-8")
)

assert '"selection.output_visuals"' in MAIN
assert '"Output Visuals"' in MAIN
assert '"__default__"' in MAIN
assert '"Use Default"' in MAIN
assert "list_scene_visuals(" in MAIN
assert "list_scene_visual_keywords(" in MAIN
assert "if len(random_visuals) >= 2:" in MAIN
assert "enabled_only=True" in MAIN

assert '"scene_card_id"' in MAIN
assert '"scene_background_id"' in MAIN
assert '"scene_card_image_id"' in MAIN
assert '"scene_background_image_id"' in MAIN
assert "_scene_style_with_queue_visual_overrides" in MAIN

base_index = MAIN.index(
    "base_style = self._scene_style_with_queue_visual_overrides("
)
details_index = MAIN.index(
    "style = _scene_style_with_background_visual_defaults(",
    base_index,
)
assert base_index < details_index
assert "base_style," in MAIN[details_index:details_index + 300]

assert 'if content_type != "announcement":' in MAIN

assert EN["selection"]["output_visuals"] == "Output Visuals"
assert EN["selection"]["use_default"] == "Use Default"

with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "output-visuals.chirho"
    queue = [{
        "type": "bible",
        "reference": "John 3:16",
        "translation": "KJV",
        "scene_image_filter": "Christmas",
        "scene_card_id": "soft_glass",
        "scene_background_image_id": "background_image.snow.one",
        "verses": [],
    }]
    save_service_plan(
        path,
        name="Output Visuals Contract",
        queue=queue,
        app_version="test",
        media_library=None,
    )
    restored = load_service_plan(
        path, media_library=None
    )["queue"][0]
    assert restored["scene_card_id"] == "soft_glass"
    assert (
        restored["scene_background_image_id"]
        == "background_image.snow.one"
    )
    assert restored["scene_image_filter"] == "Christmas"



# Output Visuals polish contract

# Compact Settings-style filter: editable text plus one hamburger.
assert "filter_entry = QLineEdit()" in MAIN
assert 'filter_button.setText("☰")' in MAIN
assert "QToolButton.ToolButtonPopupMode.InstantPopup" in MAIN
assert "filter_menu.aboutToShow.connect(" in MAIN

# Comma-separated partial keyword matches use OR semantics:
# Chri,Eas can match Christ / Christmas / Easter.
assert "def _front_scene_visuals(" in MAIN
assert 'str(keyword or "").split(",")' in MAIN
assert "token in visual_keyword" in MAIN
assert 'visual.get("keywords", [])' in MAIN

# The selected exact visual can remain displayed while filtered out of
# the popup choices.
assert "def _front_scene_visual_combo_choice(" in MAIN
assert '"held_scene_visual_choice"' in MAIN
assert "combo.setCurrentIndex(-1)" in MAIN
assert "combo.setEditText(" in MAIN
assert "held_title" in MAIN
assert "card_combo.lineEdit().setReadOnly(True)" in MAIN
assert "background_combo.lineEdit().setReadOnly(" in MAIN

# Card support depends on content semantics, not parent QWidget visibility.
capture_start = MAIN.index(
    "def _capture_front_scene_image_selection("
)
capture_end = MAIN.index(
    "def _queue_image_filter_can_show_assignments(",
    capture_start,
)
capture_block = MAIN[capture_start:capture_end]
assert 'if content_type != "announcement"' in capture_block
assert 'controls["card"].isVisible()' not in capture_block

# Queue restore keeps its saved filter even if that filter excludes the
# persisted exact assignment.
refresh_start = MAIN.index(
    "def _refresh_front_scene_image_controls("
)
refresh_end = MAIN.index(
    "def _front_scene_image_filter_changed(",
    refresh_start,
)
refresh_block = MAIN[refresh_start:refresh_end]
assert "_queue_scene_visual_choice(" in refresh_block
assert "_queue_image_filter_can_show_assignments(" not in refresh_block

# Transparent Blank owns no Output Visuals occurrence fields.
apply_start = MAIN.index(
    "def _apply_front_scene_image_selection("
)
apply_end = MAIN.index(
    "\n    def ",
    apply_start + 10,
)
apply_block = MAIN[apply_start:apply_end]
assert '"transparent_blank"' in apply_block
assert 'item.pop(field, None)' in apply_block
assert '"scene_image_filter"' in apply_block
assert "_front_scene_visual_combo_choice(" in apply_block

# Update Selected / Update & Take still show Random's resolved occurrence.
replace_start = MAIN.index(
    "def _replace_selected_queue_item("
)
replace_block = MAIN[
    replace_start:replace_start + 7000
]
assert (
    "self._refresh_front_scene_image_controls("
    in replace_block
)
assert "queue_item=item" in replace_block

print("Output Visuals contract tests passed.")
