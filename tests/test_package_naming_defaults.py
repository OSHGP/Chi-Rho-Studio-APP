"""Import naming, optional metadata, and isolated blank/default authoring."""

import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialog, QWidget, QMessageBox
from chi_rho_studio.main_window import MediaImportDialog, SettingsDialog
from chi_rho_studio.html_package_naming import (
    MAX_NAME_MANIFEST_BYTES,
    SUGGESTED_NAME_ERROR,
    normalize_suggested_name,
    suggested_html_package_name,
    next_package_name,
)
from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
    load_html_scene_manifest,
    HtmlSceneManifestError,
)
from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError
from chi_rho_studio.html_package_updates import HtmlPackageUpdate
from chi_rho_studio.named_bake_widgets import NamedBakeFrontPanel
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.package_messages import package_error_text

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])
ABSENT = object()


class PackageNamingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.library = MediaLibrary(self.root / "library")
        self.translator = TranslationManager(ROOT / "locales")
        self.manifest = {
            "schema": CRS_SCENE_SCHEMA,
            "version": CRS_SCENE_VERSION,
            "package_id": "org.example.naming",
            "package_version": "1.0.0",
            "uses": [],
            "controls": [{"id": "headline", "type": "text", "default": "Default"}],
        }

    def archive(
        self,
        name="Very_Long_Name_en-US_v1.zip",
        suggestion=ABSENT,
        wrapper="",
        extra=None,
    ):
        payload = copy.deepcopy(self.manifest)
        if suggestion is not ABSENT:
            payload["suggested_name"] = suggestion
        path = self.root / name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(
                wrapper + "index.html",
                "<!doctype html><html><body>Package</body></html>",
            )
            z.writestr(
                wrapper + "crs-scene.json", json.dumps(payload, ensure_ascii=False)
            )
            for key, value in (extra or {}).items():
                z.writestr(key, value)
        return path

    def test_optional_hint_is_normalized_and_explicit_name_wins(self):
        archive = self.archive(suggestion=" Announcements ")
        self.assertEqual(suggested_html_package_name(archive), "Announcements")
        imported = self.library.import_html_package(archive)
        self.assertEqual(imported["title"], "Announcements")
        self.assertEqual(
            imported["crs_scene_manifest"]["suggested_name"], "Announcements"
        )
        chosen = self.library.import_html_package(archive, "Sunday Announcements")
        self.assertEqual(chosen["title"], "Sunday Announcements")

    def test_wrapped_package_and_macos_noise_match_import_layout(self):
        archive = self.archive(
            suggestion="Bible Maps",
            wrapper="long-folder-v123/",
            extra={"__MACOSX/._index.html": "noise"},
        )
        self.assertEqual(suggested_html_package_name(archive), "Bible Maps")
        self.assertEqual(
            self.library.import_html_package(archive)["title"], "Bible Maps"
        )

    def test_without_hint_library_api_keeps_legacy_filename_fallback(self):
        archive = self.archive()
        self.assertEqual(suggested_html_package_name(archive), "")
        self.assertEqual(
            self.library.import_html_package(archive)["title"],
            archive.stem.replace("_", " "),
        )

    def test_direct_html_import_uses_hint_and_preserves_explicit_title(self):
        package = self.root / "long-folder-en-US-v1"
        package.mkdir()
        manifest = {**self.manifest, "suggested_name": "Announcements"}
        (package / "crs-scene.json").write_text(json.dumps(manifest))
        (package / "index.html").write_text("<html><body>Package</body></html>")
        self.assertEqual(
            self.library.import_html(package / "index.html")["title"], "Announcements"
        )
        self.assertEqual(
            self.library.import_html(package / "index.html", "Chosen")["title"],
            "Chosen",
        )

    def test_invalid_hints_do_not_silently_pass_manifest_validation(self):
        index = self.library.index_path.read_bytes()
        for i, value in enumerate(
            (None, 12, {}, [], True, "", "   ", "A\x00B", "A\nB", "a" * 121)
        ):
            with self.subTest(value=value):
                archive = self.archive(name=str(i) + ".zip", suggestion=value)
                self.assertEqual(suggested_html_package_name(archive), "")
                with self.assertRaisesRegex(MediaLibraryError, "suggested_name"):
                    self.library.import_html_package(archive, "User supplied")
        self.assertEqual(self.library.index_path.read_bytes(), index)

    def test_unicode_hint_and_literal_markup_are_names_not_paths(self):
        self.assertEqual(normalize_suggested_name("  e\u0301glise  "), "église")
        archive = self.archive(suggestion="מפות ירושלים")
        self.assertEqual(
            self.library.import_html_package(archive)["title"], "מפות ירושלים"
        )
        archive = self.archive(name="literal.zip", suggestion="<b>Announcements</b>")
        self.assertEqual(suggested_html_package_name(archive), "<b>Announcements</b>")
        dialog = MediaImportDialog(
            archive, suggested_html_package_name(archive), self.translator
        )
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.name_entry.text(), "<b>Announcements</b>")

    def test_unsafe_archive_hint_does_not_extract_or_bypass_import_validation(self):
        archive = self.archive(suggestion="Friendly", extra={"../outside.txt": "bad"})
        before = set(self.root.rglob("*"))
        self.assertEqual(suggested_html_package_name(archive), "")
        self.assertEqual(set(self.root.rglob("*")), before)
        with self.assertRaisesRegex(MediaLibraryError, "unsafe path"):
            self.library.import_html_package(archive, "Chosen")
        self.assertFalse((self.root / "outside.txt").exists())

    def test_duplicate_manifest_and_oversize_hint_are_ignored_without_reads(self):
        archive = self.archive(suggestion="Friendly", extra={"CRS-SCENE.JSON": "{}"})
        self.assertEqual(suggested_html_package_name(archive), "")
        archive = self.root / "large.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("index.html", "<html></html>")
            z.writestr("crs-scene.json", " " * (MAX_NAME_MANIFEST_BYTES + 1))
        with patch.object(
            zipfile.ZipFile,
            "open",
            side_effect=AssertionError("oversized metadata read"),
        ):
            self.assertEqual(suggested_html_package_name(archive), "")

    def test_unreadable_or_non_zip_hint_is_empty(self):
        self.assertEqual(suggested_html_package_name(self.root / "missing.zip"), "")
        invalid = self.root / "invalid.zip"
        invalid.write_bytes(b"not a zip")
        self.assertEqual(suggested_html_package_name(invalid), "")

    def test_import_dialog_blank_name_note_and_button_state(self):
        archive = self.archive()
        dialog = MediaImportDialog(archive, "", self.translator)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.name_entry.text(), "")
        self.assertEqual(dialog.name_entry.placeholderText(), "Package name")
        self.assertFalse(dialog.package_name_note.isHidden())
        self.assertIn("short name", dialog.package_name_note.text())
        self.assertFalse(dialog.import_button.isEnabled())
        dialog.name_entry.setText("   ")
        self.assertFalse(dialog.import_button.isEnabled())
        dialog.name_entry.setText("Bible Maps")
        self.assertTrue(dialog.import_button.isEnabled())
        dialog._accept_if_valid()
        self.assertEqual(dialog.result(), int(QDialog.DialogCode.Accepted))
        self.assertEqual(dialog.media_name(), "Bible Maps")

    def test_import_dialog_prefill_and_non_package_file_behavior(self):
        archive = self.archive(suggestion="Announcements")
        dialog = MediaImportDialog(
            archive, suggested_html_package_name(archive), self.translator
        )
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.name_entry.text(), "Announcements")
        self.assertTrue(dialog.import_button.isEnabled())
        image = MediaImportDialog(self.root / "Image.png", "Image", self.translator)
        self.addCleanup(image.close)
        self.assertTrue(image.package_name_note.isHidden())
        self.assertEqual(image.media_name(), "Image")

    def test_russian_naming_note_placeholder_and_diagnostic(self):
        translator = TranslationManager(ROOT / "locales", "ru-RU")
        dialog = MediaImportDialog(self.root / "test.zip", "", translator)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.name_entry.placeholderText(), "Название пакета")
        self.assertIn("короткое название", dialog.package_name_note.text())
        self.assertIn(
            "непустую строку", package_error_text(translator, SUGGESTED_NAME_ERROR)
        )

    def run_import(self, paths, translator=None, chosen="Chosen"):
        owner = QWidget()
        self.addCleanup(owner.close)
        owner.translator = translator or self.translator
        owner._settings_media_managed_library = lambda: self.library
        owner._dialog_initial_path = lambda *args: str(self.root)
        owner._remember_dialog_selection = lambda *args: None
        owner._checked_settings_media_ids = lambda: []
        owner._media_import_kind = SettingsDialog._media_import_kind
        defaults = []
        owner._prompt_media_import_name = lambda path, default: (
            defaults.append(default) or chosen
        )
        owner._refresh_settings_media_results = lambda *args, **kwargs: None
        owner._refresh_settings_media_dependents = lambda *args: None
        reports = []
        owner.settings_media_status = SimpleNamespace(
            set_result=lambda *args, **kwargs: reports.append(kwargs)
        )
        with patch(
            "chi_rho_studio.main_window.QFileDialog.getOpenFileNames",
            return_value=([str(p) for p in paths], ""),
        ):
            SettingsDialog._settings_import_media(owner)
        return defaults, reports

    def test_single_import_prefills_hint_or_empty_and_preserves_choice(self):
        defaults, reports = self.run_import(
            [self.archive(suggestion="Announcements")], chosen="Sunday"
        )
        self.assertEqual(defaults, ["Announcements"])
        self.assertEqual(reports[0]["completed"], ["Sunday"])
        defaults, reports = self.run_import(
            [self.archive(name="no-hint.zip")], chosen="Maps"
        )
        self.assertEqual(defaults, [""])
        self.assertEqual(reports[0]["completed"], ["Maps"])

    def test_batch_import_uses_hints_and_unique_numbered_fallbacks(self):
        seed = self.archive(name="seed.zip")
        self.library.import_html_package(seed, "Package 1")
        a = self.archive(name="announcement-v1.zip", suggestion="Announcements")
        b = self.archive(name="long-no-name-v1.zip")
        c = self.archive(name="long-no-name-v2.zip")
        defaults, reports = self.run_import([a, b, c])
        self.assertEqual(defaults, [])
        self.assertEqual(
            reports[0]["completed"], ["Announcements", "Package 2", "Package 3"]
        )
        self.assertEqual(reports[0]["failures"], [])

    def test_batch_fallback_is_localized(self):
        a = self.archive(name="long-a.zip")
        b = self.archive(name="long-b.zip")
        _, reports = self.run_import(
            [a, b], translator=TranslationManager(ROOT / "locales", "ru-RU")
        )
        self.assertEqual(reports[0]["completed"], ["Пакет 1", "Пакет 2"])
        self.assertEqual(
            next_package_name(["package 1", "Package 2"], lambda n: f"Package {n}"),
            "Package 3",
        )

    def test_package_update_keeps_user_chosen_name(self):
        old = self.archive(suggestion="Original hint")
        source = self.library.import_html_package(old, "Church Announcements")
        self.manifest["package_version"] = "1.0.1"
        new = self.archive(name="update.zip", suggestion="Different hint")
        update = HtmlPackageUpdate(self.library, new)
        self.addCleanup(update.close)
        candidate = update.candidates()[0]
        self.assertFalse(candidate.error)
        update.apply([candidate], allow_resets=True, allow_association=True)
        record = self.library.get(source["id"])
        self.assertEqual(record["title"], "Church Announcements")
        self.assertEqual(
            record["crs_scene_manifest"]["suggested_name"], "Different hint"
        )


class BlankDefaultsTests(unittest.TestCase):
    def setUp(self):
        from test_named_bakes import NamedBakeTests

        self.case = NamedBakeTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        source = self.case.save("Jerusalem", "Custom Jerusalem")
        self.identity = source["crs_named_selected_id"]
        self.case.bake()
        self.dialog = self.case.dialog()
        self.metadata_saves = []

        def save(values):
            if "named_bake_name" in values:
                self.case.library.save_named_draft(
                    self.case.sid,
                    values["named_bake_name"],
                    values["scene_control_values"],
                    entry_id=values.get("named_bake_id"),
                )
            else:
                self.metadata_saves.append(copy.deepcopy(values))
            return True

        self.dialog._named_save_callback = save

    def blank(self):
        self.dialog.named_bake_combo.setCurrentIndex(0)
        self.dialog.named_bake_combo.activated.emit(0)

    def test_blank_choice_restores_declared_defaults_and_saves_outgoing(self):
        self.dialog.scene_control_editors["place"][1].setText("Saved outgoing")
        self.blank()
        self.assertEqual(self.dialog.named_bake_combo.currentText(), "")
        self.assertEqual(self.dialog.named_bake_combo.itemData(0), "")
        self.assertEqual(
            self.dialog.scene_control_editors["place"][1].text(), "Overview"
        )
        self.assertFalse(self.dialog.named_bake_remove.isEnabled())
        saved = self.case.library.get(self.case.sid)
        outgoing = next(e for e in saved["crs_named_bakes"] if e["id"] == self.identity)
        self.assertEqual(outgoing["values"], {"place": "Saved outgoing"})
        self.assertTrue(all(e["name"] for e in saved["crs_named_bakes"]))
        self.assertNotIn("_named_package_defaults", saved)

    def test_blank_is_details_only_and_does_not_change_front_selection(self):
        self.blank()
        source = self.case.library.get(self.case.sid)
        self.assertEqual(source["crs_named_selected_id"], self.identity)
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner._media_selected = lambda *_: None
        panel = NamedBakeFrontPanel(owner)
        self.addCleanup(owner.close)
        panel.resolve(source, self.case.library, "host")
        self.assertEqual(panel.combo.findData(""), -1)
        self.assertEqual(panel.combo.currentText(), "Jerusalem")

    def test_blank_to_existing_name_never_overwrites_its_saved_controls(self):
        self.blank()
        self.dialog.scene_control_editors["place"][1].setText("Unsaved template")
        index = self.dialog.named_bake_combo.findData(self.identity)
        self.dialog.named_bake_combo.setCurrentIndex(index)
        self.dialog.named_bake_combo.activated.emit(index)
        self.assertEqual(
            self.dialog.scene_control_editors["place"][1].text(), "Custom Jerusalem"
        )
        self.assertEqual(self.metadata_saves[-1]["scene_control_values"], None)
        self.assertNotIn("named_bake_name", self.metadata_saves[-1])

    def test_named_bake_created_from_blank_uses_defaults(self):
        self.blank()
        self.dialog.named_bake_combo.setEditText("New default version")
        self.dialog.named_bake_combo.lineEdit().textEdited.emit("New default version")
        self.dialog._bake_scene()
        source = self.case.library.get(self.case.sid)
        created = next(
            e for e in source["crs_named_bakes"] if e["name"] == "New default version"
        )
        record = self.case.library.get(created["baked_media_id"])
        self.assertEqual(record["crs_scene_bake"]["controls"], {"place": "Overview"})
        old = next(e for e in source["crs_named_bakes"] if e["id"] == self.identity)
        self.assertEqual(old["values"], {"place": "Custom Jerusalem"})

    def test_blank_requires_name_before_save_or_bake_and_close_discards(self):
        self.blank()
        before = self.case.library.index_path.read_bytes()
        self.dialog.scene_control_editors["place"][1].setText("Discard template")
        self.dialog._finish(1)
        self.dialog._bake_scene()
        self.assertFalse(self.dialog.validation_label.isHidden())
        self.assertEqual(self.case.library.index_path.read_bytes(), before)
        self.dialog.close()
        self.assertEqual(self.case.library.index_path.read_bytes(), before)

    def test_prev_next_can_leave_blank_without_saving_unnamed_values(self):
        self.blank()
        calls = []
        self.dialog.navigation_callback = lambda direction, values: (
            calls.append((direction, values)) or None
        )
        self.dialog._navigate(1)
        self.assertEqual(calls[0][0], 1)
        self.assertIsNone(calls[0][1]["scene_control_values"])
        self.assertNotIn("named_bake_name", calls[0][1])

    def test_failed_outgoing_save_does_not_load_defaults(self):
        self.dialog._named_save_callback = lambda _: False
        self.dialog.scene_control_editors["place"][1].setText("Keep unsaved")
        self.blank()
        self.assertEqual(self.dialog.named_bake_combo.currentText(), "Jerusalem")
        self.assertEqual(
            self.dialog.scene_control_editors["place"][1].text(), "Keep unsaved"
        )

    def test_read_only_direct_activation_does_not_mutate_host(self):
        self.dialog.close()
        dialog = self.case.dialog(read_only=True)
        before = self.case.library.index_path.read_bytes()
        dialog._named_activate(0)
        self.assertEqual(self.case.library.index_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
