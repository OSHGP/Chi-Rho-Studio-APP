from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def function_source(name: str) -> str:
    tree = ast.parse(SOURCE)
    lines = SOURCE.splitlines()

    for node in ast.walk(tree):
        if (
            isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            )
            and node.name == name
        ):
            return "\n".join(
                lines[node.lineno - 1 : node.end_lineno]
            )

    raise AssertionError(
        f"Function not found: {name}"
    )


render = function_source(
    "_render_queue_item_into_state"
)
active_mode = function_source(
    "_active_scroll_mode"
)
navigate = function_source(
    "navigate_output"
)
step = function_source(
    "step_current_verse"
)
refresh_labels = function_source(
    "_refresh_active_verse_label"
)
refresh_queue = function_source(
    "_refresh_queue_labels"
)
controls = function_source(
    "_update_scroll_controls"
)

assert "effective_scroll_mode = scene_scroll_mode(style_type, self.scene_styles, self.scroll_mode)" in render
assert 'effective_scroll_mode = "verse_by_verse"' in render
assert 'parallel_layout == "stacked"' in render
assert "effective_parallel" in render
assert (
    "target_state.set_scroll_mode(\n"
    "            effective_scroll_mode"
) in render
assert 'self.scroll_mode = "verse_by_verse"' not in render

assert (
    render.index("effective_parallel = False")
    < render.index('parallel_layout == "stacked"')
)

assert 'snapshot.get(' in active_mode
assert '"scroll_mode"' in active_mode

assert "self._active_scroll_mode()" in navigate
assert 'self.scroll_mode == "continuous"' not in navigate

assert "self._active_scroll_mode()" in step
assert 'self.scroll_mode != "verse_by_verse"' not in step

assert "active_scroll_mode" in refresh_labels
assert "self._active_scroll_mode(" in refresh_labels
assert "snapshot" in refresh_labels

assert "self._active_scroll_mode(" in refresh_queue
assert "snapshot" in refresh_queue

assert "self._active_scroll_mode(" in controls
assert "snapshot" in controls

print(
    "Stacked Parallel runtime scroll contract tests passed."
)
