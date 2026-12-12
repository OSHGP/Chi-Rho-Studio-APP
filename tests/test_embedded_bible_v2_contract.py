"""Portable Bible coverage through the archive, catalog and actual Qt plan actions."""

import copy
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.service_plans import (
    ORIGINAL_BIBLE_SOURCE,
    PACKAGED_BIBLE_UNAVAILABLE,
    PACKAGED_PARALLEL_BIBLE_UNAVAILABLE,
    ServicePlanError,
    _packaged_bible_fingerprint,
    adopt_packaged_bibles_for_local,
    load_service_plan,
    save_service_plan,
)

SPECIAL = [
    ("ESG", "Greek Esther", 2, 1, 12, "12", "Twelve.", 1),
    ("ESG", "Greek Esther", 2, 1, 12, "12a", r"\w Twelve|strong='H1'\w* addition.", 0),
    ("ESG", "Greek Esther", 2, 1, 13, "13-14", "A bridge.", 0),
    ("ESG", "Greek Esther", 2, 10, 4, "4", "Before verse one.", 1),
    ("ESG", "Greek Esther", 2, 10, 1, "1", "After verse four.", 0),
    ("GEN", "Genesis", 1, 1, 1, "1", "Next source document.", 1),
]
HEBREW = [
    ("ESG", "אסתר", 2, 1, 12, "12", "ראשון", 1),
    ("ESG", "אסתר", 2, 1, 12, "12a", "שני", 0),
    ("GEN", "בראשית", 1, 1, 1, "1", "בראשית", 0),
]


class Fixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.make_db("source")
        self.primary = self.install(self.source, "CPB", SPECIAL, package_checksum="b" * 64)
        self.secondary = self.install(self.source, "WLC", HEBREW, direction="rtl")
        self.item = self.source.passage(self.primary, "ESG", 1, 12, 14)
        self.item.update(type="bible", display_mode="parallel", parallel_source="WLC")
        self.plan = self.write("original", [self.item])

    def make_db(self, name):
        return BibleDatabase(self.root / f"{name}.sqlite")

    def install(self, database, abbreviation, records, **values):
        return database.replace_translation(
            {"abbreviation": abbreviation, **values}, records,
            preserve_source_order=True,
        )

    def write(self, filename, queue, *, db=None, guest=None, presentation=None):
        path = self.root / f"{filename}.chirho"
        save_service_plan(
            path, name=filename, queue=queue, app_version="test",
            media_library=None, bible_database=self.source if db is None else db,
            guest_bible_database=guest, presentation=presentation,
            owner_workspace_id="foreign-owner",
        )
        return path

    def read(self, path=None, **kwargs):
        return load_service_plan(path or self.plan, media_library=None, restore_media=False, **kwargs)

    def assert_translation(self, database, abbreviation, expected, digest, direction="ltr"):
        translation_id = database.translation_id(abbreviation)
        metadata, rows = database.packaged_bible_snapshot(translation_id)
        self.assertEqual(rows, expected)
        self.assertEqual(metadata["direction"], direction)
        self.assertEqual(metadata["content_fingerprint"], digest)
        self.assertEqual(database.translation_fingerprint(translation_id), digest)
        return metadata

    def corrupt(self, edit, *, rehash=True, abbreviation="CPB", source_path=None):
        target = self.root / "rejected.chirho"
        with zipfile.ZipFile(source_path or self.plan) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        manifest = json.loads(members["manifest.json"])
        asset = next(item for item in manifest["bible_assets"] if item["abbreviation"] == abbreviation)
        payload = json.loads(members[asset["archive_path"]])
        edit(payload, asset, manifest)
        if rehash:
            asset["fingerprint_sha256"] = _packaged_bible_fingerprint(payload)
        members[asset["archive_path"]] = json.dumps(payload, ensure_ascii=False).encode()
        members["manifest.json"] = json.dumps(manifest).encode()
        with zipfile.ZipFile(target, "w") as archive:
            for name, body in members.items():
                archive.writestr(name, body)
        return target


class ArchiveTests(Fixture):
    def test_guest_local_and_resave_preserve_raw_rows_and_fingerprints(self):
        primary_digest = self.source.translation_fingerprint(self.primary)
        secondary_digest = self.source.translation_fingerprint(self.secondary)
        guest = self.make_db("guest")
        loaded = self.read(bible_database=guest)
        self.assertEqual(loaded["imported_bibles"], 2)
        self.assertFalse(loaded["warnings"])
        item = loaded["queue"][0]
        self.assertEqual((item["_bible_source"], item["_parallel_bible_source"]), ("guest", "guest"))
        self.assertEqual(item["parallel"]["direction"], "rtl")
        self.assertEqual(self.assert_translation(guest, "CPB", SPECIAL, primary_digest)["package_checksum"], "")
        self.assert_translation(guest, "WLC", HEBREW, secondary_digest, "rtl")

        local = self.make_db("local")
        host_id = self.install(local, "CPB", [(*SPECIAL[0][:6], "Host text.", 0)])
        local_digest = local.translation_fingerprint(host_id)
        self.install(local, "WLC", HEBREW, direction="ltr")
        collected = self.read(collect_bible_assets=True)
        self.assertEqual(len(local.translations()), 2)
        bundle = collected["packaged_bibles"]
        self.assertEqual({asset["schema_version"] for asset in bundle["assets"]}, {2})
        cached_parallel = copy.deepcopy(collected["queue"][0]["parallel"])
        adopt_packaged_bibles_for_local(bundle, collected["queue"], local)
        queue_item = collected["queue"][0]
        target = queue_item["translation"]
        self.assertNotEqual(target, "CPB")
        self.assert_translation(local, target, SPECIAL, primary_digest)
        parallel_target = queue_item["parallel_source"]
        self.assertNotEqual(parallel_target, "WLC")
        self.assert_translation(local, parallel_target, HEBREW, secondary_digest, "rtl")
        self.assertEqual(local.translation_fingerprint(host_id), local_digest)
        self.assertEqual(queue_item["verses"], self.item["verses"])
        self.assertEqual(queue_item["parallel"], cached_parallel)
        adopt_packaged_bibles_for_local(bundle, collected["queue"], local)
        self.assertEqual(len(local.translations()), 4)
        self.assertEqual(queue_item["translation"], target)
        self.assertEqual(self.read(host_bible_database=local)["queue"][0]["translation"], target)

        # A Scripture append can contain Host and Guest editions with the same
        # abbreviation. Both assets survive Save As and another Guest open.
        host_item = local.passage(host_id, "ESG", 1, 12, 12)
        host_item.update(type="bible", _bible_source="host", display_mode="single")
        saved = self.write("saved-as", [host_item, item], db=local, guest=guest)
        reopened = self.make_db("reopened")
        result = self.read(saved, bible_database=reopened)
        self.assertEqual(result["owner_workspace_id"], "foreign-owner")
        first, second = [value["translation"] for value in result["queue"]]
        self.assertNotEqual(first, second)
        self.assert_translation(reopened, second, SPECIAL, primary_digest)
        first_id = reopened.translation_id(first)
        self.assertEqual(reopened.translation_fingerprint(first_id), local_digest)

    def test_manifest_and_record_validation_keep_cached_scripture(self):
        edits = (
            ("archive fingerprint", lambda p, a, m: a.pop("fingerprint_sha256"), False),
            ("ordered Scripture fingerprint", lambda p, a, m: p["verses"].reverse(), True),
            ("repeats ESG 1:12", lambda p, a, m: p["verses"].append(p["verses"][0]), True),
            ("invalid fields", lambda p, a, m: p["verses"][0].__setitem__(4, 2**80), True),
            ("asset version is unsupported", lambda p, a, m: p.update(schema_version=True), True),
            ("asset identifier occurs more than once", lambda p, a, m: m["bible_assets"].append(a), True),
            ("missing from the manifest", lambda p, a, m: m["bible_assets"].remove(a), True),
        )
        for index, (diagnostic, edit, rehash) in enumerate(edits):
            with self.subTest(diagnostic=diagnostic):
                damaged = self.corrupt(edit, rehash=rehash)
                guest = self.make_db(f"bad-guest-{index}")
                restored = self.read(damaged, bible_database=guest)
                self.assertEqual(restored["imported_bibles"], 1)
                self.assertTrue(restored["queue"][0][PACKAGED_BIBLE_UNAVAILABLE])
                self.assertIn(diagnostic, "\n".join(restored["warnings"]))
                self.assertEqual(restored["queue"][0]["verses"], self.item["verses"])

                local = self.make_db(f"bad-local-{index}")
                host_id = self.install(local, "CPB", SPECIAL)
                before = local.packaged_bible_snapshot(host_id)
                collected = self.read(damaged, collect_bible_assets=True)
                with self.assertRaisesRegex(ServicePlanError, diagnostic):
                    adopt_packaged_bibles_for_local(collected["packaged_bibles"], collected["queue"], local)
                self.assertEqual(len(local.translations()), 1)
                self.assertEqual(local.packaged_bible_snapshot(host_id), before)
                ordinary = self.read(damaged, host_bible_database=local)
                self.assertTrue(ordinary["queue"][0][PACKAGED_BIBLE_UNAVAILABLE])

    def test_failed_second_insert_rolls_back_bundle_for_guest_and_local(self):
        for mode in ("guest", "local"):
            with self.subTest(mode=mode):
                target = self.make_db(f"rollback-{mode}")
                host_id = self.install(target, "CPB", [(*SPECIAL[0][:6], "Host.", 0)])
                old = target.packaged_bible_snapshot(host_id)
                store = target._store_translation
                count = 0

                def fail_second(*args):
                    nonlocal count
                    count += 1
                    if count == 2:
                        raise sqlite3.OperationalError("simulated insert interruption")
                    return store(*args)

                with patch.object(target, "_store_translation", side_effect=fail_second):
                    if mode == "guest":
                        result = self.read(bible_database=target)
                        self.assertEqual(result["imported_bibles"], 0)
                        self.assertIn("simulated insert interruption", "\n".join(result["warnings"]))
                        self.assertTrue(result["queue"][0][PACKAGED_BIBLE_UNAVAILABLE])
                        self.assertTrue(result["queue"][0][PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
                    else:
                        result = self.read(collect_bible_assets=True)
                        with self.assertRaisesRegex(sqlite3.OperationalError, "simulated insert interruption"):
                            adopt_packaged_bibles_for_local(result["packaged_bibles"], result["queue"], target)
                self.assertEqual(len(target.translations()), 1)
                self.assertEqual(target.packaged_bible_snapshot(host_id), old)
                if mode == "guest":
                    self.assertEqual(self.read(bible_database=target)["imported_bibles"], 2)
                else:
                    adopt_packaged_bibles_for_local(result["packaged_bibles"], result["queue"], target)
                self.assertEqual(len(target.translations()), 3)

    def test_catalog_staging_compares_content_and_records_only_verified_checksum(self):
        usfm = self.root / "scripture.zip"
        with zipfile.ZipFile(usfm, "w") as archive:
            archive.writestr("esg.usfm", "\\id ESG\n\\c 1\n\\v 12 Twelve.\n\\v 12a Addition.\n\\v 13-14 Bridge.\n")
        source_id = self.source.import_usfm(usfm, {"abbreviation": "DOWNLOAD", "package_checksum": "f" * 64})
        source_item = self.source.passage(source_id, "ESG", 1, 12, 14)
        source_item.update(type="bible", display_mode="single")
        plan = self.write("upstream", [source_item])
        local = self.make_db("staged-local")
        bundle = self.read(plan, collect_bible_assets=True)
        adopt_packaged_bibles_for_local(bundle["packaged_bibles"], bundle["queue"], local)
        adopted = local.translation_id("DOWNLOAD")
        self.assertEqual(local.translation_summary(adopted)["package_checksum"], "")
        original_fingerprint = self.source.translation_fingerprint(source_id)

        def download(url, output, **kwargs):
            with usfm.open("rb") as handle:
                shutil.copyfileobj(handle, output)

        with patch("chi_rho_studio.database.download_to", download):
            catalog_id = local.import_catalog_bible({
                "abbreviation": "DOWNLOAD", "id": "eng-fixture", "downloadable": True,
                "download_url": "https://invalid.example/scripture.zip", "format": "USFM",
            })
        self.assertEqual(catalog_id, adopted)
        self.assertEqual(len(local.translations()), 1)
        self.assertEqual(local.translation_fingerprint(catalog_id), original_fingerprint)
        self.assertNotIn(local.translation_summary(catalog_id)["package_checksum"], ("", "f" * 64))


class DesktopPlanTests(Fixture):
    def setUp(self):
        super().setUp()
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QMessageBox
        from chi_rho_studio.main_window import MainWindow
        from chi_rho_studio.output_server_settings import save_output_server_settings
        from chi_rho_studio.workspace import WorkspaceManager

        self.app = QApplication.instance() or QApplication([])
        warnings = patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok)
        self.warnings = warnings.start()
        self.addCleanup(warnings.stop)
        critical = patch.object(QMessageBox, "critical", return_value=QMessageBox.StandardButton.Ok)
        self.critical = critical.start()
        self.addCleanup(critical.stop)
        manager = WorkspaceManager(self.root / "application")
        paths = manager.open()
        save_output_server_settings(paths.root, {"auto_select_port": True})
        with patch.dict(os.environ, {"CRS_CEF_HELPER": ""}):
            self.window = MainWindow(manager)
        self.addCleanup(self.close_window)
        self.app.processEvents()
        # This contract exercises Scripture output and plan ownership. Queue
        # thumbnail generation has its own CEF tests and needs a native helper.
        self.window.queue_previews_enabled = False
        self.window._show_scrollable_message = lambda *args, **kwargs: None
        self.window._show_foreign_plan_review_notice = lambda *args, **kwargs: None
        self.host_id = self.install(self.window.db, "CPB", [(*SPECIAL[0][:6], "Wrong Host primary.", 0)])
        self.install(self.window.db, "WLC", [(*HEBREW[0][:6], "Wrong Host parallel.", 0)])
        self.host_snapshot = self.window.db.packaged_bible_snapshot(self.host_id)
        self.host_count = len(self.window.db.translations())

    def close_window(self):
        from PySide6.QtCore import QCoreApplication, QEvent

        self.app.processEvents()
        self.window._restart_in_progress = True
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def original_plan(self):
        item = dict(self.item, display_mode="original", parallel_source="ORIGINAL")
        item.update(book_code="GEN", chapter=1, chapter_end=1, verse_start=1, verse_end=1)
        item["verses"] = self.source.passage(self.primary, "GEN", 1, 1, 1)["verses"]
        item["reference"] = "Genesis 1:1"
        return self.write(
            "original-text", [item, {"type": "text", "reference": "Service Note", "verses": []}],
            presentation={"original_text_ot_source": "WLC"},
        )

    def assert_original_state(self):
        state = self.window.state.snapshot()
        self.assertIn("Next source document.", [verse["text"] for verse in state["verses"]])
        self.assertEqual(state["parallel_direction"], "rtl")
        self.assertIn("בראשית", [verse["text"] for verse in state["parallel_verses"]])

    def test_guest_full_and_save_as_keep_cached_scripture_and_order(self):
        self.window._open_guest_service_plan_path(
            self.original_plan(), mode="full", confirm_change=False, ignore_visuals=True,
        )
        self.assertTrue(self.window._is_guest_plan())
        self.assertEqual([item["type"] for item in self.window.queue], ["bible", "text"])
        self.assertEqual(self.window.queue[0][ORIGINAL_BIBLE_SOURCE], "WLC")
        self.assert_original_state()
        self.assertEqual(self.window.db.packaged_bible_snapshot(self.host_id), self.host_snapshot)
        self.assertEqual(len(self.window.db.translations()), self.host_count)
        target = self.root / "guest-save-as.chirho"
        self.assertTrue(self.window._write_current_service_plan(
            target, owner_workspace_id=self.window.guest_owner_workspace_id,
            guest_media_library=self.window.guest_media_library, promote_to_current=False,
        ))
        fresh = self.make_db("guest-save-as")
        result = self.read(target, bible_database=fresh)
        self.assertEqual(result["owner_workspace_id"], "foreign-owner")
        self.assert_translation(fresh, "CPB", SPECIAL, self.source.translation_fingerprint(self.primary))

    def test_guest_scripture_then_local_preserves_the_host_queue_and_both_directions(self):
        path = self.original_plan()
        note = {"type": "text", "reference": "Host only", "verses": []}
        self.window._replace_queue_contents([note])
        self.window._open_guest_service_plan_path(
            path, mode="scripture", confirm_change=False, replace_queue=True, ignore_visuals=True,
        )
        self.assertEqual([item["type"] for item in self.window.queue], ["bible"])
        self.assert_original_state()
        self.window._open_foreign_service_plan_as_local_path(
            path, mode="scripture", confirm_change=False, replace_queue=False, ignore_visuals=True,
        )
        self.assertFalse(self.window._is_guest_plan())
        self.assertEqual([item["type"] for item in self.window.queue], ["text", "bible"])
        self.assertEqual(self.window.queue[0]["reference"], "Host only")
        local_item = self.window.queue[1]
        self.assertNotEqual(local_item["translation"], "CPB")
        self.assertNotEqual(local_item[ORIGINAL_BIBLE_SOURCE], "WLC")
        self.window.queue_list.setCurrentRow(1)
        self.window.show_selected_queue_item()
        self.assert_original_state()
        self.assertEqual(self.window.db.packaged_bible_snapshot(self.host_id), self.host_snapshot)

    def test_invalid_guest_bundle_uses_saved_verses_instead_of_matching_host_initials(self):
        damaged = self.corrupt(lambda p, a, m: p.update(schema_version=99), rehash=False)
        damaged = self.corrupt(
            lambda p, a, m: p.update(schema_version=99), rehash=False,
            abbreviation="WLC", source_path=damaged,
        )
        self.window._open_guest_service_plan_path(
            damaged, mode="scripture", confirm_change=False, replace_queue=True, ignore_visuals=True,
        )
        item = self.window.queue[0]
        self.assertTrue(item[PACKAGED_BIBLE_UNAVAILABLE])
        self.assertTrue(item[PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
        state = self.window.state.snapshot()
        self.assertEqual([verse["text"] for verse in state["verses"]],
                         ["Twelve.", "Twelve addition.", "A bridge."])
        self.assertEqual(state["parallel_direction"], "rtl")
        self.assertTrue(all("Wrong Host" not in verse["text"] for verse in state["parallel_verses"]))
        self.assertTrue(state["parallel_verses"])
        self.assertEqual(len(self.window.db.translations()), self.host_count)

    def test_invalid_local_adoption_leaves_the_active_guest_session_intact(self):
        self.window._open_guest_service_plan_path(
            self.plan, mode="scripture", confirm_change=False, replace_queue=True, ignore_visuals=True,
        )
        guest_database = self.window.guest_bible_db
        guest_queue = self.window.queue[0].copy()
        damaged = self.corrupt(lambda p, a, m: p.update(schema_version=99), rehash=False)
        self.window._open_foreign_service_plan_as_local_path(
            damaged, mode="scripture", confirm_change=False, replace_queue=True, ignore_visuals=True,
        )
        self.critical.assert_called_once()
        self.assertIs(self.window.guest_bible_db, guest_database)
        self.assertEqual(self.window.queue[0], guest_queue)
        self.assertEqual(len(self.window.db.translations()), self.host_count)

    def test_open_as_local_full_keeps_text_and_materializes_both_assets(self):
        self.window._open_foreign_service_plan_as_local_path(
            self.original_plan(), mode="full", confirm_change=False, ignore_visuals=True,
        )
        self.assertFalse(self.window._is_guest_plan())
        self.assertEqual([item["type"] for item in self.window.queue], ["bible", "text"])
        self.assert_original_state()
        self.assertEqual(len(self.window.db.translations()), self.host_count + 2)
        self.assertEqual(self.window.db.packaged_bible_snapshot(self.host_id), self.host_snapshot)


if __name__ == "__main__":
    unittest.main()
