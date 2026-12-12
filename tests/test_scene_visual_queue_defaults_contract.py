import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

tree = ast.parse(SOURCE)


def method_source(class_name: str, method_name: str) -> str:
    cls = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name == class_name
    )

    method = next(
        node
        for node in cls.body
        if isinstance(node, ast.FunctionDef)
        and node.name == method_name
    )

    lines = SOURCE.splitlines()

    return "\n".join(
        lines[
            method.lineno - 1:
            method.end_lineno
        ]
    )


snapshot = method_source(
    "MainWindow",
    "_snapshot_queue_background_visual_style",
)

apply_scene = method_source(
    "MainWindow",
    "_apply_scene_style",
)

reload_output = method_source(
    "MainWindow",
    "_refresh_pending_output_settings",
)


# Background visual behavior is reusable Library Details state.
# Queue creation/update strips the retired hidden occurrence snapshot.
assert (
    "item.pop("
    in snapshot
)
assert (
    "QUEUE_BACKGROUND_VISUAL_STYLE_KEY"
    in snapshot
)

# The live Scene resolves the selected package's current visual defaults.
assert (
    "_scene_style_with_background_visual_defaults("
    in apply_scene
)

# Existing old Service Plans may still contain the retired key, but the
# rendering path must no longer overlay those invisible values.
assert (
    "visual_snapshot"
    not in apply_scene
)
assert (
    "snapshot_background_id"
    not in apply_scene
)
assert (
    "same_background"
    not in apply_scene
)

# Reload Output first applies current Settings, then rebuilds the current
# live queue occurrence through the normal OutputState rendering path.
assert (
    "self._apply_output_settings()"
    in reload_output
)
assert (
    "self.state.current_content_type()"
    in reload_output
)
assert (
    "self._live_queue_item_for_scene_style("
    in reload_output
)
assert (
    "self._render_queue_item_into_state("
    in reload_output
)
assert (
    "promote_video=False"
    in reload_output
)

# Reload is deliberately allowed to restart renderer state.
assert (
    "Current output reloaded with the latest settings."
    in SOURCE
)
assert (
    '"Reload current output"'
    in SOURCE
)
assert (
    "Animation, media, or scene position may restart."
    in SOURCE
)


print(
    "Scene Visual live Details inheritance and "
    "Reload Output contract passed."
)
