from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


repeatable = SOURCE.split(
    "class _HtmlSceneRepeatableEditor(QWidget):",
    1,
)[1].split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[0]

details = SOURCE.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]


# Repeatable rows own dynamic visibility locally. The controlling value is
# another child editor from that same structured row.
assert "def _refresh_row_visibility(" in repeatable
assert "def _wire_row_visibility(" in repeatable
assert '"visible_when"' in repeatable
assert '"not_equals"' in repeatable
assert '"form": form' in repeatable
assert "form.setRowVisible(" in repeatable
assert 'controller_type == "checkbox"' in repeatable
assert 'controller_type == "choice"' in repeatable
assert "controller_editor.isChecked()" in repeatable
assert "controller_editor.currentText()" in repeatable
assert "self._wire_row_visibility(" in repeatable
assert "self._refresh_row_visibility(" in repeatable

# Existing value collection still traverses every child editor. Visibility
# therefore never destroys or omits a hidden authored value.
values = repeatable.split(
    "    def values(self) -> list[dict",
    1,
)[1]
assert "child_editors.items()" in values
assert "isVisible()" not in values
assert "isHidden()" not in values


# Top-level / grouped controls use the same simple equality semantics.
assert (
    "self._scene_control_visibility_rows"
    in details
)
assert (
    "def _register_scene_control_visibility("
    in details
)
assert (
    "def _refresh_scene_control_visibility("
    in details
)
assert (
    "def _wire_scene_control_visibility("
    in details
)
assert "layout.setRowVisible(" in details
assert '"not_equals"' in details
assert (
    "self._register_scene_control_visibility("
    in details
)
assert (
    "self._wire_scene_control_visibility()"
    in details
)
assert (
    "self._refresh_scene_control_visibility()"
    in details
)

# Only choice and checkbox controllers need dynamic visibility signals in v1.
assert "editor.toggled.connect(" in details
assert "editor.currentIndexChanged.connect(" in details

# Hidden top-level values remain part of Draft / Save / Bake state.
scene_values = details.split(
    "    def _scene_control_values(",
    1,
)[1].split(
    "    def _clear_validation(",
    1,
)[0]

assert "self.scene_control_editors.items()" in scene_values
assert "isVisible()" not in scene_values
assert "isHidden()" not in scene_values


print(
    "CRS HTML scene conditional-control UI contract tests passed."
)
