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


# ------------------------------------------------------------
# Reusable CRS-native audio editor.
# ------------------------------------------------------------

assert (
    "class _HtmlSceneAudioEditor(QWidget):"
    in source
)

audio_editor = source.split(
    "class _HtmlSceneAudioEditor(QWidget):",
    1,
)[1].split(
    "class _HtmlSceneSliderEditor(QWidget):",
    1,
)[0]

assert "valueChanged = Signal(str)" in audio_editor
assert "QFileDialog.getOpenFileName(" in audio_editor
assert "choose_button = QPushButton(" in audio_editor
assert "clear_button = QPushButton(" in audio_editor

assert "def value(self) -> str:" in audio_editor
assert "def setValue(" in audio_editor
assert "def _choose(" in audio_editor
assert "def _clear(" in audio_editor

assert "*.mp3 *.ogg *.wav" in audio_editor

# The editor owns no MediaLibrary and performs no playback.
assert "install_callback" in audio_editor
assert "MediaLibrary" not in audio_editor
assert "install_html_scene_audio_asset" not in audio_editor
assert "QMediaPlayer" not in audio_editor
assert "QAudioOutput" not in audio_editor

# Clearing changes only the scene value.
assert "unlink(" not in audio_editor
assert "rmtree(" not in audio_editor


# ------------------------------------------------------------
# Repeatable audio controls use the same editor.
# ------------------------------------------------------------

repeatable_editor = source.split(
    "class _HtmlSceneRepeatableEditor(QWidget):",
    1,
)[1].split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[0]

assert "audio_install_callback" in repeatable_editor
assert 'control_type == "audio"' in repeatable_editor
assert "_HtmlSceneAudioEditor(" in repeatable_editor

# Repeatable values serialize the managed URL.
assert (
    'elif control_type == "audio":'
    in repeatable_editor
)
assert "editor.value()" in repeatable_editor


# ------------------------------------------------------------
# Media Details supports top-level audio controls.
# ------------------------------------------------------------

media_details = source.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

assert "scene_audio_install_callback" in media_details
assert "_scene_audio_install_callback" in media_details
assert "def _install_scene_audio(" in media_details
assert 'control_type == "audio"' in media_details
assert "_HtmlSceneAudioEditor(" in media_details

# Audio changes participate in the normal Draft Preview state update.
assert "editor.valueChanged.connect(" in media_details
assert (
    "self._schedule_scene_preview_update"
    in media_details
)

# Saving extracts the managed URL as an ordinary string.
assert (
    'elif control_type == "audio":'
    in media_details
)
assert "editor.value()" in media_details


# ------------------------------------------------------------
# Settings owns MediaLibrary installation.
# ------------------------------------------------------------

settings_details = source.split(
    "    def _settings_show_media_details(",
    1,
)[1].split(
    "    def _prompt_media_import_name(",
    1,
)[0]

assert "def install_scene_audio(" in settings_details
assert (
    "library.install_html_scene_audio_asset("
    in settings_details
)
assert (
    "scene_audio_install_callback="
    in settings_details
)


print(
    "CRS HTML audio-control UI contract tests passed."
)
