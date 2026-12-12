from __future__ import annotations

from pathlib import Path


project_root = Path(__file__).resolve().parents[1]

source = (
    project_root
    / "chi_rho_studio"
    / "main_window.py"
).read_text(
    encoding="utf-8"
)


image_editor = source.split(
    "class _HtmlSceneImageEditor(QWidget):",
    1,
)[1].split(
    "class _HtmlSceneSliderEditor(QWidget):",
    1,
)[0]

repeatable_editor = source.split(
    "class _HtmlSceneRepeatableEditor(QWidget):",
    1,
)[1].split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[0]

media_details = source.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

settings_details = source.split(
    "    def _settings_show_media_details(",
    1,
)[1].split(
    "    def _prompt_media_import_name(",
    1,
)[0]


# ------------------------------------------------------------
# One reusable CRS-native image editor owns Choose/Clear only.
# ------------------------------------------------------------

assert (
    "class _HtmlSceneImageEditor(QWidget):"
    in source
)
assert (
    "valueChanged = Signal(str)"
    in image_editor
)

assert "QFileDialog.getOpenFileName(" in image_editor

assert "choose_button = QPushButton(" in image_editor
assert "clear_button = QPushButton(" in image_editor

assert "def value(self) -> str:" in image_editor
assert "def setValue(" in image_editor
assert "def _choose(" in image_editor
assert "def _clear(" in image_editor

# The editor receives an installer callback rather than a MediaLibrary.
assert "install_callback" in image_editor
assert "MediaLibrary" not in image_editor
assert "install_html_scene_image_asset" not in image_editor

# Clearing only changes the scene value. It does not delete the managed file.
assert "unlink(" not in image_editor
assert "rmtree(" not in image_editor


# ------------------------------------------------------------
# Top-level image control uses the reusable editor.
# ------------------------------------------------------------

assert (
    "scene_image_install_callback"
    in media_details
)
assert (
    'control_type == "image"'
    in media_details
)
assert (
    "_HtmlSceneImageEditor("
    in media_details
)

# Image changes participate in the same immediate Draft Preview path.
assert (
    "editor.valueChanged.connect("
    in media_details
)
assert (
    "self._schedule_scene_preview_update"
    in media_details
)

# Saving extracts the managed URL as an ordinary string.
assert (
    'control_type == "image"'
    in media_details
)
assert "editor.value()" in media_details


# ------------------------------------------------------------
# Repeatable child image controls use exactly the same editor.
# ------------------------------------------------------------

assert (
    "image_install_callback"
    in repeatable_editor
)
assert (
    'control_type == "image"'
    in repeatable_editor
)
assert (
    "_HtmlSceneImageEditor("
    in repeatable_editor
)
assert (
    "editor.value()"
    in repeatable_editor
)


# ------------------------------------------------------------
# Settings owns MediaLibrary installation.
# ------------------------------------------------------------

assert (
    "def install_scene_image("
    in settings_details
)
assert (
    "library.install_html_scene_image_asset("
    in settings_details
)
assert (
    "scene_image_install_callback="
    in settings_details
)


print(
    "CRS HTML image-control UI contract tests passed."
)
