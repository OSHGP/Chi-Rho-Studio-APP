import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


tree = ast.parse(SOURCE)

settings = next(
    node
    for node in tree.body
    if isinstance(node, ast.ClassDef)
    and node.name == "SettingsDialog"
)

method = next(
    node
    for node in settings.body
    if isinstance(node, ast.FunctionDef)
    and node.name == "_settings_show_scene_package_details"
)

lines = SOURCE.splitlines()

method_source = "\n".join(
    lines[
        method.lineno - 1:
        method.end_lineno
    ]
)


# This method used to call a MainWindow-only helper directly on
# SettingsDialog, producing an AttributeError when Details was saved.
assert (
    "self._refresh_front_scene_image_controls_for_queue_selection()"
    not in method_source
)

# The refresh request must go through the owning MainWindow instead.
assert (
    'parent_window = getattr('
    in method_source
)

assert (
    '"parent_window"'
    in method_source
)

assert (
    '"_refresh_front_scene_image_controls_for_queue_selection"'
    in method_source
)

assert (
    "parent_window._refresh_front_scene_image_controls_for_queue_selection()"
    in method_source
)


print(
    "Scene Visual Details parent refresh "
    "ownership contract passed."
)
