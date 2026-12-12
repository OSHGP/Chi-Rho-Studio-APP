from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from chi_rho_studio import main_window
from chi_rho_studio.i18n import TranslationManager

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

start = source.index("        self.session_queue_group = QGroupBox(")
end = source.index("    def _browse_startup_service_plan", start)
page = source[start:end]

# The reusable template is visually separate from the session-radio group.
assert '"settings.general.service_plan_template"' in page
assert '"Service Plan Template"' in page
assert "self.service_plan_template_group = QGroupBox(" in page
assert "form.addRow(self.session_queue_group)" in page
assert "form.addRow(self.service_plan_template_group)" in page

# Its path/chooser remain available regardless of the selected session mode.
assert "refresh_startup_plan_controls" not in page
assert "startup_service_plan_entry.setEnabled" not in page
assert "startup_service_plan_browse.setEnabled" not in page

# The UI explains the shared File -> New and startup use.
assert '"settings.general.service_plan_template_note"' in page
assert "File → New → Service Plan" in page
assert "Start session with template" in page

def test_template_path_is_validated_at_autosave_boundaries() -> None:
    dialog_type = main_window.SettingsDialog
    for mode, path, valid in (
        ("prompt", " ", False), ("quiet", "", False),
        ("prompt", "service.chirho", True), ("quiet", "service.chirho", True),
        ("empty", "", True),
    ):
        for boundary in ("close", "section"):
            general, next_section = object(), object()
            commit = Mock(return_value=True)
            dialog = SimpleNamespace(
                session_plan_prompt_radio=SimpleNamespace(isChecked=lambda: mode == "prompt"),
                session_plan_quiet_radio=SimpleNamespace(isChecked=lambda: mode == "quiet"),
                startup_service_plan_entry=SimpleNamespace(text=lambda: path),
                translator=TranslationManager(ROOT / "locales"),
                parent_window=SimpleNamespace(_commit_settings_dialog_draft=commit),
                _keyboard_shortcut_conflicts=lambda: [],
                _update_theme=Mock(), _theme_profiles={},
                _settings_autosave_ready=True, _settings_navigation_guard=False,
                accept=Mock(), _settings_displayed_item=general,
                _tree_item_to_stack_index={id(next_section): 1},
                sidebar_tree=Mock(currentItem=Mock(return_value=next_section)),
                settings_stack=Mock(), _media_stack_index=2, _bibles_stack_index=3,
                _settings_bake_poll=Mock(), _settings_bake_worker=Mock(),
                isVisible=lambda: False, width=lambda: 640, height=lambda: 480,
                _show_settings_action_feedback=Mock(), _load_current_settings_page=Mock(),
                _refresh_library_appearance_notice=Mock(),
            )
            for name in ("_validate_settings_draft", "_commit_settings_draft", "_close_checked"):
                setattr(dialog, name, getattr(dialog_type, name).__get__(dialog))
            with patch.object(main_window.QMessageBox, "warning") as warning:
                if boundary == "close":
                    dialog_type.reject(dialog)
                else:
                    dialog_type._settings_section_changed(dialog, next_section)
            if valid:
                commit.assert_called_once_with(dialog)
                warning.assert_not_called()
            else:
                commit.assert_not_called()
                warning.assert_called_once()
                assert warning.call_args.args[2] == dialog.translator.tr(
                    "settings.general.session_plan_required"
                )
            if boundary == "close":
                assert dialog.accept.call_count == int(valid)
            elif valid:
                dialog.settings_stack.setCurrentIndex.assert_called_once_with(1)
                assert dialog._settings_displayed_item is next_section
            else:
                dialog.sidebar_tree.setCurrentItem.assert_called_once_with(general)
                dialog.settings_stack.setCurrentIndex.assert_not_called()
                assert dialog._settings_displayed_item is general


if __name__ == "__main__":
    test_template_path_is_validated_at_autosave_boundaries()
    print("Service Plan Template settings contract tests passed.")
