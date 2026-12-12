"""Guest Save As dependencies and exact edition identity through CRS plan I/O."""

import copy
import json
from contextlib import closing
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtWidgets import QFileDialog, QMessageBox

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.service_plans import (
    GUEST_PARALLEL_BIBLE_BINDING,
    GUEST_PRIMARY_BIBLE_BINDING,
    ORIGINAL_BIBLE_SOURCE,
    PACKAGED_BIBLE_UNAVAILABLE,
    PACKAGED_PARALLEL_BIBLE_UNAVAILABLE,
    _queue_without_runtime_state,
    load_service_plan,
    queue_digest,
    save_service_plan,
)
from chi_rho_studio.queue_thumbnails import assign_new_occurrence_id, occurrence_id
from test_bible_queue_followup import BibleQueueFixture


OT = "EXACT-HEB"
NT = "EXACT-GRC"
BASE = "FIXTURE-EN"


def add(database, abbreviation, rows, *, rtl=False, language_code="eng"):
    return database.replace_translation(
        {"abbreviation": abbreviation, "name": abbreviation, "language_code": language_code,
         "direction": "rtl" if rtl else "ltr"},
        rows,
    )


def hebrew(text):
    return [
        ("GEN", "Genesis", 1, 1, 1, "1", text, 0),
        ("GEN", "Genesis", 1, 1, 1, "1a", text + " suffix", 0),
    ]


def greek(text):
    return [("JHN", "John", 43, 1, 1, "1", text, 0)]


def archived(path):
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        queue = json.loads(archive.read("queue.json"))["queue"]
        info_by_id = {entry["asset_id"]: entry for entry in manifest["bible_assets"]}
        payloads = {key: json.loads(archive.read(entry["archive_path"]))
                    for key, entry in info_by_id.items()}
    return manifest, queue, payloads


class GuestBibleSaveFixture(BibleQueueFixture):
    def make_source(self, *, ot=OT, nt=NT, include_nt=True, name="source", parallel=False):
        db = BibleDatabase(self.root / f"{name}.sqlite")
        primary = add(db, BASE, hebrew("primary OT") + greek("primary NT"))
        add(db, ot, hebrew("exact incoming Hebrew"), rtl=True, language_code="hbo")
        add(db, nt, greek("exact incoming Greek"), language_code="grc")
        rows = [("GEN", ot)]
        if include_nt:
            rows.append(("JHN", nt))
        items = []
        for book, source in rows:
            item = db.select_passage(primary, book, "1:1")
            if parallel:
                item.update(display_mode="parallel", parallel_source=source)
            else:
                item.update(display_mode="original", parallel_source="ORIGINAL", original_bible_source=source)
            item["_parallel_bible_source"] = "host"
            items.append(item)
        path = self.root / f"{name}.chirho"
        result = save_service_plan(path, name="Foreign", queue=items, app_version="probe",
                                   media_library=None, bible_database=db, owner_workspace_id="fixture-owner",
                                   presentation={"original_text_ot_source": ot, "original_text_nt_source": nt})
        self.assertEqual(result["missing_bibles"], [])
        return path, db

    def open_guest(self, source):
        w = self.window
        with (
            patch.object(w, "_ask_guest_open_options", return_value=("guest", "full", False, False)),
            patch.object(QMessageBox, "warning") as warnings,
            patch.object(QMessageBox, "critical") as error,
        ):
            w._open_service_plan_path(source, confirm_change=False)
        error.assert_not_called()
        self.assertEqual(w.guest_open_mode, "full")
        return [entry.args[2] for entry in warnings.call_args_list]

    def save_guest(self, filename="saved.chirho"):
        path = self.root / filename
        with (
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")),
            patch.object(QMessageBox, "warning") as warnings,
            patch.object(QMessageBox, "critical") as error,
        ):
            self.assertTrue(self.window.save_guest_service_plan_as())
        error.assert_not_called()
        return path, [entry.args[2] for entry in warnings.call_args_list]

    def assert_exact(self, expected, actual, abbreviation):
        want_meta, want_rows = expected.packaged_bible_snapshot(expected.translation_id(abbreviation))
        got_meta, got_rows = actual.packaged_bible_snapshot(actual.translation_id(abbreviation))
        self.assertEqual(got_rows, want_rows)
        self.assertEqual(got_meta["direction"], want_meta["direction"])
        self.assertEqual(got_meta["content_fingerprint"], want_meta["content_fingerprint"])


class GuestBibleSaveTests(GuestBibleSaveFixture):
    def test_unused_receiving_defaults_do_not_warn_and_linked_editions_survive(self):
        source, source_db = self.make_source()
        self.assertEqual(self.open_guest(source), [])
        w = self.window
        self.assertEqual((w.original_text_ot_source, w.original_text_nt_source), ("WLC", "TR"))
        self.assertEqual([(i[ORIGINAL_BIBLE_SOURCE], i["_parallel_bible_source"]) for i in w.queue],
                         [(OT, "guest"), (NT, "guest")])
        for edition in (OT, NT):
            self.assert_exact(source_db, w.guest_bible_db, edition)
        path, warnings = self.save_guest()
        self.assertEqual(warnings, [])
        manifest, queue, payloads = archived(path)
        self.assertEqual(manifest["owner_workspace_id"], "fixture-owner")
        self.assertTrue(all(item.get("packaged_parallel_bible_asset") for item in queue))
        self.assertEqual({payload["metadata"]["abbreviation"] for payload in payloads.values()}, {BASE, OT, NT})
        self.assertFalse(any(item.get(PACKAGED_PARALLEL_BIBLE_UNAVAILABLE) for item in queue))
        w.close_guest_service_plan()
        self.assertEqual(self.open_guest(path), [])
        for edition in (OT, NT):
            self.assert_exact(source_db, w.guest_bible_db, edition)

    def test_linked_same_abbreviation_editions_beat_receiving_host_editions(self):
        source, source_db = self.make_source(ot="WLC", nt="TR")
        add(self.db, "WLC", hebrew("different Host Hebrew"), rtl=True, language_code="hbo")
        add(self.db, "TR", greek("different Host Greek"), language_code="grc")
        host_before = [self.db.packaged_bible_snapshot(self.db.translation_id(a)) for a in ("WLC", "TR")]
        self.assertEqual(self.open_guest(source), [])
        saved, warnings = self.save_guest()
        self.assertEqual(warnings, [])
        manifest, queue, payloads = archived(saved)
        self.assertEqual(len(payloads), 3)
        for item, abbreviation in zip(queue, ("WLC", "TR"), strict=True):
            payload = payloads[item["packaged_parallel_bible_asset"]]
            source_meta, rows = source_db.packaged_bible_snapshot(source_db.translation_id(abbreviation))
            self.assertEqual(payload["metadata"]["content_fingerprint"], source_meta["content_fingerprint"])
            self.assertEqual(payload["verses"], list(map(list, rows)))
        self.window.close_guest_service_plan()
        self.assertEqual(self.open_guest(saved), [])
        for abbreviation in ("WLC", "TR"):
            self.assert_exact(source_db, self.window.guest_bible_db, abbreviation)
        self.assertEqual([self.db.packaged_bible_snapshot(self.db.translation_id(a)) for a in ("WLC", "TR")],
                         host_before)

    def test_carry_unlinked_asset_by_incoming_identity(self):
        source, source_db = self.make_source(ot=OT, nt="TR", include_nt=False)
        add(self.db, "WLC", hebrew("Host WLC not used by the queue"), rtl=True, language_code="hbo")
        add(self.db, "TR", greek("different Host TR"), language_code="grc")
        self.assertEqual(self.open_guest(source), [])
        saved, warnings = self.save_guest()
        self.assertEqual(warnings, [])
        manifest, queue, payloads = archived(saved)
        self.assertEqual({payload["metadata"]["abbreviation"] for payload in payloads.values()},
                         {BASE, OT, "TR"})
        counterpart = next(p for p in payloads.values() if p["metadata"]["abbreviation"] == "TR")
        original_tr, _ = source_db.packaged_bible_snapshot(source_db.translation_id("TR"))
        host_tr, _ = self.db.packaged_bible_snapshot(self.db.translation_id("TR"))
        self.assertNotEqual(original_tr["content_fingerprint"], host_tr["content_fingerprint"])
        self.assertEqual(counterpart["metadata"]["content_fingerprint"], original_tr["content_fingerprint"])
        self.assertEqual(payloads[queue[0]["packaged_parallel_bible_asset"]]["metadata"]["abbreviation"], OT)
        # In a second source plan, configure a different freestanding Greek edition.
        source, _ = self.make_source(ot=OT, nt=NT, include_nt=False, name="custom-nt")
        self.window.close_guest_service_plan()
        self.assertEqual(self.open_guest(source), [])
        self.assertTrue(self.window.guest_bible_db.translation_by_abbreviation(NT))
        saved, warnings = self.save_guest("unused-custom-nt.chirho")
        self.assertEqual(warnings, [])
        _, _, payloads = archived(saved)
        self.assertIn(NT, {p["metadata"]["abbreviation"] for p in payloads.values()})

    def test_corrupt_required_guest_asset_warns_and_keeps_cached_passage(self):
        source, source_db = self.make_source()
        _, queue, _ = archived(source)
        ot_key = queue[0]["packaged_parallel_bible_asset"]
        corrupt = self.root / "corrupt.chirho"
        with ZipFile(source) as original, ZipFile(corrupt, "w") as modified:
            manifest = json.loads(original.read("manifest.json"))
            member = next(item["archive_path"] for item in manifest["bible_assets"] if item["asset_id"] == ot_key)
            for name in original.namelist():
                data = original.read(name)
                if name == member:
                    payload = json.loads(data)
                    payload["verses"][0][6] = "tampered"
                    data = json.dumps(payload).encode()
                modified.writestr(name, data)

        add(self.db, OT, hebrew("different Host with same initials"), rtl=True)
        add(self.db, "WLC", hebrew("Host default WLC"), rtl=True)
        add(self.db, "TR", greek("Host default TR"))
        warnings = self.open_guest(corrupt)
        self.assertTrue(any("fingerprint does not match" in warning for warning in warnings), warnings)
        w = self.window
        item = w.queue[0]
        self.assertTrue(item[PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
        self.assertIsNone(w._parallel_key_for_item(item, OT))
        cached = item["parallel"]["verses"]
        self.assertIn("exact incoming Hebrew", cached[0]["text"])
        saved, warnings = self.save_guest()
        self.assertEqual(len(warnings), 1)
        self.assertIn(OT, warnings[0])
        _, rows, payloads = archived(saved)
        self.assertNotIn("packaged_parallel_bible_asset", rows[0])
        self.assertTrue(rows[0][PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
        self.assertEqual(rows[0]["parallel"]["verses"], cached)
        self.assertNotIn(OT, {p["metadata"]["abbreviation"] for p in payloads.values()})
        w.close_guest_service_plan()
        self.assertEqual(self.open_guest(saved), [])
        self.assertIsNone(w._parallel_key_for_item(w.queue[0], OT))
        self.assertEqual(w.queue[0]["parallel"]["verses"], cached)

    def test_missing_required_archive_member_keeps_cached_verses(self):
        source, _ = self.make_source(include_nt=False)
        manifest, queue, _ = archived(source)
        asset_id = queue[0]["packaged_bible_asset"]
        missing_path = next(asset["archive_path"] for asset in manifest["bible_assets"]
                            if asset["asset_id"] == asset_id)
        incomplete = self.root / "missing-member.chirho"
        with ZipFile(source) as original, ZipFile(incomplete, "w") as modified:
            for name in original.namelist():
                if name != missing_path:
                    modified.writestr(name, original.read(name))
        add(self.db, BASE, hebrew("Host replacement should remain unused"))
        opened = self.open_guest(incomplete)
        self.assertTrue(any("archive member is missing" in warning for warning in opened))
        saved, warnings = self.save_guest()
        self.assertIn(BASE, warnings[0])
        _, items, payloads = archived(saved)
        self.assertTrue(items[0][PACKAGED_BIBLE_UNAVAILABLE])
        self.assertEqual(items[0]["verses"], queue[0]["verses"])
        self.assertEqual({payload["metadata"]["abbreviation"] for payload in payloads.values()}, {OT, NT})

    def test_same_owner_replacement_keeps_primary_and_secondary_cached_only(self):
        source, _ = self.make_source()
        add(self.db, BASE, hebrew("Host namesake") + greek("Host namesake"))
        add(self.db, OT, hebrew("Host namesake Hebrew"), rtl=True)
        self.assertEqual(self.open_guest(source), [])
        w = self.window
        cached = copy.deepcopy(w.queue[0])
        db = w.guest_bible_db
        for abbreviation, records, rtl in (
            (BASE, hebrew("replacement primary") + greek("replacement primary NT"), False),
            (OT, hebrew("replacement secondary"), True),
        ):
            db.remove_translation(db.translation_id(abbreviation))
            add(db, abbreviation, records, rtl=rtl)
        result, warnings = self.save_guest()
        self.assertEqual(len(warnings), 1)
        self.assertIn(f"{BASE} [Guest]", warnings[0])
        self.assertIn(f"{OT} [Guest]", warnings[0])
        self.assertIn("no longer matches", warnings[0])
        manifest, queue, payloads = archived(result)
        row = queue[0]
        self.assertTrue(row[PACKAGED_BIBLE_UNAVAILABLE])
        self.assertTrue(row[PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
        self.assertNotIn("packaged_bible_asset", row)
        self.assertNotIn("packaged_parallel_bible_asset", row)
        self.assertEqual(row["verses"], cached["verses"])
        self.assertEqual(row["parallel"], cached["parallel"])
        self.assertEqual(row["display_mode"], "original")
        self.assertEqual({p["metadata"]["abbreviation"] for p in payloads.values()}, {NT})
        self.assertEqual(len(manifest["missing_bibles"]), 2)
        w.close_guest_service_plan()
        self.assertEqual(self.open_guest(result), [])
        self.assertIsNone(w._translation_key_for_item(w.queue[0]))
        self.assertIsNone(w._parallel_key_for_item(w.queue[0], OT))
        w.show_selected_queue_item()
        snapshot = w.state.snapshot()
        self.assertEqual(snapshot["verses"], cached["verses"])
        self.assertEqual(snapshot["parallel_verses"], cached["parallel"]["verses"])
        self.assertEqual(snapshot["parallel_direction"], "rtl")

    def test_raw_rows_and_direction_are_checked_even_with_equal_scripture_fingerprints(self):
        source, _ = self.make_source()
        for field, change in (
            ("book name", "UPDATE verses SET book_name = 'Changed display name' WHERE translation_id = ?"),
            ("paragraph", "UPDATE verses SET paragraph_start = 1 WHERE translation_id = ?"),
            ("direction", "UPDATE translations SET direction = 'ltr' WHERE id = ?"),
        ):
            with self.subTest(field=field):
                self.assertEqual(self.open_guest(source), [])
                db = self.window.guest_bible_db
                bible = db.translation_id(OT)
                before, _ = db.packaged_bible_snapshot(bible)
                with closing(db.connect()) as connection, connection:
                    connection.execute(change, (bible,))
                after, _ = db.packaged_bible_snapshot(bible)
                self.assertEqual(after["content_fingerprint"], before["content_fingerprint"])
                saved, warnings = self.save_guest(field + ".chirho")
                self.assertIn("no longer matches", warnings[0])
                self.assertTrue(archived(saved)[1][0][PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
                self.window.close_guest_service_plan()

    def test_deliberate_parallel_replacement_keeps_other_occurrences_on_the_original_binding(self):
        source, _ = self.make_source(parallel=True)
        self.assertEqual(self.open_guest(source), [])
        w = self.window
        # Keep one occurrence tied to the old edition while deliberately
        # selecting the replacement for the duplicate.
        original = w.queue[0]
        duplicate = copy.deepcopy(original)
        assign_new_occurrence_id(duplicate)
        w._replace_queue_contents([original, duplicate, w.queue[1]])
        w.queue_list.setCurrentRow(1)
        w._load_bible_queue_item_into_editor(duplicate)
        guest = w.guest_bible_db
        current_id = guest.translation_id(OT)
        guest.replace_translation(
            {"abbreviation": OT, "_replace_translation_id": current_id, "direction": "rtl"},
            hebrew("deliberate replacement"),
        )
        self.options(("guest", guest.translation_id(BASE)), ("guest", current_id))
        w.parallel_translation_combo.activated.emit(w.parallel_translation_combo.currentIndex())
        w.reference_search.setText("Genesis 1:1")
        w.quick_update_selected()
        self.assertNotEqual(w.queue[1][GUEST_PARALLEL_BIBLE_BINDING], original[GUEST_PARALLEL_BIBLE_BINDING])
        self.assertEqual(occurrence_id(w.queue[1]), occurrence_id(duplicate))
        saved, warnings = self.save_guest()
        self.assertIn("no longer matches", warnings[0])
        _, queue, payloads = archived(saved)
        self.assertTrue(queue[0][PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])
        self.assertNotIn(PACKAGED_PARALLEL_BIBLE_UNAVAILABLE, queue[1])
        new = payloads[queue[1]["packaged_parallel_bible_asset"]]
        self.assertEqual(new["verses"][0][6], "deliberate replacement")
        self.assertIn("deliberate replacement", queue[1]["parallel"]["verses"][0]["text"])

    def test_deliberate_same_row_primary_replacement_and_later_reinstall(self):
        source, _ = self.make_source()
        self.assertEqual(self.open_guest(source), [])
        w = self.window
        guest = w.guest_bible_db
        primary_id = guest.translation_id(BASE)
        replacement_records = hebrew("explicit primary") + greek("explicit primary NT")
        w.queue_list.setCurrentRow(0)
        w._load_bible_queue_item_into_editor(w.queue[0])
        guest.replace_translation({"abbreviation": BASE, "_replace_translation_id": primary_id}, replacement_records)
        # Editing the layout alone preserves the original cached primary.
        old = copy.deepcopy(w.queue[0])
        w._set_combo_data(w.parallel_layout_combo, "side_by_side")
        w.quick_update_selected()
        self.assertEqual(w.queue[0][GUEST_PRIMARY_BIBLE_BINDING], old[GUEST_PRIMARY_BIBLE_BINDING])
        self.assertEqual(w.queue[0]["verses"], old["verses"])
        self.assertEqual(w.queue[0]["parallel"], old["parallel"])
        # Activating the same combo entry is an explicit selection.
        w.translation_combo.activated.emit(w.translation_combo.currentIndex())
        w.quick_update_selected()
        self.assertNotEqual(w.queue[0][GUEST_PRIMARY_BIBLE_BINDING], old[GUEST_PRIMARY_BIBLE_BINDING])
        saved, _ = self.save_guest()
        _, queue, payloads = archived(saved)
        self.assertEqual(payloads[queue[0]["packaged_bible_asset"]]["verses"], list(map(list, replacement_records)))
        self.assertTrue(queue[1][PACKAGED_BIBLE_UNAVAILABLE])
        guest.replace_translation(
            {"abbreviation": BASE, "_replace_translation_id": primary_id},
            hebrew("later reinstall") + greek("later reinstall NT"),
        )
        saved, _ = self.save_guest("after-reinstall.chirho")
        _, queue, _ = archived(saved)
        self.assertTrue(queue[0][PACKAGED_BIBLE_UNAVAILABLE])
        self.assertIn("explicit primary", queue[0]["verses"][0]["text"])

    def test_added_bst_occurrence_captures_receiving_host_edition_with_same_abbreviation(self):
        source, _ = self.make_source(ot="WLC", include_nt=False)
        host_id = add(self.db, "WLC", hebrew("receiving Host Hebrew"), rtl=True, language_code="hbo")
        host_snapshot = self.db.packaged_bible_snapshot(host_id)
        self.assertEqual(self.open_guest(source), [])
        w = self.window
        self.assertTrue(w.queue[0][GUEST_PARALLEL_BIBLE_BINDING])
        w._set_combo_data(w.translation_combo, ("host", self.base_id))
        w._set_combo_data(w.display_mode_combo, "original")
        w.reference_search.setText("Genesis 1:1")
        w.quick_add_end()
        w.original_text_ot_source = "unrelated setting after queue edit"
        authored_id = occurrence_id(w.queue[-1])
        w._reorder_queue_row(1, 0)
        self.assertEqual(occurrence_id(w.queue[0]), authored_id)
        first, warnings = self.save_guest()
        self.assertEqual(warnings, [])
        second, warnings = self.save_guest("repeated.chirho")
        self.assertEqual(warnings, [])
        first_manifest, queue, payloads = archived(first)
        self.assertEqual(first_manifest["owner_workspace_id"], "fixture-owner")
        self.assertEqual((queue, payloads), archived(second)[1:])
        new_id, received_id = (item["packaged_parallel_bible_asset"] for item in queue)
        self.assertNotEqual(new_id, received_id)
        self.assertIn("receiving Host Hebrew", payloads[new_id]["verses"][0][6])
        self.assertIn("exact incoming Hebrew", payloads[received_id]["verses"][0][6])
        self.assertTrue(all(GUEST_PARALLEL_BIBLE_BINDING not in item for item in queue))

        other_db = BibleDatabase(self.root / "other-workspace" / "bibles.sqlite")
        other = load_service_plan(second, media_library=None, bible_database=other_db)
        self.assertEqual(other["warnings"], [])
        self.assertNotEqual(other["queue"][0][ORIGINAL_BIBLE_SOURCE], other["queue"][1][ORIGINAL_BIBLE_SOURCE])
        for item, link in zip(other["queue"], (new_id, received_id), strict=True):
            abbreviation = item[ORIGINAL_BIBLE_SOURCE]
            metadata, rows = other_db.packaged_bible_snapshot(other_db.translation_id(abbreviation))
            self.assertEqual(rows, list(map(tuple, payloads[link]["verses"])))
            self.assertEqual(metadata["direction"], "rtl")
        w.close_guest_service_plan()
        self.assertIsNone(w._guest_bible_assets)
        self.assertEqual(w.queue, [])
        self.assertEqual(self.db.packaged_bible_snapshot(host_id), host_snapshot)

    def test_missing_required_and_carried_assets_have_separate_warnings(self):
        source, _ = self.make_source(include_nt=False)
        self.assertEqual(self.open_guest(source), [])
        guest = self.window.guest_bible_db
        for abbreviation in (OT, NT):
            guest.remove_translation(guest.translation_id(abbreviation))
        saved, warnings = self.save_guest()
        self.assertEqual(len(warnings), 1)
        required, carried = warnings[0].split("These additional Bible editions", 1)
        self.assertIn(OT, required)
        self.assertNotIn(NT, required)
        self.assertIn(NT, carried)
        manifest, queue, _ = archived(saved)
        self.assertEqual(len(manifest["missing_bibles"]), 1)
        self.assertTrue(queue[0][PACKAGED_PARALLEL_BIBLE_UNAVAILABLE])

    def test_legacy_plan_without_bible_asset_links_keeps_only_effective_sources(self):
        add(self.db, OT, hebrew("Host legacy Hebrew"), rtl=True)
        row = self.db.select_passage(self.base_id, "GEN", "1:1")
        row.update(display_mode="original", parallel_source="ORIGINAL", original_bible_source=OT)
        legacy = self.root / "legacy.chirho"
        save_service_plan(legacy, name="Legacy", queue=[row], app_version="probe", media_library=None,
                          owner_workspace_id="another-owner")
        self.assertEqual(self.open_guest(legacy), [])
        w = self.window
        self.assertEqual(w._guest_bible_assets, {})
        self.assertNotIn(GUEST_PRIMARY_BIBLE_BINDING, w.queue[0])
        self.assertEqual(w.queue[0]["_parallel_bible_source"], "host")
        self.assertEqual(w.queue[0][ORIGINAL_BIBLE_SOURCE], OT)
        saved, warnings = self.save_guest()
        self.assertEqual(warnings, [])
        manifest, _, payloads = archived(saved)
        self.assertEqual({p["metadata"]["abbreviation"] for p in payloads.values()}, {"BASE", OT})
        self.assertEqual(manifest["owner_workspace_id"], "another-owner")

    def test_snapshot_is_read_once_and_used_for_serialization(self):
        source, source_db = self.make_source(include_nt=False)
        self.assertEqual(self.open_guest(source), [])
        w = self.window
        guest = w.guest_bible_db
        ot_id = guest.translation_id(OT)
        w.queue[0].pop("parallel")
        read = guest.packaged_bible_snapshot

        def replaced_after_export(translation_id, **kwargs):
            snapshot = read(translation_id, **kwargs)
            if translation_id == ot_id:
                guest.replace_translation(
                    {"abbreviation": OT, "_replace_translation_id": ot_id}, hebrew("late replacement"),
                )
            return snapshot

        with (
            patch.object(guest, "packaged_bible_snapshot", side_effect=replaced_after_export) as snapshots,
            patch.object(guest, "parallel_passage", side_effect=AssertionError("second database lookup")),
        ):
            saved, warnings = self.save_guest()
        self.assertEqual(sum(call.args[0] == ot_id for call in snapshots.call_args_list), 1)
        self.assertEqual(warnings, [])
        _, queue, payloads = archived(saved)
        payload = payloads[queue[0]["packaged_parallel_bible_asset"]]
        metadata, rows = source_db.packaged_bible_snapshot(source_db.translation_id(OT))
        self.assertEqual(payload["metadata"]["direction"], metadata["direction"])
        self.assertEqual(payload["verses"], list(map(list, rows)))

    def test_failed_guest_open_does_not_mount_identity_state_and_digest_excludes_bindings(self):
        w = self.window
        self.import_csv("John 1:1")
        host = copy.deepcopy(w.queue)
        failed = self.root / "bad.chirho"
        failed.write_text("not a valid archive", encoding="utf-8")
        with patch.object(QMessageBox, "critical") as critical:
            w._open_guest_service_plan_path(failed, confirm_change=False)
        critical.assert_called_once()
        self.assertIsNone(w._guest_bible_assets)
        self.assertEqual(w.queue, host)
        source, _ = self.make_source()
        self.assertEqual(self.open_guest(source), [])
        unbound = copy.deepcopy(w.queue)
        for item in unbound:
            item.pop(GUEST_PRIMARY_BIBLE_BINDING)
            item.pop(GUEST_PARALLEL_BIBLE_BINDING)
        self.assertEqual(queue_digest(unbound), queue_digest(w.queue))
        w.close_guest_service_plan()
        self.assertEqual(w.queue, host)
        self.assertIsNone(w._guest_bible_assets)


class GuestBibleRebindDirtyTests(GuestBibleSaveFixture):
    def prime_editor(self):
        window = self.window
        window.queue_list.setCurrentRow(0)
        window._load_bible_queue_item_into_editor(window.queue[0])
        window.quick_update_selected()
        self.save_guest("primed.chirho")
        self.assertFalse(window._service_plan_is_dirty())

    def change_edition_outside_passage(self, database, abbreviation, text):
        translation_id = database.translation_id(abbreviation)
        metadata, rows = database.packaged_bible_snapshot(translation_id)
        rows = [record for record in rows if record[:1] + record[3:6] != ("GEN", 2, 1, "1")]
        self.assertEqual(database.replace_translation(
            {**metadata, "_replace_translation_id": translation_id},
            rows + [("GEN", "Genesis", 1, 2, 1, "1", text, 0)],
            preserve_source_order=True,
        ), translation_id)
        return database.packaged_bible_snapshot(translation_id)[1]

    def commit_edition_choice(self, selector, action):
        window = self.window
        selector.activated.emit(selector.currentIndex())
        if action == "update":
            window.quick_update_selected()
        elif action == "take":
            window._update_and_take_prepared_selection()
        else:
            self.apply()

    def save_on_close(self):
        destination = self.root / "close-copy.chirho"
        window = self.window

        opened_dialogs = []

        def inspect_dialog(box):
            opened_dialogs.append(box.windowTitle())
            self.assertEqual(box.windowTitle(), "Unsaved Guest Plan")
            self.assertEqual(box.defaultButton().text(), "Save Updated Copy…")

        with (
            patch.object(QMessageBox, "exec", inspect_dialog),
            patch.object(QMessageBox, "clickedButton", lambda box: box.defaultButton()),
            patch.object(QMessageBox, "warning"),
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(destination), "")),
        ):
            window.close_guest_service_plan()
        self.assertEqual(opened_dialogs, ["Unsaved Guest Plan"])
        self.assertFalse(window._is_guest_plan())
        self.assertEqual(window.queue, [])
        return archived(destination)

    def assert_same_passage_new_edition_is_dirty(self, role, action):
        window = self.window
        original_mode = role == "source"
        source, source_database = self.make_source(
            include_nt=False, parallel=not original_mode, name=f"{role}-{action}",
        )
        self.assertEqual(self.open_guest(source), [])
        database = window.guest_bible_db
        abbreviation = BASE if role == "primary" else OT
        binding_field = GUEST_PRIMARY_BIBLE_BINDING if role == "primary" else GUEST_PARALLEL_BIBLE_BINDING
        selector = window.translation_combo if role == "primary" else window.parallel_translation_combo
        asset_field = "packaged_bible_asset" if role == "primary" else "packaged_parallel_bible_asset"
        if original_mode:
            # BST source choices are the receiving workspace presets. First
            # bind the receiving edition while in Guest, then save the edit.
            database = self.db
            metadata, rows = source_database.packaged_bible_snapshot(source_database.translation_id(OT))
            database.replace_translation(metadata, rows, preserve_source_order=True)
            window.original_text_ot_source = OT
            selector = window.display_mode_combo
            window.queue_list.setCurrentRow(0)
            window._load_bible_queue_item_into_editor(window.queue[0])
            self.commit_edition_choice(selector, "update")
            self.assertEqual(window.queue[0].get("_parallel_bible_source", "host"), "host")
        self.prime_editor()

        before = copy.deepcopy(window.queue)
        new_text = f"{role} changed outside the selected passage"
        new_rows = self.change_edition_outside_passage(database, abbreviation, new_text)
        self.assertFalse(window._service_plan_is_dirty())
        self.commit_edition_choice(selector, action)
        self.assertNotEqual(window.queue[0][binding_field], before[0][binding_field])
        self.assertEqual(_queue_without_runtime_state(window.queue), _queue_without_runtime_state(before))
        self.assertTrue(window._service_plan_is_dirty())
        manifest, queue, assets = self.save_on_close()
        self.assertEqual(manifest["owner_workspace_id"], "fixture-owner")
        self.assertNotIn("_runtime_guest_bible_edition_edits", queue[0])
        self.assertEqual(assets[queue[0][asset_field]]["verses"], list(map(list, new_rows)))

    def test_primary_rebind_marks_same_passage_dirty(self):
        for action in ("update", "take", "bulk"):
            with self.subTest(action=action):
                self.assert_same_passage_new_edition_is_dirty("primary", action)

    def test_parallel_rebind_marks_same_passage_dirty(self):
        for action in ("update", "take", "bulk"):
            with self.subTest(action=action):
                self.assert_same_passage_new_edition_is_dirty("parallel", action)

    def test_bst_rebind_marks_same_passage_dirty(self):
        for action in ("update", "take", "bulk"):
            with self.subTest(action=action):
                # The same receiving edition is used across the three opens.
                try:
                    previous_id = self.db.translation_id(OT)
                except KeyError:
                    pass
                else:
                    self.db.remove_translation(previous_id)
                self.assert_same_passage_new_edition_is_dirty("source", action)

    def test_clean_save_as_and_repeated_rebinds(self):
        source, _ = self.make_source(include_nt=False, parallel=True)
        self.assertEqual(self.open_guest(source), [])
        window = self.window
        self.assertFalse(window._service_plan_is_dirty())
        new_copy, warnings = self.save_guest("clean-copy.chirho")
        self.assertEqual(warnings, [])
        self.assertTrue(new_copy.exists())
        self.assertFalse(window._service_plan_is_dirty())
        self.prime_editor()

        for number in (1, 2):
            self.change_edition_outside_passage(window.guest_bible_db, BASE, f"edition {number}")
            self.commit_edition_choice(window.translation_combo, "update")
            self.assertTrue(window._service_plan_is_dirty())
            self.save_guest(f"updated-{number}.chirho")
            self.assertFalse(window._service_plan_is_dirty())
        # Selecting and committing the current edition again adds no edit.
        self.commit_edition_choice(window.translation_combo, "update")
        self.assertFalse(window._service_plan_is_dirty())
        window.close_guest_service_plan()

    def test_untaken_choice_navigation_refresh_and_thumbnail_keep_guest_clean(self):
        source, _ = self.make_source(include_nt=False, parallel=True)
        self.assertEqual(self.open_guest(source), [])
        window = self.window
        window.queue[0]["opening_passage"] = True
        self.prime_editor()
        before = queue_digest(window.queue)
        window.queue[0].pop(GUEST_PRIMARY_BIBLE_BINDING)
        self.assertFalse(window._service_plan_is_dirty())
        window._capture_guest_bible_selection(window.queue[0])
        window.translation_combo.activated.emit(window.translation_combo.currentIndex())
        self.assertFalse(window._service_plan_is_dirty())
        window.show_selected_queue_item()
        window.state.step_verse(1)
        window._remember_opening_passage_live_position()
        self.assertIn("_runtime_opening_passage_last_active_verse_index", window.queue[0])
        window._refresh_queue_labels(force=True)
        window._load_bible_queue_item_into_editor(window.queue[0])
        window._queue_thumbnail_renderer_state(window.queue[0])
        self.assertEqual(queue_digest(window.queue), before)
        self.assertFalse(window._service_plan_is_dirty())
        with patch.object(QMessageBox, "exec") as dialog:
            window.close_guest_service_plan()
        dialog.assert_not_called()


class GuestBibleSaveRussianTests(GuestBibleSaveFixture):
    locale = "ru-RU"

    def test_required_and_carried_warnings_use_russian(self):
        source, _ = self.make_source(include_nt=False)
        self.assertEqual(self.open_guest(source), [])
        guest = self.window.guest_bible_db
        for abbreviation in (OT, NT):
            guest.remove_translation(guest.translation_id(abbreviation))
        _, warnings = self.save_guest()
        self.assertEqual(len(warnings), 1)
        self.assertIn("План сохранён", warnings[0])
        self.assertIn("Не удалось перенести следующие дополнительные издания Библии", warnings[0])
        self.assertIn("Привязанное издание больше недоступно", warnings[0])
        self.assertIn(OT, warnings[0])
        self.assertIn(NT, warnings[0])


if __name__ == "__main__":
    unittest.main()
