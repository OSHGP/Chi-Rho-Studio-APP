"""Named draft isolation, immutable publication, portability and real Qt editors."""

import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QListWidget,
    QListWidgetItem,
    QDialog,
)
from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError
from chi_rho_studio.html_scene_manifest import CRS_SCENE_SCHEMA, CRS_SCENE_VERSION
from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.settings_bake_status import BakeStatusRequest, evaluate_bake_status
from chi_rho_studio.named_bakes import named_entries, named_projection
from chi_rho_studio.named_bake_widgets import NamedBakeFrontPanel
from chi_rho_studio.media_bake_indicator import BAKE_WARNING_ROLE
from chi_rho_studio.main_window import MainWindow, MediaDetailsDialog
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.service_plans import save_service_plan, load_service_plan
from chi_rho_studio.html_package_updates import HtmlPackageUpdate

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])


class NamedBakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.library = MediaLibrary(self.root / "library")
        self.assets = self.root / "assets"
        self.assets.mkdir()
        package = self.root / "package"
        package.mkdir()
        (package / "index.html").write_text(
            "<!doctype html><html><body><h1>Map</h1></body></html>"
        )
        self.manifest = {
            "schema": CRS_SCENE_SCHEMA,
            "version": CRS_SCENE_VERSION,
            "uses": [],
            "package_id": "org.example.maps",
            "package_version": "1.0.0",
            "controls": [{"id": "place", "type": "text", "default": "Overview"}],
        }
        (package / "crs-scene.json").write_text(json.dumps(self.manifest))
        self.source = self.library.import_html(package / "index.html", "Bible Maps")
        self.sid = self.source["id"]

    def named(self):
        return self.library.ensure_named_bakes(self.sid)

    def save(self, name, value):
        return self.library.save_named_draft(self.sid, name, {"place": value})

    def bake(self):
        return bake_html_scene_media(
            self.library, self.sid, user_assets_dir=self.assets
        )

    def status(self):
        return BakeStatusRequest.capture(
            self.sid,
            self.library,
            self.library.get(self.sid),
            user_assets_dir=self.assets,
        )

    def test_legacy_adoption_preserves_baked_bytes_and_references(self):
        first = self.bake()
        path = self.library.source_path(first)
        original = path.read_bytes()
        adopted = self.named()
        self.assertEqual(adopted["crs_named_bakes"][0]["name"], "View 1")
        self.assertEqual(adopted["crs_named_bakes"][0]["baked_media_id"], first["id"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.library.editable_source_for(first["id"])["id"], self.sid)
        self.library.reload()
        self.assertEqual(self.library.get(self.sid), adopted)

    def test_named_drafts_are_independent_and_survive_reload(self):
        jerusalem = self.save("Jerusalem", "Temple")
        jid = jerusalem["crs_named_selected_id"]
        galilee = self.save("Galilee", "Sea")
        gid = galilee["crs_named_selected_id"]
        self.assertNotEqual(jid, gid)
        self.library.reload()
        self.assertEqual(
            self.library.select_named_bake(self.sid, jid)["crs_scene_values"],
            {"place": "Temple"},
        )
        self.assertEqual(
            self.library.select_named_bake(self.sid, gid)["crs_scene_values"],
            {"place": "Sea"},
        )
        self.assertEqual(self.library.list_presentation_items(), [])

    def test_name_validation_and_casefold_duplicate_target(self):
        source = self.save(" ירושלים ", "A")
        identity = source["crs_named_selected_id"]
        self.assertEqual(self.save("ירושלים", "B")["crs_named_selected_id"], identity)
        source = self.save("Jerusalem", "C")
        identity = source["crs_named_selected_id"]
        self.assertEqual(self.save("JERUSALEM", "D")["crs_named_selected_id"], identity)
        original = self.library.index_path.read_bytes()
        for name in ("", "  ", "\n", "a\x00b", "a" * 121):
            with self.subTest(name=name), self.assertRaises(MediaLibraryError):
                self.save(name, "X")
        self.assertEqual(self.library.index_path.read_bytes(), original)

    def test_named_scene_without_controls_can_save_and_bake(self):
        package = self.root / "no-controls"
        package.mkdir()
        (package / "index.html").write_text(
            "<!doctype html><html><body>Static</body></html>"
        )
        manifest = copy.deepcopy(self.manifest)
        manifest["controls"] = []
        (package / "crs-scene.json").write_text(json.dumps(manifest))
        source = self.library.import_html(package / "index.html", "Static package")
        saved = self.library.save_named_draft(source["id"], "Static version", {})
        baked = bake_html_scene_media(
            self.library, saved["id"], user_assets_dir=self.assets
        )
        self.assertEqual(baked["title"], "Static package-Static version")
        self.assertEqual(baked["crs_scene_bake"]["controls"], {})

    def test_russian_default_name_is_localized_without_renaming_user_content(self):
        source = self.library.ensure_named_bakes(self.sid, default_name="Вид 1")
        self.assertEqual(source["crs_named_bakes"][0]["name"], "Вид 1")
        self.save("Jerusalem", "A")
        dialog = self.dialog()
        self.assertEqual(dialog.named_bake_combo.currentText(), "Jerusalem")

    def test_rebake_keeps_old_revision_and_other_name(self):
        self.save("Jerusalem", "A")
        old = self.bake()
        old_bytes = self.library.source_path(old).read_bytes()
        self.save("Galilee", "B")
        other = self.bake()
        self.save("Jerusalem", "C")
        new = self.bake()
        self.assertNotEqual(old["id"], new["id"])
        self.assertEqual(self.library.source_path(old).read_bytes(), old_bytes)
        self.assertEqual(
            self.library.get(other["id"])["crs_scene_bake"]["controls"], {"place": "B"}
        )
        self.assertEqual(new["crs_scene_bake"]["controls"], {"place": "C"})
        self.assertEqual(len(self.library.list_front_media_items()), 1)
        self.assertEqual(len(self.library.list_settings_items()), 1)
        self.assertEqual(len(self.library.list_presentation_items()), 2)

    def test_failed_publication_preserves_previous_artifact_and_index(self):
        self.save("Jerusalem", "A")
        old = self.bake()
        self.save("Jerusalem", "B")
        before = self.library.index_path.read_bytes()
        records = copy.deepcopy(self.library._items)
        directories = set(self.library.items_root.iterdir())
        with patch.object(self.library, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.bake()
        self.assertEqual(self.library._items, records)
        self.assertEqual(self.library.index_path.read_bytes(), before)
        self.assertEqual(set(self.library.items_root.iterdir()), directories)
        self.assertTrue(self.library.source_path(old).is_file())

    def test_failed_draft_save_is_atomic(self):
        self.save("Jerusalem", "A")
        before = self.library.get(self.sid)
        index = self.library.index_path.read_bytes()
        with patch.object(self.library, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.save("Galilee", "B")
        self.assertEqual(self.library.get(self.sid), before)
        self.assertEqual(self.library.index_path.read_bytes(), index)

    def test_each_badge_and_aggregate_status(self):
        self.named()
        self.bake()
        self.save("Jerusalem", "A")
        self.bake()
        request = self.status()
        self.assertEqual(evaluate_bake_status(request), "current")
        selected = self.library.get(self.sid)["crs_named_selected_id"]
        self.save("Jerusalem", "Changed")
        request = self.status()
        statuses = {v.visible_id: evaluate_bake_status(v) for v in request.variants}
        self.assertEqual(statuses[selected], "stale")
        self.assertEqual(evaluate_bake_status(request), "stale")
        self.assertIn("current", statuses.values())
        self.bake()
        self.assertEqual(evaluate_bake_status(self.status()), "current")

    def test_removing_last_bake_keeps_package_and_old_queue_asset(self):
        source = self.named()
        old = self.bake()
        source = self.library.remove_named_bake(
            self.sid, source["crs_named_selected_id"]
        )
        self.assertEqual(source["crs_named_bakes"], [])
        self.assertEqual(source["crs_scene_baked_media_id"], "")
        self.assertEqual(len(self.library.list_settings_items()), 1)
        self.assertEqual(len(self.library.list_front_media_items()), 1)
        self.assertEqual(self.library.list_presentation_items(), [])
        self.assertTrue(self.library.source_path(old).is_file())
        self.assertTrue(self.library.source_path(self.sid).is_file())
        self.save("New", "B")
        self.assertTrue(self.bake())

    def test_stable_recall_follows_name_independently_of_selection(self):
        self.save("Jerusalem", "A")
        old = self.bake()
        reference = self.library.named_recall_reference(old)
        self.save("Jerusalem", "B")
        new = self.bake()
        self.save("Galilee", "C")
        self.bake()
        self.assertEqual(self.library.resolve_recall_record(reference)["id"], new["id"])
        self.assertEqual(self.library.resolve_recall_record(old["id"])["id"], new["id"])
        jid = next(
            e["id"]
            for e in named_entries(self.library.get(self.sid))
            if e["name"] == "Jerusalem"
        )
        self.library.remove_named_bake(self.sid, jid)
        self.assertIsNone(self.library.resolve_recall_record(reference))
        self.assertIsNone(self.library.resolve_recall_record(old["id"]))

    def test_plan_keeps_exact_removed_revision_as_ordinary_html(self):
        source = self.save("Jerusalem", "A")
        old = self.bake()
        old_bytes = self.library.source_path(old).read_bytes()
        queue = [
            {
                "type": "media",
                "media_kind": "html",
                "media_id": old["id"],
                "reference": "Bible Maps-Jerusalem",
                "source_snapshot": old["source"],
                "html_url": self.library.source_url(old),
            }
        ]
        self.save("Jerusalem", "B")
        self.bake()
        self.library.remove_named_bake(self.sid, source["crs_named_selected_id"])
        plan = self.root / "test.chirho"
        save_service_plan(
            plan,
            name="Test",
            queue=queue,
            app_version="0.15.1jp",
            media_library=self.library,
        )
        destination = MediaLibrary(self.root / "destination")
        loaded = load_service_plan(plan, media_library=destination)
        item = loaded["queue"][0]
        record = destination.get(item["media_id"])
        self.assertEqual(destination.source_path(record).read_bytes(), old_bytes)
        self.assertNotIn("crs_scene_manifest", record)
        self.assertEqual(record["crs_scene_bake"]["controls"], {"place": "A"})
        self.assertEqual(destination.list_settings_items()[0]["id"], record["id"])

    def test_package_update_migrates_every_named_draft(self):
        self.save("Jerusalem", "A")
        self.bake()
        self.save("Galilee", "B")
        self.bake()
        incoming = copy.deepcopy(self.manifest)
        incoming["package_version"] = "1.0.1"
        incoming["controls"].append(
            {"id": "extra", "type": "text", "default": "Default"}
        )
        archive = self.root / "update.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("crs-scene.json", json.dumps(incoming))
            z.writestr("index.html", "<!doctype html><html><body>New</body></html>")
        update = HtmlPackageUpdate(self.library, archive)
        self.addCleanup(update.close)
        candidate = update.candidates()[0]
        self.assertFalse(candidate.error)
        update.apply([candidate], allow_association=True, allow_resets=True)
        entries = named_entries(self.library.get(self.sid))
        self.assertEqual(
            {e["name"]: e["values"]["place"] for e in entries if e["name"] != "View 1"},
            {"Jerusalem": "A", "Galilee": "B"},
        )
        self.assertTrue(all(e["values"]["extra"] == "Default" for e in entries))
        self.assertEqual(evaluate_bake_status(self.status()), "stale")

    def test_logical_package_owns_all_revision_dependencies(self):
        self.save("Jerusalem", "A")
        first = self.bake()
        self.save("Jerusalem", "B")
        second = self.bake()
        self.assertIn(first["id"], self.library.logical_item_ids(second["id"]))
        self.assertIn(second["id"], self.library.logical_item_ids(self.sid))
        self.library.rename_logical_item(self.sid, "Maps")
        self.assertEqual(self.library.get(self.sid)["title"], "Maps")
        self.assertEqual(self.library.get(second["id"])["title"], "Maps-Jerusalem")

    def test_detached_ownership_accepts_complete_named_revision_group(self):
        from types import SimpleNamespace

        self.save("Jerusalem", "A")
        first = self.bake()
        self.save("Jerusalem", "B")
        self.bake()
        records = {
            key: self.library.get(key)
            for key in self.library.logical_item_ids(self.sid)
        }
        owner = SimpleNamespace(media_library=self.library)
        normalized = MainWindow._validated_detached_media_records(
            owner, self.sid, records
        )
        self.assertEqual(set(normalized), set(records))
        records.pop(first["id"])
        with self.assertRaises(MediaLibraryError):
            MainWindow._validated_detached_media_records(owner, self.sid, records)

    def dialog(self, *, read_only=False, fail_save=False):
        def save(values):
            if fail_save:
                return False
            self.library.save_named_draft(
                self.sid,
                values["named_bake_name"],
                values["scene_control_values"],
                entry_id=values.get("named_bake_id"),
            )
            return True

        def bake(media, values):
            if not save(values):
                return None
            self.bake()
            return self.library.get(self.sid)

        dialog = MediaDetailsDialog(
            self.library.get(self.sid),
            kind_name="CRS HTML",
            managed_path="index.html",
            absolute_path=str(self.library.source_path(self.sid)),
            file_status="Ready",
            translator=TranslationManager(ROOT / "locales"),
            named_bake_library=self.library if not read_only else None,
            named_bake_save_callback=save,
            scene_bake_status_provider=lambda _: evaluate_bake_status(self.status()),
            scene_bake_callback=bake,
            read_only=read_only,
        )
        self.addCleanup(dialog.close)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_real_editor_switch_saves_outgoing_and_close_discards_current(self):
        a = self.save("Jerusalem", "A")
        aid = a["crs_named_selected_id"]
        b = self.save("Galilee", "B")
        dialog = self.dialog()
        dialog.scene_control_editors["place"][1].setText("B saved on switch")
        dialog.named_bake_combo.setCurrentIndex(dialog.named_bake_combo.findData(aid))
        dialog.named_bake_combo.activated.emit(dialog.named_bake_combo.currentIndex())
        self.assertEqual(dialog.scene_control_editors["place"][1].text(), "A")
        dialog.scene_control_editors["place"][1].setText("Discard this")
        dialog.reject()
        entries = {
            e["name"]: e["values"].get("place", "Overview")
            for e in named_entries(self.library.get(self.sid))
        }
        self.assertEqual(entries["Jerusalem"], "A")
        self.assertEqual(entries["Galilee"], "B saved on switch")

    def test_real_editor_typing_new_name_is_not_saved_on_focus_loss_or_close(self):
        self.named()
        dialog = self.dialog()
        before = self.library.index_path.read_bytes()
        dialog.named_bake_combo.setEditText("New name")
        dialog.named_bake_combo.lineEdit().textEdited.emit("New name")
        dialog.name_entry.setFocus()
        APP.processEvents()
        dialog.close()
        self.assertEqual(self.library.index_path.read_bytes(), before)

    def test_real_editor_bake_uses_typed_name_and_current_values(self):
        self.named()
        dialog = self.dialog()
        dialog.named_bake_combo.setEditText("Temple Mount")
        dialog.named_bake_combo.lineEdit().textEdited.emit("Temple Mount")
        dialog.scene_control_editors["place"][1].setText("Temple")
        dialog._bake_scene()
        source = self.library.get(self.sid)
        entry = next(e for e in named_entries(source) if e["name"] == "Temple Mount")
        self.assertEqual(
            self.library.get(entry["baked_media_id"])["crs_scene_bake"]["controls"],
            {"place": "Temple"},
        )
        self.assertEqual(dialog.named_bake_combo.currentText(), "Temple Mount")

    def test_failed_switch_leaves_current_editor_and_selected_name(self):
        a = self.save("Jerusalem", "A")
        self.save("Galilee", "B")
        dialog = self.dialog(fail_save=True)
        dialog.scene_control_editors["place"][1].setText("Unsaved")
        dialog.named_bake_combo.setCurrentIndex(
            dialog.named_bake_combo.findData(a["crs_named_selected_id"])
        )
        dialog.named_bake_combo.activated.emit(dialog.named_bake_combo.currentIndex())
        self.assertEqual(dialog.named_bake_combo.currentText(), "Galilee")
        self.assertEqual(dialog.scene_control_editors["place"][1].text(), "Unsaved")

    def test_read_only_dialog_does_not_adopt_or_mutate_host(self):
        before = self.library.index_path.read_bytes()
        dialog = self.dialog(read_only=True)
        self.assertTrue(dialog.named_bake_widget.isHidden())
        dialog._bake_scene()
        dialog._finish(1)
        self.assertEqual(self.library.index_path.read_bytes(), before)

    def test_front_selector_uses_selected_artifact_and_retains_choice(self):
        a = self.save("Jerusalem", "A")
        first = self.bake()
        b = self.save("Galilee", "B")
        second = self.bake()
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner._media_selected = lambda *_: None
        panel = NamedBakeFrontPanel(owner)
        self.addCleanup(owner.close)
        source = self.library.get(self.sid)
        record = panel.resolve(source, self.library, "host")
        self.assertEqual(record["id"], second["id"])
        index = panel.combo.findData(a["crs_named_selected_id"])
        panel.combo.setCurrentIndex(index)
        panel._activated(index)
        self.assertEqual(panel.resolve(source, self.library, "host")["id"], first["id"])
        panel.resolve(first, self.library, "host")
        self.assertEqual(panel.resolve(source, self.library, "host")["id"], first["id"])
        panel.apply_statuses({self.sid + "::" + a["crs_named_selected_id"]: "stale"})
        self.assertTrue(panel.combo.currentData(BAKE_WARNING_ROLE))
        self.assertEqual(
            self.library.get(self.sid)["crs_named_selected_id"],
            b["crs_named_selected_id"],
        )

    def test_remove_reclaims_unreferenced_versions_and_keeps_other_name(self):
        source = self.save("Jerusalem", "A")
        first = self.bake()
        self.save("Jerusalem", "B")
        second = self.bake()
        self.save("Galilee", "C")
        other = self.bake()
        self.library.remove_named_bake(
            self.sid, source["crs_named_selected_id"], retain_revision_ids=set()
        )
        self.assertIsNone(self.library.get(first["id"]))
        self.assertIsNone(self.library.get(second["id"]))
        self.assertFalse(self.library.source_path(first).exists())
        self.assertFalse(self.library.source_path(second).exists())
        self.assertTrue(self.library.source_path(other).is_file())

    def test_remove_unbaked_initial_name_preserves_other_revisions_and_status(self):
        initial = self.named()
        self.save("Jerusalem", "A")
        old = self.bake()
        self.save("Jerusalem", "B")
        latest = self.bake()
        self.save("Galilee", "C")
        other = self.bake()
        artifacts = {
            item["id"]: (
                self.library.get(item["id"]),
                self.library.source_path(item).read_bytes(),
            )
            for item in (old, latest, other)
        }
        self.library.remove_named_bake(
            self.sid, initial["crs_named_selected_id"], retain_revision_ids=set()
        )
        self.library.reload()
        for revision_id, (record, content) in artifacts.items():
            self.assertEqual(self.library.get(revision_id), record)
            self.assertEqual(self.library.source_path(record).read_bytes(), content)
        self.assertEqual(evaluate_bake_status(self.status()), "current")
        self.assertEqual(
            [evaluate_bake_status(v) for v in self.status().variants],
            ["current", "current"],
        )

    def test_remove_newly_baked_initial_name_keeps_earlier_named_bake(self):
        initial = self.named()
        self.save("Jerusalem", "A")
        other = self.bake()
        self.library.select_named_bake(self.sid, initial["crs_named_selected_id"])
        initial_bake = self.bake()
        self.library.remove_named_bake(
            self.sid, initial["crs_named_selected_id"], retain_revision_ids=set()
        )
        self.assertIsNone(self.library.get(initial_bake["id"]))
        self.assertFalse(self.library.source_path(initial_bake).exists())
        self.assertIsNotNone(self.library.get(other["id"]))
        self.assertTrue(self.library.source_path(other).is_file())
        self.assertEqual(evaluate_bake_status(self.status()), "current")

    def test_remove_adopted_legacy_revisions_respects_runtime_dependencies(self):
        for retain_legacy in (False, True):
            with self.subTest(retain_legacy=retain_legacy):
                # A fresh library covers the actual pre-named-bake upgrade.
                self.library = MediaLibrary(self.root / str(retain_legacy))
                source = self.library.import_html(
                    self.root / "package" / "index.html", "Bible Maps"
                )
                self.sid = source["id"]
                legacy = self.bake()
                legacy_bytes = self.library.source_path(legacy).read_bytes()
                initial = self.named()
                self.save("View 1", "Changed")
                replacement = self.bake()
                self.save("Jerusalem", "A")
                other = self.bake()
                self.library.remove_named_bake(
                    self.sid,
                    initial["crs_named_selected_id"],
                    retain_revision_ids={legacy["id"]} if retain_legacy else set(),
                )
                self.library.reload()
                self.assertIsNone(self.library.get(replacement["id"]))
                self.assertFalse(self.library.source_path(replacement).exists())
                if retain_legacy:
                    self.assertEqual(
                        self.library.source_path(legacy).read_bytes(), legacy_bytes
                    )
                    self.assertIsNotNone(self.library.get(legacy["id"]))
                else:
                    self.assertIsNone(self.library.get(legacy["id"]))
                    self.assertFalse(self.library.source_path(legacy).exists())
                self.assertTrue(self.library.source_path(other).is_file())
                self.assertEqual(evaluate_bake_status(self.status()), "current")

    def test_remove_preserves_genuinely_stale_and_unbaked_other_names(self):
        initial = self.named()
        current = self.save("Jerusalem", "A")
        self.bake()
        stale = self.save("Galilee", "B")
        self.bake()
        self.save("Galilee", "Changed")
        unbaked = self.save("Bethlehem", "C")
        self.library.remove_named_bake(
            self.sid, initial["crs_named_selected_id"], retain_revision_ids=set()
        )
        statuses = {
            v.visible_id: evaluate_bake_status(v) for v in self.status().variants
        }
        self.assertEqual(
            statuses,
            {
                current["crs_named_selected_id"]: "current",
                stale["crs_named_selected_id"]: "stale",
                unbaked["crs_named_selected_id"]: "unbaked",
            },
        )
        self.assertEqual(evaluate_bake_status(self.status()), "stale")

    def test_initial_name_remove_button_leaves_remaining_dropdowns_ready(self):
        import time
        from PySide6.QtWidgets import QMessageBox

        initial = self.named()
        self.save("Jerusalem", "A")
        self.bake()
        self.save("Galilee", "B")
        self.bake()
        self.library.select_named_bake(self.sid, initial["crs_named_selected_id"])
        dialog = self.dialog()
        dialog._named_retain_provider = lambda _: set()
        dialog._named_request_provider = lambda _: self.status()
        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            dialog._named_remove()
        deadline = time.monotonic() + 3
        while dialog._named_poll.isActive() and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(0.002)
        self.assertFalse(dialog._named_poll.isActive())
        self.assertEqual(dialog.bake_scene_button.text(), "Baked ✓")
        self.assertFalse(dialog.named_bake_combo.warning_action.isVisible())
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner._media_selected = lambda *_: None
        self.addCleanup(owner.close)
        panel = NamedBakeFrontPanel(owner)
        panel.resolve(self.library.get(self.sid), self.library, "host")
        panel.apply_statuses(
            {
                self.sid + "::" + v.visible_id: evaluate_bake_status(v)
                for v in self.status().variants
            }
        )
        self.assertEqual(panel.combo.count(), 2)
        for combo in (dialog.named_bake_combo, panel.combo):
            for i in range(combo.count()):
                self.assertFalse(combo.itemData(i, BAKE_WARNING_ROLE))

    def test_failed_name_removal_keeps_records_files_and_status(self):
        initial = self.named()
        first = self.bake()
        self.save("Jerusalem", "A")
        other = self.bake()
        records = copy.deepcopy(self.library._items)
        index = self.library.index_path.read_bytes()
        artifacts = {
            i["id"]: self.library.source_path(i).read_bytes() for i in (first, other)
        }
        with patch.object(self.library, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.library.remove_named_bake(
                    self.sid,
                    initial["crs_named_selected_id"],
                    retain_revision_ids=set(),
                )
        self.assertEqual(self.library._items, records)
        self.assertEqual(self.library.index_path.read_bytes(), index)
        for revision_id, content in artifacts.items():
            self.assertEqual(
                self.library.source_path(revision_id).read_bytes(), content
            )
        self.assertEqual(evaluate_bake_status(self.status()), "current")

    def test_remove_keeps_only_referenced_versions_of_removed_name(self):
        source = self.save("Jerusalem", "A")
        first = self.bake()
        self.save("Jerusalem", "B")
        second = self.bake()
        self.library.remove_named_bake(
            self.sid, source["crs_named_selected_id"], retain_revision_ids={first["id"]}
        )
        self.assertTrue(self.library.source_path(first).is_file())
        self.assertIsNone(self.library.get(second["id"]))
        self.assertNotIn(
            first["id"], [i["id"] for i in self.library.list_presentation_items()]
        )

    def test_save_button_stores_draft_without_republishing(self):
        self.save("Jerusalem", "A")
        first = self.bake()
        original = self.library.source_path(first).read_bytes()
        dialog = self.dialog()
        dialog.scene_control_editors["place"][1].setText("Saved unbaked")
        dialog._finish(int(QDialog.DialogCode.Accepted))
        self.assertEqual(
            self.library.get(self.sid)["crs_scene_values"], {"place": "Saved unbaked"}
        )
        self.assertEqual(
            self.library.get(self.sid)["crs_scene_baked_media_id"], first["id"]
        )
        self.assertEqual(self.library.source_path(first).read_bytes(), original)

    def test_queue_editor_resolves_prepared_copy_after_rebake_and_remove(self):
        source = self.save("Jerusalem", "A")
        first = self.bake()
        self.save("Jerusalem", "B")
        self.bake()
        owner = QWidget()
        owner.i18n = TranslationManager(ROOT / "locales")
        owner._media_selected = lambda *_: None
        owner.queue = [
            {
                "type": "media",
                "media_id": first["id"],
                "reference": "Bible Maps-Jerusalem",
            }
        ]
        owner._media_queue_editor_row = 0
        owner._media_queue_editor_media_id = first["id"]
        panel = NamedBakeFrontPanel(owner)
        self.addCleanup(owner.close)
        self.assertEqual(
            panel.resolve(self.library.get(self.sid), self.library, "host")["id"],
            first["id"],
        )
        self.library.remove_named_bake(
            self.sid, source["crs_named_selected_id"], retain_revision_ids={first["id"]}
        )
        self.assertEqual(
            panel.resolve(self.library.get(self.sid), self.library, "host")["id"],
            first["id"],
        )

    def test_remove_button_confirms_name_and_reclaims_unused_artifact(self):
        source = self.save("Jerusalem", "A")
        baked = self.bake()
        dialog = self.dialog()
        dialog._named_retain_provider = lambda _: set()
        from PySide6.QtWidgets import QMessageBox

        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ) as question:
            dialog._named_remove()
        self.assertIn("Jerusalem", question.call_args.args[2])
        self.assertIsNone(self.library.get(baked["id"]))
        self.assertNotIn(
            "Jerusalem", [e["name"] for e in named_entries(self.library.get(self.sid))]
        )


if __name__ == "__main__":
    unittest.main()
