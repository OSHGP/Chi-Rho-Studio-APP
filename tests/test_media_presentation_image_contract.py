from pathlib import Path
import tempfile

from chi_rho_studio.scene_styles import normalize_presentation_appearance
from chi_rho_studio.service_plans import load_service_plan, save_service_plan

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
STATE = (ROOT / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")
RENDERER = (ROOT / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")

# Presentation keeps its existing Follow Scene Style / Fixed modes. Fixed may
# choose Image, but only an exact asset: no Filter/Random system is added to the
# Presentation editor.
pres_start = MAIN.index("class PresentationAppearanceEditor")
pres_end = MAIN.index("class HymnEditorDialog", pres_start)
pres = MAIN[pres_start:pres_end]
assert '"__image__"' in pres
assert 'self.card_image_combo = QComboBox()' in pres
assert 'self.background_image_combo = QComboBox()' in pres
assert '_populate_exact_image_combo' in pres
assert '"__random__"' not in pres
assert 'image_filter' not in pres

appearance = normalize_presentation_appearance({
    "card_mode": "fixed",
    "card_source": "image",
    "card_image_id": "card_image.fixed.one",
    "background_mode": "fixed",
    "background_source": "image",
    "background_image_id": "background_image.fixed.one",
})
assert appearance["card_mode"] == "fixed"
assert appearance["card_source"] == "image"
assert appearance["card_image_id"] == "card_image.fixed.one"
assert appearance["background_mode"] == "fixed"
assert appearance["background_source"] == "image"
assert appearance["background_image_id"] == "background_image.fixed.one"

# Runtime/CEF state has Presentation-only fixed image URLs. Follow Scene Style
# remains untouched because the renderer substitutes these only in fixed mode.
for token in (
    '"presentation_card_source"',
    '"presentation_card_image_url"',
    '"presentation_background_source"',
    '"presentation_background_image_url"',
):
    assert token in STATE
assert 'state.presentation_card_source || "component"' in RENDERER
assert 'state.presentation_card_image_url || ""' in RENDERER
assert 'state.presentation_background_source || "component"' in RENDERER
assert 'state.presentation_background_image_url || ""' in RENDERER

# Media gets the same operator keyword-pool assignment model, but only for its
# Background Image. Its internal Scene Style key remains "announcement".
assert 'layout.addWidget(self._front_scene_image_group("announcement"))' in MAIN
assert 'for content_type in ("bible", "hymn", "announcement")' in MAIN
assert 'item, "announcement", insertion_index=insert_at' in MAIN
assert 'item, "announcement", insertion_index=len(self.queue)' in MAIN
assert '"announcement", queue_item=item' in MAIN
assert 'content_type != "announcement"' in MAIN  # hides Card Image on Media

# A Media occurrence's resolved Background Image survives a Service Plan exactly
# like Bible/Hymn queue-owned assignments.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "media-images.chirho"
    queue = [{
        "type": "media",
        "media_kind": "image",
        "reference": "Announcements",
        "scene_image_filter": "Christmas",
        "scene_background_image_id": "background_image.snow.one",
        "verses": [],
    }]
    save_service_plan(
        path,
        name="Media Image Assignment Test",
        queue=queue,
        app_version="test",
        media_library=None,
    )
    loaded = load_service_plan(path, media_library=None)
    restored = loaded["queue"][0]
    assert restored["scene_image_filter"] == "Christmas"
    assert restored["scene_background_image_id"] == "background_image.snow.one"

print("Media/Presentation image contract tests passed.")
