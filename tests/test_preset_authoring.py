"""Preset identity, blank-only creation, rename, real Qt and Settings saves."""

import ast
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.html_security import normalize_html_security_review
from chi_rho_studio.media_library import MediaLibraryError
from chi_rho_studio.named_bakes import named_entries
from chi_rho_studio.named_bake_widgets import NamedBakeFrontPanel
from chi_rho_studio.settings_bake_status import evaluate_bake_status

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
SETTINGS = next(
    n
    for n in ast.walk(TREE)
    if isinstance(n, ast.FunctionDef) and n.name == "_settings_show_media_details"
)


class PresetAuthoringTests(unittest.TestCase):
    def setUp(self):
        from test_named_bakes import NamedBakeTests

        self.case = NamedBakeTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.library = self.case.library
        self.sid = self.case.sid
        source = self.case.named()
        self.identity = source["crs_named_selected_id"]
        self.library.save_named_draft(
            self.sid, "Jerusalem", {"place": "Temple"}, entry_id=self.identity
        )
        self.baked = self.case.bake()
        self.files = self.artifact_bytes(self.baked)

    def artifact_bytes(self, record):
        root = self.library.root / record["source"]["root"]
        return {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.is_file()
        }

    def source(self):
        return self.library.get(self.sid)

    def entries(self):
        return named_entries(self.source())

    def rename(self, name="Temple Mount", values=None):
        return self.library.save_named_draft(
            self.sid, name, values or {"place": "Temple"}, entry_id=self.identity
        )

    def type_name(self, dialog, name):
        dialog.named_bake_combo.setEditText(name)
        dialog.named_bake_combo.lineEdit().textEdited.emit(name)

    def choose(self, dialog, identity):
        index = dialog.named_bake_combo.findData(identity)
        self.assertGreaterEqual(index, 0)
        dialog.named_bake_combo.setCurrentIndex(index)
        dialog.named_bake_combo.activated.emit(index)

    def settings_save(self):
        """Run the production nested callback against the real MediaLibrary."""
        owner = SimpleNamespace(
            _settings_media_source_writable=lambda _: True,
            _refresh_settings_media_results=lambda *a, **kw: None,
            _refresh_settings_media_dependents=lambda *a: None,
            settings_media_status=SimpleNamespace(setText=lambda _: None),
            translator=TranslationManager(ROOT / "locales"),
        )
        namespace = dict(
            self=owner,
            library=self.library,
            source_key="host",
            checked=set(),
            MediaLibraryError=MediaLibraryError,
            QMessageBox=QMessageBox,
            normalize_html_security_review=normalize_html_security_review,
        )
        callback = next(
            n
            for n in SETTINGS.body
            if isinstance(n, ast.FunctionDef) and n.name == "save_current"
        )
        exec(
            compile(
                ast.fix_missing_locations(ast.Module(body=[callback], type_ignores=[])),
                "<production Settings save>",
                "exec",
            ),
            namespace,
        )
        return lambda values: namespace["save_current"](self.sid, values)

    def front(self):
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner._media_selected = lambda *_: None
        self.addCleanup(owner.close)
        return owner, NamedBakeFrontPanel(owner)

    def assert_original_artifact(self):
        record = self.library.get(self.baked["id"])
        self.assertEqual(record["crs_scene_bake"], self.baked["crs_scene_bake"])
        self.assertEqual(
            record["package_checksum_sha256"], self.baked["package_checksum_sha256"]
        )
        self.assertEqual(self.artifact_bytes(record), self.files)

    def test_rename_keeps_identity_revision_bytes_status_and_recall(self):
        reference = self.library.named_recall_reference(self.baked)
        self.rename()
        self.library.reload()
        self.assertEqual(self.source()["crs_named_selected_id"], self.identity)
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(self.entries()[0]["name"], "Temple Mount")
        self.assertEqual(self.entries()[0]["baked_media_id"], self.baked["id"])
        self.assert_original_artifact()
        self.assertEqual(evaluate_bake_status(self.case.status()), "current")
        recalled = self.library.resolve_recall_record(reference)
        self.assertEqual(recalled["id"], self.baked["id"])
        self.assertEqual(recalled["title"], "Bible Maps-Temple Mount")
        _, panel = self.front()
        front = panel.resolve(self.source(), self.library, "host")
        self.assertEqual(front["title"], recalled["title"])
        self.assertEqual(panel.combo.currentData(), self.identity)

    def test_rename_conflict_and_new_conflict_never_merge(self):
        self.case.save("Galilee", "Sea")
        before = copy.deepcopy(self.library._items)
        index = self.library.index_path.read_bytes()
        for identity in (self.identity, ""):
            with self.subTest(identity=identity), self.assertRaisesRegex(
                MediaLibraryError, "already exists"
            ):
                self.library.save_named_draft(
                    self.sid, " GALILEE ", {"place": "Wrong"}, entry_id=identity
                )
            self.assertEqual(self.library._items, before)
            self.assertEqual(self.library.index_path.read_bytes(), index)
        self.assert_original_artifact()

    def test_unicode_and_case_only_rename_update_same_preset(self):
        self.rename("Café")
        self.rename("CAFE\u0301")
        self.assertEqual(self.entries()[0]["name"], "CAFÉ")
        self.assertEqual(self.entries()[0]["id"], self.identity)
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(evaluate_bake_status(self.case.status()), "current")

    def test_removed_identity_cannot_be_recreated_by_rename(self):
        self.library.remove_named_bake(
            self.sid, self.identity, retain_revision_ids=set()
        )
        before = self.library.index_path.read_bytes()
        with self.assertRaisesRegex(MediaLibraryError, "unavailable"):
            self.rename()
        self.assertEqual(self.library.index_path.read_bytes(), before)
        self.assertEqual(self.entries(), [])

    def test_failed_rename_rolls_back_source_and_baked_display_metadata(self):
        before = copy.deepcopy(self.library._items)
        index = self.library.index_path.read_bytes()
        with patch.object(self.library, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.rename()
        self.assertEqual(self.library._items, before)
        self.assertEqual(self.library.index_path.read_bytes(), index)
        self.assert_original_artifact()

    def test_rename_does_not_hide_stale_settings_or_modify_other_preset(self):
        other = self.case.save("Galilee", "Sea")
        other_bake = self.case.bake()
        self.rename(values={"place": "Changed"})
        statuses = {
            v.visible_id: evaluate_bake_status(v) for v in self.case.status().variants
        }
        self.assertEqual(statuses[self.identity], "stale")
        self.assertEqual(statuses[other["crs_named_selected_id"]], "current")
        self.assertEqual(self.library.get(other_bake["id"]), other_bake)
        self.assert_original_artifact()

    def test_unbaked_preset_can_be_renamed_without_creating_artifact(self):
        draft = self.case.save("Unbaked", "Draft")
        identity = draft["crs_named_selected_id"]
        self.library.save_named_draft(
            self.sid, "Renamed draft", {"place": "Draft"}, entry_id=identity
        )
        entry = next(e for e in self.entries() if e["id"] == identity)
        self.assertEqual(entry["baked_media_id"], "")
        self.assertEqual(entry["name"], "Renamed draft")
        self.assertEqual(len(self.entries()), 2)

    def test_adopted_legacy_bake_is_renamed_without_republishing(self):
        source = self.library.import_html(
            self.case.root / "package" / "index.html", "Legacy"
        )
        from chi_rho_studio.html_scene_publish import bake_html_scene_media
        from chi_rho_studio.settings_bake_status import BakeStatusRequest

        legacy = bake_html_scene_media(
            self.library, source["id"], user_assets_dir=self.case.assets
        )
        content = self.artifact_bytes(legacy)
        source = self.library.ensure_named_bakes(source["id"])
        identity = source["crs_named_selected_id"]
        updated = self.library.save_named_draft(
            source["id"],
            "Legacy renamed",
            source.get("crs_scene_values", {}),
            entry_id=identity,
        )
        self.assertEqual(updated["crs_scene_baked_media_id"], legacy["id"])
        record = self.library.get(legacy["id"])
        self.assertEqual(record["title"], "Legacy-Legacy renamed")
        self.assertEqual(self.artifact_bytes(record), content)
        request = BakeStatusRequest.capture(
            source["id"], self.library, updated, user_assets_dir=self.case.assets
        )
        self.assertEqual(evaluate_bake_status(request), "current")
        self.assertEqual(
            self.library.resolve_recall_record(legacy["id"])["id"], legacy["id"]
        )

    def test_package_without_controls_supports_preset_rename(self):
        import json
        from chi_rho_studio.html_scene_publish import bake_html_scene_media

        package = self.case.root / "static"
        package.mkdir()
        (package / "index.html").write_text("<html><body>Static</body></html>")
        manifest = {**self.case.manifest, "controls": []}
        (package / "crs-scene.json").write_text(json.dumps(manifest))
        source = self.library.import_html(package / "index.html", "Static")
        source = self.library.ensure_named_bakes(source["id"])
        identity = source["crs_named_selected_id"]
        baked = bake_html_scene_media(
            self.library, source["id"], user_assets_dir=self.case.assets
        )
        content = self.artifact_bytes(baked)
        updated = self.library.save_named_draft(
            source["id"], "Sunday", {}, entry_id=identity
        )
        self.assertEqual(updated["crs_named_selected_id"], identity)
        self.assertEqual(updated["crs_scene_baked_media_id"], baked["id"])
        self.assertEqual(self.library.get(baked["id"])["title"], "Static-Sunday")
        self.assertEqual(self.artifact_bytes(baked), content)

    def test_existing_queue_keeps_its_label_and_next_take_uses_renamed_label(self):
        owner, panel = self.front()
        owner.queue = [
            {
                "type": "media",
                "media_id": self.baked["id"],
                "reference": "Bible Maps-Jerusalem",
            }
        ]
        owner._media_queue_editor_row = 0
        owner._media_queue_editor_media_id = self.baked["id"]
        self.rename()
        queued = panel.resolve(self.source(), self.library, "host")
        self.assertEqual(queued["title"], "Bible Maps-Jerusalem")
        self.assertEqual(queued["id"], self.baked["id"])
        owner._media_queue_editor_row = -1
        future = panel.resolve(self.source(), self.library, "host")
        self.assertEqual(future["title"], "Bible Maps-Temple Mount")
        self.assertEqual(future["id"], queued["id"])
        self.assert_original_artifact()

    def test_save_button_renames_existing_preset_through_production_callback(self):
        dialog = self.case.dialog()
        save = self.settings_save()
        calls = []
        dialog._named_save_callback = lambda values: calls.append(values) or save(
            values
        )
        self.type_name(dialog, "Temple Mount")
        dialog._finish(int(QDialog.DialogCode.Accepted))
        self.assertTrue(dialog._named_saved_on_finish)
        self.assertEqual(calls[0]["named_bake_id"], self.identity)
        self.assertEqual(self.entries()[0]["name"], "Temple Mount")
        self.assertEqual(len(self.entries()), 1)
        self.assert_original_artifact()

    def test_close_and_x_discard_unsaved_rename_and_controls(self):
        for action in ("reject", "close"):
            with self.subTest(action=action):
                dialog = self.case.dialog()
                before = self.library.index_path.read_bytes()
                self.type_name(dialog, "Discard rename")
                dialog.scene_control_editors["place"][1].setText("Discard settings")
                getattr(dialog, action)()
                self.assertEqual(self.library.index_path.read_bytes(), before)

    def test_switch_saves_outgoing_rename_using_original_identity(self):
        other = self.case.save("Galilee", "Sea")
        self.library.select_named_bake(self.sid, self.identity)
        dialog = self.case.dialog()
        dialog._named_save_callback = self.settings_save()
        self.type_name(dialog, "Temple Mount")
        dialog.scene_control_editors["place"][1].setText("Saved outgoing")
        self.choose(dialog, other["crs_named_selected_id"])
        self.assertEqual(dialog.named_bake_combo.currentText(), "Galilee")
        entry = next(e for e in self.entries() if e["id"] == self.identity)
        self.assertEqual(entry["name"], "Temple Mount")
        self.assertEqual(entry["values"], {"place": "Saved outgoing"})
        self.assertEqual(len(self.entries()), 2)

    def test_blank_saves_rename_then_starts_from_declared_defaults(self):
        dialog = self.case.dialog()
        dialog._named_save_callback = self.settings_save()
        self.type_name(dialog, "Temple Mount")
        self.choose(dialog, "")
        self.assertEqual(self.entries()[0]["name"], "Temple Mount")
        self.assertEqual(dialog.named_bake_combo.currentText(), "")
        self.assertEqual(dialog.scene_control_editors["place"][1].text(), "Overview")
        self.assertFalse(dialog.named_bake_remove.isEnabled())

    def test_blank_new_save_is_committed_once_in_the_settings_accept_path(self):
        dialog = self.case.dialog()
        save = self.settings_save()
        calls = []
        callback = lambda values: calls.append(copy.deepcopy(values)) or save(values)
        dialog._named_save_callback = callback
        self.choose(dialog, "")
        calls.clear()
        self.type_name(dialog, "Mount of Olives")
        dialog._finish(int(QDialog.DialogCode.Accepted))
        # Exercise the real enclosing accept guard as well as _finish. The
        # second create must be skipped, rather than reported as a duplicate.
        guard = next(
            n
            for n in SETTINGS.body
            if isinstance(n, ast.If) and "_named_saved_on_finish" in ast.unparse(n.test)
        )
        namespace = dict(
            result=int(QDialog.DialogCode.Accepted),
            QDialog=QDialog,
            dialog=dialog,
            state={"media_id": self.sid},
            save_current=lambda _, values: callback(values),
        )
        exec(
            compile(
                ast.fix_missing_locations(ast.Module(body=[guard], type_ignores=[])),
                "<production Settings accept>",
                "exec",
            ),
            namespace,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["named_bake_id"], "")
        self.assertEqual(len(self.entries()), 2)
        created = next(e for e in self.entries() if e["name"] == "Mount of Olives")
        self.assertNotEqual(created["id"], self.identity)
        self.assertEqual(created["values"], {"place": "Overview"})
        self.assertEqual(created["baked_media_id"], "")
        self.assert_original_artifact()

    def test_blank_new_bake_publishes_separate_preset(self):
        dialog = self.case.dialog()
        self.choose(dialog, "")
        self.type_name(dialog, "Mount of Olives")
        dialog.scene_control_editors["place"][1].setText("Olives")
        dialog._bake_scene()
        created = next(e for e in self.entries() if e["name"] == "Mount of Olives")
        self.assertNotEqual(created["id"], self.identity)
        self.assertNotEqual(created["baked_media_id"], self.baked["id"])
        self.assertEqual(
            self.library.get(created["baked_media_id"])["crs_scene_bake"]["controls"],
            {"place": "Olives"},
        )
        self.assertEqual(len(self.entries()), 2)
        self.assert_original_artifact()

    def test_duplicate_rename_blocks_save_bake_and_switch_without_writes(self):
        other = self.case.save("Galilee", "Sea")
        self.library.select_named_bake(self.sid, self.identity)
        dialog = self.case.dialog()
        calls = []
        dialog._named_save_callback = lambda values: calls.append(values) or True
        before = self.library.index_path.read_bytes()
        self.type_name(dialog, " galilee ")
        dialog._finish(1)
        dialog._bake_scene()
        self.choose(dialog, other["crs_named_selected_id"])
        self.assertEqual(calls, [])
        self.assertEqual(self.library.index_path.read_bytes(), before)
        self.assertEqual(
            dialog.validation_label.text(), "A preset with this name already exists."
        )
        self.assertEqual(dialog.media["crs_named_selected_id"], self.identity)
        self.assertEqual(dialog.named_bake_combo.currentText(), " galilee ")

    def test_blank_new_duplicate_never_overwrites_existing_preset(self):
        dialog = self.case.dialog()
        self.choose(dialog, "")
        before = self.library.index_path.read_bytes()
        self.type_name(dialog, "JERUSALEM")
        dialog.scene_control_editors["place"][1].setText("Must not overwrite")
        dialog._finish(1)
        dialog._bake_scene()
        self.assertEqual(self.library.index_path.read_bytes(), before)
        self.assertEqual(self.entries()[0]["values"], {"place": "Temple"})

    def test_rename_only_keeps_ready_button_and_control_edit_still_needs_rebake(self):
        dialog = self.case.dialog()
        self.type_name(dialog, "Temple Mount")
        self.assertEqual(dialog.bake_scene_button.text(), "Baked ✓")
        self.assertFalse(dialog.named_bake_combo.warning_action.isVisible())
        dialog.scene_control_editors["place"][1].setText("Changed")
        dialog._refresh_scene_bake_state(refresh_status=False)
        self.assertEqual(dialog.bake_scene_button.text(), "Re-Bake Scene")
        self.assertTrue(dialog.named_bake_combo.warning_action.isVisible())

    def test_rename_and_rebake_publish_same_preset_with_new_revision(self):
        dialog = self.case.dialog()
        self.type_name(dialog, "Temple Mount")
        dialog.scene_control_editors["place"][1].setText("Changed")
        dialog._bake_scene()
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(self.entries()[0]["id"], self.identity)
        self.assertEqual(self.entries()[0]["name"], "Temple Mount")
        self.assertNotEqual(self.entries()[0]["baked_media_id"], self.baked["id"])
        self.assert_original_artifact()

    def test_prev_next_saves_rename_without_creating_another_preset(self):
        dialog = self.case.dialog()
        callback = self.settings_save()
        dialog.navigation_callback = lambda direction, values: callback(values) and None
        self.type_name(dialog, "Temple Mount")
        dialog._navigate(1)
        self.assertEqual(len(self.entries()), 1)
        self.assertEqual(self.entries()[0]["name"], "Temple Mount")
        self.assertEqual(evaluate_bake_status(self.case.status()), "current")

    def test_production_conflict_does_not_partially_rename_package(self):
        self.case.save("Galilee", "Sea")
        before = self.library.index_path.read_bytes()
        with patch.object(QMessageBox, "warning"):
            saved = self.settings_save()(
                {
                    "title": "Must not change",
                    "named_bake_name": "Galilee",
                    "named_bake_id": self.identity,
                    "scene_control_values": {"place": "Wrong"},
                }
            )
        self.assertFalse(saved)
        self.assertEqual(self.library.index_path.read_bytes(), before)

    def test_labels_and_duplicate_validation_in_english_and_russian(self):
        self.case.save("Galilee", "Sea")
        self.library.select_named_bake(self.sid, self.identity)
        for language, expected in (("en-US", "Presets"), ("ru-RU", "Предустановки")):
            with self.subTest(language=language):
                translator = TranslationManager(ROOT / "locales")
                translator.set_locale(language)
                from chi_rho_studio.main_window import MediaDetailsDialog

                localized = MediaDetailsDialog(
                    self.source(),
                    kind_name="CRS HTML",
                    managed_path="index.html",
                    absolute_path=str(self.library.source_path(self.sid)),
                    file_status="Ready",
                    translator=translator,
                    named_bake_library=self.library,
                )
                self.addCleanup(localized.close)
                self.addCleanup(localized.deleteLater)
                self.assertEqual(localized.named_bake_combo.accessibleName(), expected)
                self.assertEqual(
                    localized.named_bake_widget.layout()
                    .labelForField(localized.named_bake_combo)
                    .text(),
                    expected,
                )
                self.type_name(localized, "Galilee")
                self.assertFalse(localized._named_validate())
                self.assertEqual(
                    localized.validation_label.text(),
                    translator.tr("media.preset_name_exists"),
                )


if __name__ == "__main__":
    unittest.main()
