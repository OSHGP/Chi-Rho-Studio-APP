from pathlib import Path
import tempfile

from chi_rho_studio.service_plans import load_service_plan, save_service_plan

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
STYLES = (ROOT / "chi_rho_studio" / "scene_styles.py").read_text(encoding="utf-8")


# Library Settings no longer exposes image Order.
assert "CheckableTableWidget(0, 6)" in MAIN
assert 'self.translator.tr("settings.templates.order", "Order")' not in MAIN


# Appearance still supports Random/exact image defaults and a shared keyword filter.
assert '"__random__"' in MAIN
assert "self.card_image_filter_combo" in MAIN
assert "self.background_image_filter_combo" in MAIN
assert '"image_filter"' in STYLES
assert 'SCENE_IMAGE_STYLES = {"fixed", "random"}' in STYLES


# Operator visual controls retain their existing placement.
assert 'layout.addWidget(self._front_scene_image_group("bible"))' in MAIN
assert 'layout.addWidget(self._front_scene_image_group("hymn"))' in MAIN
assert (
    MAIN.index('layout.addWidget(self._front_scene_image_group("bible"))')
    < MAIN.index("passage_group = QGroupBox")
)
assert (
    MAIN.index('layout.addWidget(self._front_scene_image_group("hymn"))')
    < MAIN.index("arrangement_group = QGroupBox")
)


# Existing image occurrence fields remain supported for old Service Plans.
assert '"scene_card_image_id"' in MAIN
assert '"scene_background_image_id"' in MAIN

# Generic Output Visuals adds package occurrence fields alongside them.
assert '"scene_card_id"' in MAIN
assert '"scene_background_id"' in MAIN
assert "_queue_scene_visual_choice" in MAIN
assert "_store_scene_visual_override" in MAIN
assert "_scene_style_with_queue_visual_overrides" in MAIN


# Random still resolves once to an exact occurrence visual.
assert "random.choice(candidates)" in MAIN
assert "enabled_only=True" in MAIN


# Operator working choices remain separate from queue-owned exact assignments.
assert '"front_scene_image_selections"' in MAIN
assert (
    "self._front_scene_image_selections = "
    "self._normalize_front_scene_image_selections"
) in MAIN
assert "self._capture_front_scene_image_selection(" in MAIN
assert "save=True" in MAIN


# Selecting an existing queue item restores its occurrence visual choices.
# A filter may exclude the exact occurrence choice without replacing it:
# the current value is held in the field while the popup stays filtered.
assert "_front_scene_visual_combo_choice" in MAIN
assert "held_scene_visual_choice" in MAIN
refresh_start = MAIN.index(
    "def _refresh_front_scene_image_controls("
)
refresh_end = MAIN.index(
    "def _front_scene_image_filter_changed(",
    refresh_start,
)
refresh_block = MAIN[refresh_start:refresh_end]

assert "_queue_scene_visual_choice(" in refresh_block
assert '"card"' in refresh_block
assert '"background"' in refresh_block


# Old Service Plans preserve their image-only occurrence fields unchanged.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "images.chirho"
    queue = [{
        "type": "bible",
        "reference": "John 3:16",
        "translation": "KJV",
        "scene_image_filter": "Christmas",
        "scene_card_image_id": "card_image.christmas.one",
        "scene_background_image_id": "background_image.snow.one",
        "verses": [],
    }]
    save_service_plan(
        path,
        name="Image Assignment Test",
        queue=queue,
        app_version="test",
        media_library=None,
    )
    loaded = load_service_plan(path, media_library=None)
    restored = loaded["queue"][0]
    assert restored["scene_image_filter"] == "Christmas"
    assert restored["scene_card_image_id"] == "card_image.christmas.one"
    assert (
        restored["scene_background_image_id"]
        == "background_image.snow.one"
    )


# Settings/library refreshes preserve a selected queue occurrence.
assert "_refresh_front_scene_image_controls_for_queue_selection" in MAIN
assert "queue_item=queue_item" in MAIN
assert "self._refresh_front_scene_image_controls_for_queue_selection()" in MAIN


# Reapplying output-affecting settings and Quick Recall remain occurrence-aware.
assert "_live_queue_item_for_scene_style" in MAIN
assert "queue_item=self._live_queue_item_for_scene_style(current_type)" in MAIN
assert "_quick_recall_target_queue_index" in MAIN


print("Scene image assignment compatibility tests passed.")
