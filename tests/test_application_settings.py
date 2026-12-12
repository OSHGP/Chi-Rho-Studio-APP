"""Portable quick setup state stays beside the packaged application."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


MODULE = Path(__file__).resolve().parents[1] / "chi_rho_studio" / "application_settings.py"
SPEC = importlib.util.spec_from_file_location("application_settings_under_test", MODULE)
settings = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(settings)


class ApplicationSettingsTests(unittest.TestCase):
    def test_new_folder_and_moved_executable_require_quick_setup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / "ChiRhoStudio.exe"
            self.assertTrue(settings.needs_quick_setup(root, executable))
            settings.record_quick_setup(root, executable, shortcut_requested=False)
            self.assertFalse(settings.needs_quick_setup(root, executable))
            self.assertTrue(settings.needs_quick_setup(root, root / "new" / "ChiRhoStudio.exe"))

    def test_invalid_file_reoffers_setup_and_leaves_workspace_location_alone(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            location = root / "workspace-location.json"
            location.write_text('{"path": "workspace"}', encoding="utf-8")
            path = root / settings.FILENAME
            path.write_text("broken", encoding="utf-8")
            self.assertTrue(settings.needs_quick_setup(root, root / "ChiRhoStudio.exe"))
            settings.record_quick_setup(
                root, root / "ChiRhoStudio.exe", shortcut_requested=True
            )
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["shortcut_requested"], True)
            self.assertEqual(location.read_text(encoding="utf-8"), '{"path": "workspace"}')

    def test_setup_and_language_merge_without_resetting_each_other(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / "ChiRhoStudio.exe"
            settings.save_ui_locale(root, "ru-RU")
            self.assertTrue(settings.needs_quick_setup(root, executable))
            settings.record_quick_setup(root, executable, shortcut_requested=True)
            self.assertEqual(settings.read(root)["ui_locale"], "ru-RU")
            settings.save_ui_locale(root, "en-US")
            self.assertFalse(settings.needs_quick_setup(root, executable))
            self.assertTrue(settings.read(root)["shortcut_requested"])
            moved = root / "new" / "ChiRhoStudio.exe"
            self.assertTrue(settings.needs_quick_setup(root, moved))
            settings.record_quick_setup(root, moved, shortcut_requested=False)
            self.assertEqual(settings.read(root)["ui_locale"], "en-US")
            path = root / settings.FILENAME
            payload = settings.read(root)
            payload.pop("setup_completed")
            path.write_text(json.dumps(payload), encoding="utf-8")
            self.assertTrue(settings.needs_quick_setup(root, moved))
            self.assertEqual(settings.read(root)["ui_locale"], "en-US")

    def test_deferred_migration_survives_setup_and_is_cleared_by_selection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings.defer_ui_locale_migration(root, root / "original")
            settings.record_quick_setup(root, root / "ChiRhoStudio.exe", shortcut_requested=False)
            self.assertEqual(settings.read(root)["ui_locale_migration_workspace"], str(root / "original"))
            settings.save_ui_locale(root, "he-IL")
            self.assertNotIn("ui_locale_migration_workspace", settings.read(root))

    def test_notes_layout_round_trips_alongside_setup_and_language(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertEqual(settings.read_queue_notes_layout(root), (False, 0))
            settings.record_quick_setup(root, root / "ChiRhoStudio.exe", shortcut_requested=True)
            settings.save_ui_locale(root, "ru-RU")
            settings.save_queue_notes_layout(root, expanded=False, height=265)
            self.assertEqual(settings.read_queue_notes_layout(root), (False, 265))
            self.assertTrue(settings.read(root)["shortcut_requested"])
            self.assertEqual(settings.read(root)["ui_locale"], "ru-RU")
            settings.save_ui_locale(root, "en-US")
            self.assertEqual(settings.read_queue_notes_layout(root), (False, 265))

    def test_invalid_notes_layout_fields_use_defaults(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / settings.FILENAME
            for layout in (None, [], {"expanded": "false", "height": True}, {"height": -100}):
                with self.subTest(layout=layout):
                    path.write_text(json.dumps({
                        "format": settings.FORMAT, "version": settings.VERSION, "queue_notes_layout": layout,
                    }), encoding="utf-8")
                    self.assertEqual(settings.read_queue_notes_layout(root), (False, 0))


if __name__ == "__main__":
    unittest.main()
