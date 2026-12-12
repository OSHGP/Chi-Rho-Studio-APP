from pathlib import Path


SOURCE = Path("chi_rho_studio/main_window.py").read_text(
    encoding="utf-8"
)


def section(start: str, end: str) -> str:
    begin = SOURCE.index(start)
    finish = SOURCE.index(end, begin)
    return SOURCE[begin:finish]


settings_init = section(
    "class SettingsDialog(QDialog):",
    "    def done(self, result: int) -> None:",
)

assert "QDialogButtonBox.StandardButton.Close" in settings_init
assert "QDialogButtonBox.StandardButton.Ok |" not in settings_init
assert "QDialogButtonBox.StandardButton.Cancel" not in settings_init
assert "buttons.rejected.connect(self._close_checked)" in settings_init
assert "self._settings_autosave_ready = True" in settings_init


navigation = section(
    "    def _settings_section_changed(",
    "    def select_section(self, title: str) -> None:",
)

assert "self._commit_settings_draft()" in navigation
assert (
    navigation.index("self._commit_settings_draft()")
    < navigation.index("self.settings_stack.setCurrentIndex(index)")
)
assert "self._settings_displayed_item" in navigation
assert "self._settings_navigation_guard" in navigation


validation = section(
    "    def _validate_settings_draft(self) -> bool:",
    "    def values(self) -> dict:",
)

assert "def _commit_settings_draft(self) -> bool:" in validation
assert 'getattr(' in validation
assert '"_commit_settings_dialog_draft"' in validation
assert "def _close_checked(self) -> None:" in validation
assert "self.accept()" in validation
assert "def reject(self) -> None:" in validation
assert "self._close_checked()" in validation


main_commit = section(
    "    def _commit_settings_dialog_draft(",
    "    def open_settings(self) -> None:",
)

assert "dialog.values()" in main_commit
assert "self._set_settings(values)" in main_commit
assert "self._save_session()" in main_commit
assert "_refresh_output_settings_pending_state" not in main_commit
assert "_apply_output_settings" not in main_commit


open_settings = section(
    "    def _open_settings_at(",
    "    def _change_workspace(",
)

assert "self._refresh_output_settings_pending_state()" in open_settings
assert "settings_after = copy.deepcopy(self._settings_snapshot())" in open_settings
assert "if result != QDialog.DialogCode.Accepted:" in open_settings

assert "after you press OK" not in SOURCE

print("Settings autosave lifecycle contract tests passed.")
