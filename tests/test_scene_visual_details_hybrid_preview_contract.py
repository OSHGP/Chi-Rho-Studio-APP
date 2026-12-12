import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def class_source(name: str) -> str:
    tree = ast.parse(SOURCE)
    node = next(
        item
        for item in tree.body
        if isinstance(item, ast.ClassDef)
        and item.name == name
    )
    lines = SOURCE.splitlines()
    return "\n".join(
        lines[node.lineno - 1 : node.end_lineno]
    )


details = class_source("ScenePackageDetailsDialog")
settings = class_source("SettingsDialog")


# Stable utility-dialog geometry with scrolling content.
assert "setFixedSize(700, 760)" in details
assert "QScrollArea" in details
assert "ScrollBarAlwaysOff" in details
assert "ScrollBarAsNeeded" in details

# Static HTML uses the portable visual-thumbnail cache.
assert "_build_cached_visual_preview" in details
assert "scene_visual_thumbnail_path(" in details

# Live CEF is restricted to animation-capable Backgrounds.
assert 'package_type == "card"' in details
assert "scene_visual_is_animated(self.component)" in details
assert "AppearancePreviewPanel(" in details

# Animation controls are gated by the canonical animation capability.
assert "animation_supported = bool(" in details
assert "if animation_supported:" in details
assert (
    "animation_supported\n"
    '            and capabilities.get("reduced_motion")'
    in details
)

# Intensity remains available separately from motion.
assert 'capabilities.get("intensity")' in details

# Animated Details preview is explicitly Background-only.
assert '"visual_preview_background_only": True' in settings

# Details follows the active/movable workspace.
assert (
    "thumbnail_root=self.workspace.paths.thumbnails"
    in settings
)

# Saved defaults refresh the cached representative frame.
assert (
    "_schedule_scene_visual_thumbnail("
    in settings
)
assert "force=True" in settings

print(
    "Scene Visual Details hybrid preview contract passed."
)
