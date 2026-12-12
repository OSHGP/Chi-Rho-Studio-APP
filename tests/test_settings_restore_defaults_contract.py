from pathlib import Path


SOURCE = Path("chi_rho_studio/main_window.py").read_text(
    encoding="utf-8"
)


def section(start: str, end: str) -> str:
    begin = SOURCE.index(start)
    finish = SOURCE.index(end, begin)
    return SOURCE[begin:finish]


settings = section(
    "class SettingsDialog(QDialog):",
    "\nclass MainWindow(",
)


# Shared ordinary-page and Appearance-page wrappers support an optional
# per-section Restore Defaults action.
assert "def _wrap_settings_page(" in settings
assert "restore_defaults:" in settings
assert "def _wrap_appearance_center_page(" in settings


# Restore requires an explicit confirmation because Settings no longer has
# Cancel/discard semantics.
assert "def _confirm_restore_defaults(" in settings

confirm_restore = section(
    "    def _confirm_restore_defaults(",
    "    def _restore_application_defaults(",
)

assert "QMessageBox.question(" in confirm_restore
assert "QMessageBox.StandardButton.Yes" in confirm_restore
assert "QMessageBox.StandardButton.No" in confirm_restore


# Restore only edits the Settings draft. It must not bypass the established
# navigation/Close autosave path or update live Presentation/OBS directly.
for forbidden in (
    "_commit_settings_draft(",
    "_commit_settings_dialog_draft(",
    "_set_settings(",
    "_save_session(",
    "_apply_output_settings(",
    "_refresh_output_settings_pending_state(",
):
    assert forbidden not in confirm_restore


# Preference sections with canonical CRS defaults.
required_restore_methods = (
    "_restore_application_defaults",
    "_restore_service_queue_defaults",
    "_restore_startup_session_defaults",
    "_restore_scene_defaults",
    "_restore_presentation_appearance_defaults",
    "_restore_idle_defaults",
    "_restore_output_presentation_defaults",
    "_restore_audio_defaults",
    "_restore_function_buttons_defaults",
    "_restore_obs_connection_defaults",
    "_restore_obs_transparent_blank_defaults",
)

for method in required_restore_methods:
    assert f"def {method}(" in settings, method


# Scene restores use the same canonical normalizer/default assignments as a
# fresh CRS workspace instead of duplicating Scene values in the dialog.
scene_restore = section(
    "    def _restore_scene_defaults(",
    "    def _restore_presentation_appearance_defaults(",
)

assert "normalize_scene_style(content_type, None)" in scene_restore
assert "DEFAULT_THEME_ASSIGNMENTS" in scene_restore
assert "editor.set_values(" in scene_restore


# Presentation Appearance uses the canonical presentation normalizer.
presentation_restore = section(
    "    def _restore_presentation_appearance_defaults(",
    "    def _restore_idle_defaults(",
)

assert "normalize_presentation_appearance(None)" in presentation_restore


# Keyboard Shortcuts already has one authoritative reset implementation.
assert "restore_defaults=self._reset_all_keyboard_shortcuts" in settings


# Ordinary preference pages are explicitly wired.
for callback in (
    "_restore_application_defaults",
    "_restore_service_queue_defaults",
    "_restore_startup_session_defaults",
    "_restore_output_presentation_defaults",
    "_restore_audio_defaults",
    "_restore_function_buttons_defaults",
    "_reset_all_keyboard_shortcuts",
    "_restore_obs_connection_defaults",
    "_restore_obs_transparent_blank_defaults",
):
    assert f"restore_defaults=self.{callback}" in settings, callback


# Data/profile-management sections intentionally do not invent destructive
# "defaults" semantics here. Church Identity is handled in its own next phase.
assert "Restore Defaults contract" not in SOURCE  # marker against placeholder-only work

print("Settings per-section Restore Defaults contract tests passed.")
