from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROLS_PATH = ROOT / "chi_rho_studio" / "operator_controls.py"
MAIN_PATH = ROOT / "chi_rho_studio" / "main_window.py"
CONTROLS = CONTROLS_PATH.read_text(encoding="utf-8")
MAIN = MAIN_PATH.read_text(encoding="utf-8")

module = ast.parse(CONTROLS)
colors = None
for node in module.body:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        if node.target.id == "FUNCTION_BUTTON_DEFAULT_ICON_COLORS":
            colors = ast.literal_eval(node.value)
            break
assert colors == (
    "#8B4513",  # Brown
    "#FF0000",  # Red
    "#FFA500",  # Orange
    "#FFFF00",  # Yellow
    "#008000",  # Green
    "#0000FF",  # Blue
    "#8F00FF",  # Violet
    "#808080",  # Gray
    "#FFFFFF",  # White
    "#000000",  # Black
    "#D4AF37",  # Gold
    "#C0C0C0",  # Silver
)

assert "def function_button_default_icon_color(index: int)" in CONTROLS
assert 'slot.get("icon_color", function_button_default_icon_color(index))' in MAIN
assert 'source.get("icon_color", function_button_default_icon_color(index))' in CONTROLS

# Creation/reset lifecycle: crossing the Not Assigned boundary resets the color
# to the fixed F-key's resistor default. Moves use capture/apply and therefore
# keep an assigned button's current custom color with the assignment.
assert 'if current == "not_assigned" or previous == "not_assigned":' in MAIN
assert 'function_button_default_icon_color(index)' in MAIN
assert '"icon_color": self.quick_output_color_fields[index].color()' in MAIN
assert 'apply_assignment(index, second)' in MAIN
assert 'apply_assignment(other, first)' in MAIN

# User colors are free-form QColor values. There must be no uniqueness rule.
for forbidden in (
    "duplicate_icon_color",
    "used_icon_colors",
    "unique_icon_color",
    "icon_color_collision",
):
    assert forbidden not in MAIN

print("Function Button resistor-color contract tests passed.")
