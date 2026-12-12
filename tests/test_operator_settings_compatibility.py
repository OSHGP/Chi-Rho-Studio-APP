"""Exercise Function Button compatibility and preserve keyboard shortcut editing."""
import json
from pathlib import Path
import tempfile
import unittest

from chi_rho_studio.bible_catalog import BibleCatalog
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.workspace import WorkspaceManager


class OperatorSettingsCompatibilityTests(unittest.TestCase):
    def test_safe_dead_code_cleanup_regression(self):
        project_root = Path(__file__).resolve().parents[1]
        import copy
        from types import SimpleNamespace
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication, QWidget
        from chi_rho_studio import main_window

        source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        removed_methods = (
            "_operator_layout_page",
            "_library_info_page",
            "_church_theme_preview_state",
            "_make_crs_transition_field",
            "_obs_manual_scenes_page",
            "_theme_assignments_page",
            "_theme_assignment_changed",
            "_normalize_quick_output_slot_count",
            "_active_selection_is_hymn",
            "_announcement_tab",
            "_selected_announcement_queue_item",
            "add_announcement_next",
            "add_announcement_end",
            "update_selected_announcement",
            "_new_hymn",
            "_edit_hymn",
            "_delete_hymn",
            "_import_hymn_markdown",
            "_export_hymn_markdown",
            "_load_announcement_queue_item_into_editor",
            "_switch_obs_for_current_output",
            "open_template_settings",
            "install_catalog_bibles_by_abbreviation",
            "_run_preview_js",
            "selected_passage",
            "quick_show_now",
            "add_passage_next",
            "update_selected_passage",
            "add_passage",
            "show_passage_now",
        )
        for method in removed_methods:
            assert f"def {method}" not in source

        assert "raw_quick_output_slots = _migrate_function_button_slots(settings)" in source

        class SettingsWithoutAudioHardware(main_window.SettingsDialog):
            def _audio_output_page(self):
                # The Settings constructor normally builds unrelated device controls.
                return QWidget()

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = WorkspaceManager(Path(temp_dir))
            paths = workspace.paths
            parent = QWidget()
            parent.application_appearance_mode = "dark"
            parent.preview_checkerboard_enabled = False
            parent.server = SimpleNamespace(
                port=8765, auto_select_port=False, url="http://127.0.0.1:8765",
            )
            databases = BibleDatabase(paths.bibles_db), HymnDatabase(paths.hymns_db)
            library = MediaLibrary(paths.media)
            templates = TemplateManager(paths.installed_components)
            catalog = BibleCatalog(paths.catalog)
            translator = TranslationManager(project_root / "locales", "en-US")

            def open_settings(values):
                return SettingsWithoutAudioHardware(
                    values, *databases, library, templates, catalog, translator, workspace, parent,
                )

            def save_settings(dialog):
                # Use the real Settings serializer and atomic session write without
                # starting a MainWindow, CEF, the audio worker, or the HTTP server.
                session = SimpleNamespace(
                    _legacy_workspace_language={},
                    _loading_session=False, _is_guest_plan=lambda: False, queue=[],
                    current_queue_index=-1, _detached_media={}, _restart_in_progress=False,
                    _settings_snapshot=dialog.values, session_path=paths.session,
                    _update_window_title=lambda: None,
                )
                main_window.MainWindow._save_session(session)
                return json.loads(paths.session.read_text(encoding="utf-8"))["settings"]

            def load_function_buttons(dialog):
                dialog.show()
                dialog.select_section("Function Buttons")
                app.processEvents()
                assert hasattr(dialog, "quick_output_type_combos")

            def close_settings(dialog):
                dialog.accept()
                app.processEvents()
                dialog.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

            legacy = {
                "quick_output_slot_count": 2,
                "quick_output_slots": [
                    {"label": "Start", "button_type": "quick_action"},
                    {"label": "Recall", "button_type": "quick_recall",
                     "recall_target": "media", "recall_media_id": "saved-media"},
                ],
                "obs_scene_slot_count": 8,
                "obs_scene_slots": [
                    {"scene": "Camera", "label": "Camera", "transition": "Fade", "duration": 425},
                    *[{} for _ in range(6)],
                    {"scene": "End", "label": "End", "transition": "Cut", "duration": 300},
                ],
            }
            initial = copy.deepcopy(legacy)
            initial["quick_output_slots"] = main_window._migrate_function_button_slots(legacy)
            expected_types = ["quick_action", "quick_recall", "not_assigned", "not_assigned",
                              "obs_scene", *(["not_assigned"] * 6), "obs_scene"]
            assert [row["button_type"] for row in initial["quick_output_slots"]] == expected_types
            assert legacy["quick_output_slots"][1]["recall_media_id"] == "saved-media"

            dialog = open_settings(initial)
            try:
                assert not hasattr(dialog, "quick_output_type_combos")
                unopened = save_settings(dialog)
                assert unopened["obs_scene_slots"] == legacy["obs_scene_slots"]
                assert unopened["quick_output_slots"] == initial["quick_output_slots"]
            finally:
                close_settings(dialog)

            dialog = open_settings(unopened)
            try:
                load_function_buttons(dialog)
                dialog.quick_output_slot_labels[4].setText("Main Camera")
                edited_scene = dialog.quick_output_direct_scene_combos[4]
                edited_scene.addItem("Edited camera", "Edited camera")
                edited_scene.setCurrentIndex(edited_scene.findData("Edited camera"))
                loaded = save_settings(dialog)
                slots = loaded["quick_output_slots"]
                assert [row["button_type"] for row in slots] == expected_types
                assert [slots[i]["label"] for i in (0, 1, 4, 11)] == [
                    "Start", "Recall", "Main Camera", "End",
                ]
                assert slots[1]["recall_target"] == "media"
                assert slots[1]["recall_media_id"] == "saved-media"
                assert len(loaded["obs_scene_slots"]) == 8
                assert loaded["obs_scene_slots"][0]["scene"] == "Edited camera"
                assert loaded["obs_scene_slots"][0]["label"] == "Main Camera"
                assert loaded["obs_scene_slots"][7]["scene"] == "End"
                for mirror, slot in zip(loaded["obs_scene_slots"], slots[4:]):
                    assert mirror["scene"] == (slot["obs_scene"] if slot["button_type"] == "obs_scene" else "")
                    if slot["button_type"] == "obs_scene":
                        for key in ("label", "icon", "icon_color", "transition", "duration"):
                            assert mirror[key] == slot[key]
                assert unopened["obs_scene_slots"] == legacy["obs_scene_slots"]
            finally:
                close_settings(dialog)

            reopened = open_settings(loaded)
            try:
                assert not hasattr(reopened, "quick_output_type_combos")
                round_trip = save_settings(reopened)
                assert round_trip["obs_scene_slots"] == loaded["obs_scene_slots"]
                assert round_trip["quick_output_slots"] == loaded["quick_output_slots"]
            finally:
                close_settings(reopened)
                parent.close()

    def test_keyboard_shortcut_editor_regression(self):
        project_root = Path(__file__).resolve().parents[1]
        source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        settings_dialog = source.split("class SettingsDialog", 1)[1].split("class MainWindow", 1)[0]
        main_window = source.split("class MainWindow", 1)[1]

        assert "QKeySequenceEdit" in source
        assert "QTableWidget" in source
        assert "KEYBOARD_SHORTCUT_DEFINITIONS" in source
        assert "DEFAULT_KEYBOARD_SHORTCUTS" in source
        assert "FIXED_APPLICATION_SHORTCUTS" in source
        assert 'self.keyboard_shortcuts_table = QTableWidget' in settings_dialog
        assert 'tr("settings.shortcuts.action", "Action")' in settings_dialog
        assert 'tr("settings.shortcuts.shortcut", "Shortcut")' in settings_dialog
        assert 'tr("settings.shortcuts.default", "Default")' in settings_dialog
        assert "def _reset_selected_keyboard_shortcuts" in settings_dialog
        assert "def _reset_all_keyboard_shortcuts" in settings_dialog
        assert "def _keyboard_shortcut_conflicts" in settings_dialog
        assert "def _make_button_shortcut_heading" in settings_dialog
        assert "def _refresh_button_shortcut_badges" in settings_dialog
        assert '"settings.shortcuts.unassigned", "Unassigned"' in settings_dialog
        assert "self._button_shortcut_badges" in settings_dialog
        assert "self.quick_output_shortcut_badges" in settings_dialog
        assert "self.obs_scene_shortcut_badges" not in settings_dialog
        assert "_function_button_shortcut_id(index)" in settings_dialog
        assert '"Activate Function Button 1"' in source
        assert '"Activate Function Button 12"' in source
        assert "editor.keySequenceChanged.connect(\n                self._refresh_button_shortcut_badges" in settings_dialog
        assert '"keyboard_shortcuts": self._keyboard_shortcut_values()' in settings_dialog
        assert '"keyboard_shortcuts": copy.deepcopy(self.keyboard_shortcuts)' in main_window
        assert 'self.keyboard_shortcuts = normalize_keyboard_shortcuts(' in main_window
        assert "def _rebuild_operator_shortcuts" in main_window
        assert "QKeySequenceEdit," in main_window
        assert 'self.open_presentation_action' in main_window
        assert 'self.open_settings_action' in main_window
        key_handler = main_window.split("def keyPressEvent", 1)[1].split("def closeEvent", 1)[0]
        assert "Qt.Key_Space" not in key_handler
        assert "self.take_next()" not in key_handler


if __name__ == "__main__":
    unittest.main()
