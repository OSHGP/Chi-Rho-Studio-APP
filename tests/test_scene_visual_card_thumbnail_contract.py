import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

main = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

helper = (
    ROOT
    / "chi_rho_studio"
    / "scene_visual_thumbnails.py"
).read_text(encoding="utf-8")

renderer = (
    ROOT
    / "templates"
    / "standard_renderer"
    / "index.html"
).read_text(encoding="utf-8")


assert "VISUAL_THUMBNAIL_CACHE_VERSION = 3" in helper

assert '"visual_preview_card_only": (' in main
assert 'package_type == "card"' in main

# Library Card screenshots use deterministic full-frame geometry.
assert '"card_position": "center"' in main
assert '"card_size": "custom"' in main
assert '"card_width": 100' in main
assert '"card_height": 100' in main
assert '"card_fill_edge": False' in main

assert "visual-preview-card-only" in renderer
assert "state.visual_preview_card_only" in renderer

# Card design remains intact; only content/footer layers are hidden.
card_rule_start = renderer.index(
    "#stage.visual-preview-card-only .text-viewport"
)
card_rule_end = renderer.index(
    "}",
    card_rule_start,
)
card_rule = renderer[
    card_rule_start : card_rule_end + 1
]

assert ".text-viewport" in card_rule
assert ".reference-bar" in card_rule
assert ".image-text-scrim" in card_rule
assert ".content-window" not in card_rule
assert ".text-frame" not in card_rule
assert "#cardDecorationHost" not in card_rule


tree = ast.parse(main)
details = next(
    node
    for node in tree.body
    if isinstance(node, ast.ClassDef)
    and node.name == "ScenePackageDetailsDialog"
)
load = next(
    node
    for node in details.body
    if isinstance(node, ast.FunctionDef)
    and node.name == "load_component"
)

lines = main.splitlines()
load_source = "\\n".join(
    lines[load.lineno - 1 : load.end_lineno]
)

assert "Qt.AlignmentFlag.AlignHCenter" in load_source

print(
    "Scene Visual Card thumbnail/preview standardization "
    "contract passed."
)
