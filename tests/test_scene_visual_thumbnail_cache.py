import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from chi_rho_studio.scene_visual_thumbnails import (
    VISUAL_THUMBNAIL_CACHE_VERSION,
    invalidate_visual_thumbnail_cache,
    mark_visual_thumbnail_cache_initialized,
    scene_visual_is_animated,
    scene_visual_thumbnail_job_id,
    scene_visual_thumbnail_path,
    visual_thumbnail_cache_initialized,
    visual_thumbnail_cache_root,
)


with tempfile.TemporaryDirectory() as temporary:
    thumbnails = Path(temporary) / "movable-workspace" / "thumbnails"

    root = visual_thumbnail_cache_root(thumbnails)
    assert root == (
        thumbnails
        / "visuals"
        / f"v{VISUAL_THUMBNAIL_CACHE_VERSION}"
    )

    background = scene_visual_thumbnail_path(
        thumbnails,
        "background",
        "gentle.rain",
    )
    card = scene_visual_thumbnail_path(
        thumbnails,
        "card",
        "soft glass",
    )

    assert background.parent == root / "background"
    assert card.parent == root / "card"
    assert background.suffix == ".png"
    assert card.suffix == ".png"
    assert background != card

    assert not visual_thumbnail_cache_initialized(thumbnails)
    mark_visual_thumbnail_cache_initialized(thumbnails)
    assert visual_thumbnail_cache_initialized(thumbnails)
    invalidate_visual_thumbnail_cache(thumbnails)
    assert not visual_thumbnail_cache_initialized(thumbnails)


assert scene_visual_is_animated(
    {"capabilities": {"animation": True}}
)
assert not scene_visual_is_animated(
    {"capabilities": {"animation": False}}
)
assert not scene_visual_is_animated({})
assert (
    scene_visual_thumbnail_job_id(
        "background",
        "gentle_rain",
    )
    == "visual-thumbnail:background:gentle_rain"
)


main_source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

renderer_source = (
    ROOT / "templates" / "standard_renderer" / "index.html"
).read_text(encoding="utf-8")

assert "_initialize_scene_visual_thumbnail_cache" in main_source
assert "_schedule_scene_visual_thumbnail" in main_source
assert "_remove_scene_visual_thumbnail" in main_source
assert "queue_thumbnail_renderer.thumbnailReady.connect" in main_source
assert "force=replace_existing" in main_source
assert '"visual_preview_background_only"' in main_source

assert "visual-preview-background-only" in renderer_source
assert "state.visual_preview_background_only" in renderer_source

print("Scene Visual thumbnail cache tests passed.")
